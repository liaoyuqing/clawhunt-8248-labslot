"""C1: team leader authorisation and prepaid team accounts."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from _util import expect_error, iso, parse_dt, show

UTC = timezone.utc


def test_team_account_visibility_and_no_team(admin, prof_lin, chen, wang, prof_zhao, prof_qian, lin_xue, anon):
    account = chen.team_account()
    assert isinstance(account.get("team_id"), int)
    assert isinstance(account.get("balance_cents"), int)
    team1 = account["team_id"]
    assert prof_lin.team_account()["team_id"] == team1
    assert wang.team_account()["team_id"] == team1
    assert prof_lin.team_account()["balance_cents"] == account["balance_cents"]
    assert prof_zhao.team_id() != team1
    assert prof_qian.team_id() not in (team1, prof_zhao.team_id())

    expect_error(lin_xue.get("/api/team/account"), 403, "no_team")
    expect_error(anon.get("/api/team/account"), 401)


def test_authorization_crud_visibility_and_revocation(prof_lin, chen, wang, li_na, prof_zhao, day):
    team1 = prof_lin.team_id()
    w0 = day.at(8, 0)
    w1 = day.at(12, 0)
    w2 = day.at(16, 0)

    # Leader creates an authorisation for a member of the same team.
    created = prof_lin.authorize(chen.id, w0, w1)
    assert created.status_code == 201, show(created)
    auth = created.json()
    auth_id = auth["id"]
    assert isinstance(auth_id, int)
    assert auth["team_id"] == team1 and auth["user_id"] == chen.id
    assert parse_dt(auth["authorized_from"]) == w0 and parse_dt(auth["authorized_until"]) == w1
    assert auth.get("revoked_at") is None
    assert set(["id", "team_id", "user_id", "authorized_from", "authorized_until", "revoked_at"]) <= set(auth)

    # A second authorisation for the same member, created by the same leader.
    second = prof_lin.authorize(chen.id, day.at(13, 0), day.at(14, 0))
    assert second.status_code == 201, show(second)
    second_id = second.json()["id"]
    assert second_id != auth_id

    # Only leaders of the member's own team may create authorisations.
    expect_error(prof_lin.authorize(li_na.id, w0, w1), 403, "not_team_member")
    expect_error(prof_zhao.authorize(chen.id, w0, w1), 403, "not_team_member")
    expect_error(chen.authorize(wang.id, w0, w1), 403, "not_team_leader")
    expect_error(wang.authorize(wang.id, w0, w1), 403, "not_team_leader")
    # Valid interval is required.
    for frm, until in [(w1, w1), (w1, w0)]:
        bad = prof_lin.authorize(chen.id, frm, until)
        assert bad.status_code == 422, show(bad)

    # Leaders may create an authorisation for themselves; leaders are eligible anyway.
    self_auth = prof_lin.authorize(prof_lin.id, day.at(9, 0), day.at(10, 0))
    assert self_auth.status_code == 201, show(self_auth)
    assert self_auth.json()["user_id"] == prof_lin.id

    # Leader list: all unrevoked authorisations of team 1.
    leader_list = prof_lin.authorizations()
    ids = {a["id"] for a in leader_list}
    assert {auth_id, second_id, self_auth.json()["id"]} <= ids
    for item in leader_list:
        assert item["team_id"] == team1
        assert item.get("revoked_at") is None
        assert set(["id", "team_id", "user_id", "authorized_from", "authorized_until"]) <= set(item)

    # Ordinary members only see their own unrevoked authorisations.
    chen_list = chen.authorizations()
    assert {a["id"] for a in chen_list} == {a["id"] for a in leader_list if a["user_id"] == chen.id}
    assert {auth_id, second_id} <= {a["id"] for a in chen_list}
    wang_list = wang.authorizations()
    assert {a["id"] for a in wang_list} == {a["id"] for a in leader_list if a["user_id"] == wang.id}
    assert auth_id not in {a["id"] for a in wang_list}

    # Only a leader of the owning team can revoke; other leaders see 404.
    expect_error(chen.delete(f"/api/team/authorizations/{auth_id}"), 403)
    expect_error(prof_zhao.delete(f"/api/team/authorizations/{auth_id}"), 404)
    revoked = prof_lin.revoke_authorization(auth_id)
    assert revoked.status_code in (200, 204), show(revoked)
    assert auth_id not in {a["id"] for a in prof_lin.authorizations()}
    assert auth_id not in {a["id"] for a in chen.authorizations()}
    assert second_id in {a["id"] for a in chen.authorizations()}
    expect_error(prof_lin.revoke_authorization(987654321), 404)


def test_authorization_is_judged_at_booking_start_not_creation(prof_lin, chen, wang, day):
    bal_id = chen.instrument_id("BAL-01")
    half_price, _ = chen.current_price(bal_id)
    team1 = chen.team_id()
    team_before = chen.team_balance()
    personal_before = chen.personal_balance()

    auth_from, auth_until = day.at(10, 0), day.at(12, 0)
    created = prof_lin.authorize(chen.id, auth_from, auth_until)
    assert created.status_code == 201, show(created)

    # Start before authorized_from -> not authorised at the start.
    r = chen.book(bal_id, day.at(9, 0), day.at(9, 30), account="team")
    expect_error(r, 403, "not_authorized")
    assert chen.team_balance() == team_before

    # Start exactly at authorized_from (inclusive) -> team booking succeeds.
    r = chen.book(bal_id, day.at(10, 0), day.at(10, 30), account="team")
    assert r.status_code == 201, show(r)
    first = r.json()
    assert first["billing_account"] == "team" and first["team_id"] == team1
    assert first["total_cents"] == half_price == first["charged_cents"] == first["price_cents"]
    assert first["price_version"]["half_hour_price_cents"] == half_price
    assert chen.team_balance() == team_before - half_price
    assert chen.personal_balance() == personal_before

    # Only the start instant matters: [11:45, 12:30) starts inside the window.
    r = chen.book(bal_id, day.at(11, 45), day.at(12, 30), account="team")
    assert r.status_code == 201, show(r)
    assert r.json()["total_cents"] == 2 * half_price  # 45 min -> two half-hour units
    assert chen.team_balance() == team_before - half_price - 2 * half_price

    # Start exactly at authorized_until (exclusive) -> denied.
    expect_error(chen.book(bal_id, day.at(12, 0), day.at(12, 30), account="team"), 403, "not_authorized")
    expect_error(chen.book(bal_id, day.at(13, 0), day.at(13, 30), account="team"), 403, "not_authorized")

    # A leader needs no authorisation record at all. Use a window that does not
    # overlap chen's [11:45, 12:30) booking above (half-open intervals).
    r = prof_lin.book(bal_id, day.at(12, 30), day.at(13, 0), account="team")
    assert r.status_code == 201, show(r)
    assert r.json()["billing_account"] == "team" and r.json()["team_id"] == team1

    # Personal bookings never depend on team authorisation.
    r = chen.book(bal_id, day.at(9, 0), day.at(9, 30), account="personal")
    assert r.status_code == 201, show(r)
    assert r.json()["billing_account"] == "personal" and r.json()["team_id"] is None

    # Authorisation valid at creation time, but not at the future booking start.
    now = datetime.now(UTC)
    quick = prof_lin.authorize(wang.id, now - timedelta(hours=1), now + timedelta(hours=1))
    assert quick.status_code == 201, show(quick)
    expect_error(wang.book(bal_id, day.at(14, 0), day.at(14, 30), account="team"), 403, "not_authorized")
    r = wang.book(bal_id, day.at(14, 0), day.at(14, 30), account="personal")
    assert r.status_code == 201, show(r)


def test_authorization_expired_at_creation_but_valid_at_past_start(prof_lin, chen):
    bal_id = chen.instrument_id("BAL-01")
    team1 = chen.team_id()
    # The authorisation window lies in 2015: at "now" it is long expired, but at
    # the booking start it was valid. C1 says only the booking start matters.
    frm = datetime(2015, 6, 15, 10, 0, tzinfo=UTC)
    until = datetime(2015, 6, 15, 12, 0, tzinfo=UTC)
    created = prof_lin.authorize(chen.id, frm, until)
    assert created.status_code == 201, show(created)
    before = chen.team_balance()
    r = chen.book(bal_id, frm + timedelta(minutes=30), frm + timedelta(hours=1), account="team")
    assert r.status_code == 201, show(r)
    body = r.json()
    assert body["billing_account"] == "team" and body["team_id"] == team1
    assert chen.team_balance() == before - body["total_cents"]
    # The same authorisation does not cover a start outside its window.
    expect_error(
        chen.book(bal_id, until + timedelta(minutes=1), until + timedelta(minutes=31), account="team"),
        403,
        "not_authorized",
    )


def test_revoked_authorization_denies_team_booking(prof_lin, wang, day):
    bal_id = wang.instrument_id("BAL-01")
    auth = prof_lin.authorize(wang.id, day.at(10, 0), day.at(12, 0))
    assert auth.status_code == 201, show(auth)
    auth_id = auth.json()["id"]
    assert prof_lin.revoke_authorization(auth_id).status_code in (200, 204)
    team_before = prof_lin.team_balance()
    expect_error(wang.book(bal_id, day.at(10, 30), day.at(11, 0), account="team"), 403, "not_authorized")
    assert prof_lin.team_balance() == team_before
    # Personal booking with the same window is still allowed.
    r = wang.book(bal_id, day.at(10, 30), day.at(11, 0), account="personal")
    assert r.status_code == 201, show(r)


def test_team_booking_validation_and_identity_spoofing(admin, prof_lin, chen, wang, prof_zhao, lin_xue, anon, day):
    bal_id = chen.instrument_id("BAL-01")
    mic_id = chen.instrument_id("MIC-01")
    half_price, _ = chen.current_price(bal_id)
    team1 = chen.team_id()
    team2 = prof_zhao.team_id()
    team1_before, team2_before = prof_lin.team_balance(), prof_zhao.team_balance()
    chen_personal = chen.personal_balance()
    chen_ids_before = {b["id"] for b in chen.bookings()}
    forged = {
        "role": "admin",
        "team_id": team2,
        "user_id": admin.id,
        "balance_cents": 999999999,
        "price_cents": 1,
        "total_cents": 1,
        "charged_cents": 1,
        "half_hour_price_cents": 1,
        "authorized_from": "2000-01-01T00:00:00Z",
        "authorized_until": "2099-01-01T00:00:00Z",
        "status": "active",
    }

    # chen.yu is a plain member without an authorisation for this start time.
    r = chen.book(bal_id, day.at(10, 0), day.at(10, 30), account="team", extra=forged)
    expect_error(r, 403, "not_authorized")
    assert {b["id"] for b in chen.bookings()} == chen_ids_before
    assert prof_lin.team_balance() == team1_before and prof_zhao.team_balance() == team2_before
    assert chen.personal_balance() == chen_personal

    # The same claim phrased as a team leader must also be ignored; the body
    # carries role/team_id/authorized_until but the session is a plain member.
    forged_leader = dict(forged, role="leader")
    r = chen.book(bal_id, day.at(10, 45), day.at(11, 15), account="team", extra=forged_leader)
    expect_error(r, 403, "not_authorized")
    assert {b["id"] for b in chen.bookings()} == chen_ids_before
    assert prof_lin.team_balance() == team1_before and prof_zhao.team_balance() == team2_before
    assert chen.personal_balance() == chen_personal

    # No-team user cannot become a team customer through forged team_id/role.
    r = lin_xue.book(bal_id, day.at(10, 0), day.at(10, 30), account="team", extra=forged)
    expect_error(r, 403, "no_team")

    # Invalid billing_account value.
    bad = chen.book(bal_id, day.at(10, 0), day.at(10, 30), account="company")
    assert bad.status_code == 422, show(bad)

    # Forged user_id/price fields on a personal booking are ignored.
    r = chen.book(
        bal_id,
        day.at(10, 0),
        day.at(10, 30),
        account="personal",
        extra={"user_id": lin_xue.id, "price_cents": 1, "total_cents": 1,
               "charged_cents": 1, "half_hour_price_cents": 1, "role": "admin"},
    )
    assert r.status_code == 201, show(r)
    body = r.json()
    assert body["total_cents"] == half_price and body["charged_cents"] == half_price
    assert body["price_cents"] == half_price and body["total_cents"] != 1
    assert chen.personal_balance() == chen_personal - half_price
    expect_error(lin_xue.get(f"/api/bookings/{body['id']}"), 404)
    assert chen.booking(body["id"])["id"] == body["id"]
    assert body["id"] not in {b["id"] for b in lin_xue.bookings()}

    # Forged role/user_id cannot create maintenance.
    maint = {
        "instrument_id": mic_id,
        "start_at": iso(day.at(16, 0)),
        "end_at": iso(day.at(17, 0)),
        "role": "admin",
        "user_id": admin.id,
    }
    expect_error(chen.post("/api/admin/maintenance", json=maint), 403)
    expect_error(prof_lin.post("/api/admin/maintenance", json=maint), 403)
    expect_error(anon.post("/api/admin/maintenance", json=maint), 401)
    as_admin = dict(maint)
    as_admin["user_id"] = chen.id
    ok = admin.post("/api/admin/maintenance", json=as_admin)
    assert ok.status_code in (200, 201), show(ok)


def test_team_insufficient_funds_returns_402_without_booking_or_hold(admin, prof_qian, prof_zhao, day):
    mic_id = admin.instrument_id("MIC-01")
    start, end = day.at(10, 0), day.at(10, 30)
    # team 3 has a seed balance of 100 cents and this verifier never tops it up.
    assert prof_qian.team_balance() == 100
    cost = admin.quote(mic_id, start, end).json()["total_cents"]
    assert cost > 100
    before_ids = {b["id"] for b in prof_qian.bookings()}
    r = prof_qian.book(mic_id, start, end, account="team")
    expect_error(r, 402, "insufficient_funds")
    assert prof_qian.team_balance() == 100
    assert {b["id"] for b in prof_qian.bookings()} == before_ids
    # No instrument or rotor hold leaked: another team leader can book the same slot.
    zhao_before = prof_zhao.team_balance()
    ok = prof_zhao.book(mic_id, start, end, account="team")
    assert ok.status_code == 201, show(ok)
    assert ok.json()["charged_cents"] == cost
    assert prof_zhao.team_balance() == zhao_before - cost


def test_topup_leader_only_validation_and_balance(prof_lin, chen, prof_zhao, lin_xue, day):
    team1_before = prof_lin.team_balance()
    team2_before = prof_zhao.team_balance()
    resp = prof_lin.topup(12345)
    assert resp.status_code in (200, 201), show(resp)
    body = resp.json()
    assert body["team_id"] == prof_lin.team_id()
    assert body["balance_cents"] == team1_before + 12345
    assert prof_lin.team_balance() == team1_before + 12345
    assert chen.team_balance() == team1_before + 12345

    expect_error(chen.topup(50), 403, "not_team_leader")
    expect_error(lin_xue.topup(50), 403, "no_team")
    for bad in (0, -1, -100, 1.5, "abc"):
        resp = prof_lin.topup(bad)  # type: ignore[arg-type]
        assert resp.status_code == 422, f"topup({bad!r}) should be 422: {show(resp)}"
    missing = prof_lin.post("/api/team/account/topup", json={})
    assert missing.status_code == 422, show(missing)
    assert prof_lin.team_balance() == team1_before + 12345
    assert prof_zhao.team_balance() == team2_before
