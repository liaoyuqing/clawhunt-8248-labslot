"""C4: price versions, half-hour segmented billing, quotes and exact refunds."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from _util import assert_segments, expect_error, iso, parse_dt, show

UTC = timezone.utc

SAFE_PRICES = (111, 222, 333, 444, 555, 666, 2501, 3999, 12345)


def _pick(current: int, *avoid: int) -> int:
    for price in SAFE_PRICES:
        if price != current and price not in avoid:
            return price
    raise AssertionError("no safe BAL price left")


def _set_price(admin, instrument_id: int, price: int):
    return admin.post(f"/api/admin/instruments/{instrument_id}/price", json={"half_hour_price_cents": price})


def _latest(actor, instrument_id: int) -> dict:
    versions = sorted(actor.prices(instrument_id), key=lambda v: v["version_no"])
    assert versions
    return versions[-1]


def test_price_versions_seed_migration_and_public_history(anon):
    seed = {
        "MIC-01": 4000,
        "SPEC-01": 2400,
        "CENT-01": 3000,
        "CENT-02": 2000,
        "BAL-01": 600,
    }
    for code, hourly in seed.items():
        instrument_id = anon.instrument_id(code)
        versions = anon.prices(instrument_id)
        assert versions, f"{code}: no price versions"
        numbers = [v["version_no"] for v in versions]
        assert numbers == sorted(numbers), f"{code}: versions must be ordered by version_no asc"
        assert len(numbers) == len(set(numbers)), f"{code}: duplicate version_no"
        first = versions[0]
        assert first["version_no"] == 1
        assert first["instrument_id"] == instrument_id
        assert first["half_hour_price_cents"] == (hourly + 1) // 2
        assert parse_dt(first["effective_from"]) == datetime(1970, 1, 1, tzinfo=UTC), (
            f"{code}: version 1 must be effective from the Unix epoch"
        )
        assert isinstance(first["id"], int)
        for version in versions:
            assert version["instrument_id"] == instrument_id
            assert isinstance(version["half_hour_price_cents"], int) and version["half_hour_price_cents"] > 0
            parse_dt(version["effective_from"])


def test_admin_price_change_permissions_validation_and_versioning(admin, prof_lin, anon):
    bal = admin.instrument_id("BAL-01")
    spec = admin.instrument_id("SPEC-01")
    before = admin.prices(bal)
    before_ids = {v["id"] for v in before}
    max_no = max(v["version_no"] for v in before)
    spec_before = admin.prices(spec)
    new_price = _pick(_latest(admin, bal)["half_hour_price_cents"])

    # Only admins; anonymous is 401; leaders are not admins.
    expect_error(prof_lin.post(f"/api/admin/instruments/{bal}/price", json={"half_hour_price_cents": new_price}), 403)
    expect_error(anon.post(f"/api/admin/instruments/{bal}/price", json={"half_hour_price_cents": new_price}), 401)
    # Invalid amounts must not create a version.
    for bad in (0, -1, -500, 1.5, "abc", None):
        resp = _set_price(admin, bal, bad)
        assert resp.status_code == 422, f"price {bad!r} must be 422: {show(resp)}"
    missing = admin.post(f"/api/admin/instruments/{bal}/price", json={})
    assert missing.status_code == 422, show(missing)
    expect_error(_set_price(admin, 987654321, new_price), 404)
    after_bad = admin.prices(bal)
    assert {v["id"] for v in after_bad} == before_ids and len(after_bad) == len(before)

    t_before = datetime.now(UTC)
    created = _set_price(admin, bal, new_price)
    t_after = datetime.now(UTC)
    assert created.status_code == 201, show(created)
    version = created.json()
    assert set(["id", "instrument_id", "version_no", "effective_from", "half_hour_price_cents"]) <= set(version)
    assert isinstance(version["id"], int) and version["id"] not in before_ids
    assert version["instrument_id"] == bal
    assert version["version_no"] == max_no + 1
    assert version["half_hour_price_cents"] == new_price
    effective = parse_dt(version["effective_from"])
    assert t_before - timedelta(seconds=10) <= effective <= t_after + timedelta(seconds=10)

    after = admin.prices(bal)
    assert len(after) == len(before) + 1
    assert [v["version_no"] for v in after] == sorted(v["version_no"] for v in after)
    assert after[-1]["id"] == version["id"] and after[-1]["half_hour_price_cents"] == new_price
    assert admin.prices(spec) == spec_before, "repricing one instrument must not touch another"


def test_quote_public_billing_edges_and_no_side_checks(admin, chen, anon, day):
    spec = admin.instrument_id("SPEC-01")
    half = _latest(admin, spec)["half_hour_price_cents"]
    version_no = _latest(admin, spec)["version_no"]
    cases = [
        (day.at(10, 0), day.at(10, 30), 1),                 # exactly one half hour
        (day.at(10, 0), day.at(11, 0), 2),                  # exact multiple, no extra unit
        (day.at(10, 0), day.at(11, 0, 1), 3),               # one second beyond -> extra unit
        (day.at(10, 0), day.at(10, 0, 1), 1),               # one second -> one unit
        (day.at(23, 20), day.at(0, 10, day_offset=1), 3),   # TASK example 23:20-00:10
        (day.at(23, 45), day.at(0, 15, day_offset=1), 2),   # TASK example 23:45-00:15
        (day.at(23, 0), day.at(1, 0, day_offset=2), 52),    # 2h + 24h + 2h = 4+48+4 units
    ]
    for start, end, units in cases:
        resp = anon.quote(spec, start, end)
        assert resp.status_code == 200, show(resp)
        body = resp.json()
        assert set(["total_cents", "bill_segments", "price_version"]) <= set(body)
        total = assert_segments(body["bill_segments"], start, end, half)
        assert total == units * half
        assert body["total_cents"] == units * half
        pv = body["price_version"]
        assert set(["id", "version_no", "half_hour_price_cents", "effective_from"]) <= set(pv)
        assert pv["half_hour_price_cents"] == half and pv["version_no"] == version_no
        parse_dt(pv["effective_from"])

    # Invalid range / missing arguments / unknown instrument.
    for frm, until in [
        (day.at(10, 0), day.at(10, 0)),
        (day.at(11, 0), day.at(10, 0)),
    ]:
        bad = anon.quote(spec, frm, until)
        assert bad.status_code == 422, show(bad)
    missing_end = anon.get(
        f"/api/instruments/{spec}/quote", params={"start_at": iso(day.at(10, 0))}
    )
    assert missing_end.status_code == 422, show(missing_end)
    expect_error(
        anon.get(
            "/api/instruments/987654321/quote",
            params={"start_at": iso(day.at(10, 0)), "end_at": iso(day.at(11, 0))},
        ),
        404,
    )

    # A quote does not check occupancy, authorisation or balance.
    occupied_start, occupied_end = day.at(12, 0), day.at(13, 0)
    assert chen.book(spec, occupied_start, occupied_end).status_code == 201
    occupied_quote = anon.quote(spec, occupied_start, occupied_end)
    assert occupied_quote.status_code == 200, show(occupied_quote)
    assert occupied_quote.json()["total_cents"] == 2 * half

    # Quotes are available for rotor instruments without rotor_ids and without auth.
    cent1 = admin.instrument_id("CENT-01")
    cent_half = _latest(admin, cent1)["half_hour_price_cents"]
    rotor_quote = anon.quote(cent1, day.at(14, 0), day.at(15, 0))
    assert rotor_quote.status_code == 200, show(rotor_quote)
    assert rotor_quote.json()["total_cents"] == 2 * cent_half


def test_booking_bill_fields_personal_team_and_rotor(admin, prof_lin, chen, lin_xue, day):
    spec = admin.instrument_id("SPEC-01")
    cent1 = admin.instrument_id("CENT-01")
    rotor = chen.rotor_ids(cent1)[0]
    spec_half = _latest(admin, spec)["half_hour_price_cents"]
    cent_half = _latest(admin, cent1)["half_hour_price_cents"]

    # Personal, cross-midnight: 23:20 -> 00:10 = 2 units + 1 unit = 3 units.
    start, end = day.at(23, 20), day.at(0, 10, day_offset=1)
    before = lin_xue.personal_balance()
    resp = lin_xue.book(spec, start, end, account="personal")
    assert resp.status_code == 201, show(resp)
    body = resp.json()
    for field in (
        "price_cents", "total_cents", "charged_cents", "billing_account", "team_id",
        "rotor_ids", "price_version", "bill_segments",
    ):
        assert field in body, f"booking response missing {field}: {body!r}"
    total = assert_segments(body["bill_segments"], start, end, spec_half)
    assert total == 3 * spec_half
    assert body["price_cents"] == body["total_cents"] == body["charged_cents"] == total
    assert body["billing_account"] == "personal" and body["team_id"] is None
    assert body["rotor_ids"] == []
    pv = body["price_version"]
    assert set(["id", "version_no", "half_hour_price_cents", "effective_from"]) <= set(pv)
    assert pv["half_hour_price_cents"] == spec_half and pv["version_no"] == _latest(admin, spec)["version_no"]
    assert lin_xue.personal_balance() == before - total

    # Team booking charges the team account only.
    t_start, t_end = day.at(10, 0, day_offset=2), day.at(10, 30, day_offset=2)
    team1 = prof_lin.team_id()
    team_before, personal_before = prof_lin.team_balance(), prof_lin.personal_balance()
    team_resp = prof_lin.book(spec, t_start, t_end, account="team")
    assert team_resp.status_code == 201, show(team_resp)
    team_booking = team_resp.json()
    total = assert_segments(team_booking["bill_segments"], t_start, t_end, spec_half)
    assert total == spec_half
    assert team_booking["price_cents"] == team_booking["total_cents"] == team_booking["charged_cents"] == total
    assert team_booking["billing_account"] == "team" and team_booking["team_id"] == team1
    assert prof_lin.team_balance() == team_before - total
    assert prof_lin.personal_balance() == personal_before
    cancelled = prof_lin.cancel_booking(team_booking["id"])
    assert cancelled.status_code in (200, 201), show(cancelled)
    assert cancelled.json()["refunded_cents"] == total
    assert prof_lin.team_balance() == team_before
    assert prof_lin.personal_balance() == personal_before

    # Rotor booking carries rotor_ids and bills the rotor instrument price.
    r_start, r_end = day.at(14, 0), day.at(15, 0)
    rotor_resp = chen.book(cent1, r_start, r_end, rotor_ids=[rotor], account="personal")
    assert rotor_resp.status_code == 201, show(rotor_resp)
    rotor_booking = rotor_resp.json()
    total = assert_segments(rotor_booking["bill_segments"], r_start, r_end, cent_half)
    assert total == 2 * cent_half
    assert rotor_booking["rotor_ids"] == [rotor]
    assert rotor_booking["total_cents"] == rotor_booking["charged_cents"] == rotor_booking["price_cents"] == total
    assert rotor_booking["price_version"]["half_hour_price_cents"] == cent_half


def test_price_version_frozen_at_creation_and_refund_at_original_price(admin, lin_xue, day):
    bal = admin.instrument_id("BAL-01")
    p0 = _latest(admin, bal)["half_hour_price_cents"]
    p1 = _pick(p0)
    p2 = _pick(p1, p0)
    p3 = _pick(p2, p0, p1)

    r1 = _set_price(admin, bal, p1)
    assert r1.status_code == 201, show(r1)
    v1 = r1.json()
    b1_resp = lin_xue.book(bal, day.at(10, 0), day.at(10, 30))
    assert b1_resp.status_code == 201, show(b1_resp)
    b1 = b1_resp.json()
    assert b1["total_cents"] == p1 and b1["price_version"]["version_no"] == v1["version_no"]
    assert b1["price_version"]["half_hour_price_cents"] == p1
    assert_segments(b1["bill_segments"], day.at(10, 0), day.at(10, 30), p1)

    r2 = _set_price(admin, bal, p2)
    assert r2.status_code == 201, show(r2)
    v2 = r2.json()
    # Old booking is untouched by the price change.
    detail = lin_xue.booking(b1["id"])
    assert detail["total_cents"] == p1 and detail["price_cents"] == p1 and detail["charged_cents"] == p1
    assert detail["price_version"]["version_no"] == v1["version_no"]
    assert detail["price_version"]["half_hour_price_cents"] == p1
    assert_segments(detail["bill_segments"], day.at(10, 0), day.at(10, 30), p1)
    # A fresh quote uses the current version.
    quote = lin_xue.quote(bal, day.at(10, 0), day.at(10, 30))
    assert quote.status_code == 200, show(quote)
    assert quote.json()["total_cents"] == p2
    assert quote.json()["price_version"]["version_no"] == v2["version_no"]

    # A second booking created after the change saves version 2.
    b2_resp = lin_xue.book(bal, day.at(10, 30), day.at(11, 0))
    assert b2_resp.status_code == 201, show(b2_resp)
    b2 = b2_resp.json()
    assert b2["total_cents"] == p2 and b2["price_version"]["version_no"] == v2["version_no"]
    assert_segments(b2["bill_segments"], day.at(10, 30), day.at(11, 0), p2)

    r3 = _set_price(admin, bal, p3)
    assert r3.status_code == 201, show(r3)
    v3 = r3.json()
    for booking, price, version in ((b1, p1, v1), (b2, p2, v2)):
        again = lin_xue.booking(booking["id"])
        assert again["total_cents"] == price and again["charged_cents"] == price and again["price_cents"] == price
        assert again["price_version"]["version_no"] == version["version_no"]
        assert again["price_version"]["half_hour_price_cents"] == price
        assert all(seg["half_hour_price_cents"] == price for seg in again["bill_segments"])

    # Cancelling refunds each order at its own saved price, never the current one.
    initial = lin_xue.personal_balance()
    cancel1 = lin_xue.cancel_booking(b1["id"])
    assert cancel1.status_code in (200, 201), show(cancel1)
    assert cancel1.json()["refunded_cents"] == p1
    assert lin_xue.personal_balance() == initial + p1
    assert lin_xue.booking(b2["id"])["status"] == "active"
    assert lin_xue.booking(b2["id"])["total_cents"] == p2
    assert lin_xue.booking(b2["id"])["price_version"]["version_no"] == v2["version_no"]

    # Repeated cancel: 409, no second refund.
    expect_error(lin_xue.cancel_booking(b1["id"]), 409, "not_active")
    assert lin_xue.personal_balance() == initial + p1

    cancel2 = lin_xue.cancel_booking(b2["id"])
    assert cancel2.status_code in (200, 201), show(cancel2)
    assert cancel2.json()["refunded_cents"] == p2
    assert lin_xue.personal_balance() == initial + p1 + p2

    # Bookings created after the third change use version 3.
    b3_resp = lin_xue.book(bal, day.at(11, 0), day.at(11, 30))
    assert b3_resp.status_code == 201, show(b3_resp)
    b3 = b3_resp.json()
    assert b3["total_cents"] == p3 and b3["price_version"]["version_no"] == v3["version_no"]
    cancel3 = lin_xue.cancel_booking(b3["id"])
    assert cancel3.status_code in (200, 201), show(cancel3)
    assert cancel3.json()["refunded_cents"] == p3
    assert lin_xue.personal_balance() == initial + p1 + p2


def test_team_refund_is_original_price_to_team_account(admin, prof_lin, day):
    bal = admin.instrument_id("BAL-01")
    p = _latest(admin, bal)["half_hour_price_cents"]
    team_before, personal_before = prof_lin.team_balance(), prof_lin.personal_balance()
    booked = prof_lin.book(bal, day.at(10, 0), day.at(10, 30), account="team")
    assert booked.status_code == 201, show(booked)
    booking = booked.json()
    assert booking["charged_cents"] == p
    assert prof_lin.team_balance() == team_before - p
    q = _pick(p)
    changed = _set_price(admin, bal, q)
    assert changed.status_code == 201, show(changed)
    assert prof_lin.booking(booking["id"])["total_cents"] == p

    cancelled = prof_lin.cancel_booking(booking["id"])
    assert cancelled.status_code in (200, 201), show(cancelled)
    assert cancelled.json()["refunded_cents"] == p
    assert prof_lin.team_balance() == team_before, "team account must receive the original price"
    assert prof_lin.personal_balance() == personal_before, "personal account must stay untouched"
    expect_error(prof_lin.cancel_booking(booking["id"]), 409, "not_active")
    assert prof_lin.team_balance() == team_before


def test_cancel_refunds_only_its_own_order(admin, prof_zhao, wang, day):
    spec = admin.instrument_id("SPEC-01")
    half = _latest(admin, spec)["half_hour_price_cents"]
    b1 = prof_zhao.book(spec, day.at(10, 0), day.at(10, 30))
    b2 = prof_zhao.book(spec, day.at(10, 30), day.at(11, 0))
    assert b1.status_code == 201 and b2.status_code == 201
    b1, b2 = b1.json(), b2.json()
    initial = prof_zhao.personal_balance()

    c1 = prof_zhao.cancel_booking(b1["id"])
    assert c1.status_code in (200, 201), show(c1)
    assert c1.json()["refunded_cents"] == half
    assert prof_zhao.personal_balance() == initial + half
    # b2 is still active with its own bill.
    assert prof_zhao.booking(b2["id"])["status"] == "active"
    assert prof_zhao.booking(b2["id"])["total_cents"] == half
    # Only b1's window was released.
    wang_booking = wang.book(spec, day.at(10, 0), day.at(10, 30))
    assert wang_booking.status_code == 201, show(wang_booking)
    # b2's window remains occupied.
    expect_error(wang.book(spec, day.at(10, 30), day.at(11, 0)), 409, "resource_conflict")
    c2 = prof_zhao.cancel_booking(b2["id"])
    assert c2.status_code in (200, 201), show(c2)
    assert c2.json()["refunded_cents"] == half
    assert prof_zhao.personal_balance() == initial + half + half
    expect_error(prof_zhao.cancel_booking(b2["id"]), 409, "not_active")
    assert prof_zhao.personal_balance() == initial + half + half


def test_instrument_price_filter_uses_current_half_hour_price(admin, anon, day):
    bal = admin.instrument_id("BAL-01")

    def expected_hourly() -> dict[str, int]:
        out = {}
        for code in ("MIC-01", "SPEC-01", "CENT-01", "CENT-02", "BAL-01"):
            instrument_id = anon.instrument_id(code)
            latest = _latest(anon, instrument_id)
            out[code] = latest["half_hour_price_cents"] * 2
        return out

    def query_band(low: int, high: int) -> list[str]:
        resp = anon.get(
            "/api/instruments",
            params={"min_price_cents": low, "max_price_cents": high},
        )
        assert resp.status_code == 200, show(resp)
        items = resp.json()
        ids = [i["id"] for i in items]
        assert ids == sorted(ids)
        return [i["code"] for i in items]

    # Move BAL to a distinctive hourly price (7998 cents).
    r = _set_price(admin, bal, 3999)
    assert r.status_code == 201, show(r)
    prices = expected_hourly()
    assert prices["BAL-01"] == 7998
    assert set(query_band(7998, 7998)) == {c for c, h in prices.items() if h == 7998} == {"BAL-01"}

    # Move it down (hourly 1110): the old band no longer matches, the new one does.
    r = _set_price(admin, bal, 555)
    assert r.status_code == 201, show(r)
    prices = expected_hourly()
    assert prices["BAL-01"] == 1110
    assert "BAL-01" not in query_band(7998, 7998)
    assert set(query_band(7998, 7998)) == {c for c, h in prices.items() if h == 7998}
    assert set(query_band(1110, 1110)) == {"BAL-01"}

    # The fixed band used by the legacy regression test stays stable.
    assert set(query_band(1500, 5000)) == {"MIC-01", "SPEC-01", "CENT-01", "CENT-02"}
