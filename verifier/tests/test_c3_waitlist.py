"""C3: waitlist entries, limited-time offers, lazy expiry and dispatch order."""
from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone

import pytest

from _util import assert_segments, expect_error, iso, parse_dt, show


def _ttl_from_env() -> int | None:
    raw = os.environ.get("LABSLOT_OFFER_TTL_SECONDS", "").strip()
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    return None


def _assert_offer_fields(entry: dict) -> None:
    assert entry["status"] == "offered"
    assert entry["offered_at"] is not None and entry["offer_expires_at"] is not None
    offered, expires = parse_dt(entry["offered_at"]), parse_dt(entry["offer_expires_at"])
    delta = (expires - offered).total_seconds()
    assert delta > 0, f"offer_expires_at must be after offered_at: {entry!r}"
    expected = _ttl_from_env()
    if expected is not None:
        assert delta == expected, f"offer TTL {delta}s != LABSLOT_OFFER_TTL_SECONDS={expected}"
    assert entry.get("accepted_booking_id") is None


def _entry(actor, entry_id: int) -> dict | None:
    return actor.waitlist_entry(entry_id)


def _offered(actor, entry_id: int) -> dict:
    entry = _entry(actor, entry_id)
    assert entry is not None, f"waitlist entry {entry_id} missing from GET /api/waitlist"
    return entry


def _booking_for_window(actor, instrument_id: int, start, end) -> list[dict]:
    return [
        b
        for b in actor.bookings()
        if b.get("instrument_id") == instrument_id
        and parse_dt(b["start_at"]) == parse_dt(start)
        and parse_dt(b["end_at"]) == parse_dt(end)
    ]


def test_waitlist_create_shape_validation_and_no_free_slot_needed(
    admin, prof_lin, prof_qian, chen, wang, lin_xue, anon, day
):
    spec = admin.instrument_id("SPEC-01")
    cent1 = admin.instrument_id("CENT-01")
    mic = admin.instrument_id("MIC-01")
    rotor = admin.rotor_ids(cent1)[0]
    team1 = prof_lin.team_id()

    # No-team users may create personal waitlist entries; full response shape.
    first = lin_xue.add_waitlist(spec, day.at(10, 0), day.at(11, 0))
    assert first.status_code == 201, show(first)
    entry = first.json()
    entry_id = entry["id"]
    for field in (
        "id", "user_id", "team_id", "billing_account", "instrument_id", "rotor_ids",
        "start_at", "end_at", "status", "created_at", "offered_at", "offer_expires_at",
        "accepted_booking_id",
    ):
        assert field in entry, f"waitlist response missing {field}: {entry!r}"
    assert isinstance(entry_id, int)
    assert entry["user_id"] == lin_xue.id
    assert entry["team_id"] is None
    assert entry["billing_account"] == "personal"
    assert entry["instrument_id"] == spec
    assert entry["rotor_ids"] == []
    assert parse_dt(entry["start_at"]) == day.at(10, 0) and parse_dt(entry["end_at"]) == day.at(11, 0)
    assert entry["status"] == "waiting"
    parse_dt(entry["created_at"])
    assert entry["offered_at"] is None and entry["offer_expires_at"] is None
    assert entry["accepted_booking_id"] is None
    assert entry_id in {e["id"] for e in lin_xue.waitlist_entries()}

    # The slot being occupied does not prevent creating a waitlist entry.
    assert chen.book(spec, day.at(11, 0), day.at(12, 0)).status_code == 201
    occupied = lin_xue.add_waitlist(spec, day.at(11, 0), day.at(12, 0))
    assert occupied.status_code == 201, show(occupied)
    assert occupied.json()["status"] == "waiting"
    occupied_same = lin_xue.add_waitlist(spec, day.at(11, 0), day.at(12, 0))
    assert occupied_same.status_code == 201, show(occupied_same)

    # Balance is not checked when creating a team-billing waitlist entry.
    assert prof_qian.team_balance() == 100
    poor = prof_qian.add_waitlist(mic, day.at(13, 0), day.at(13, 30), account="team")
    assert poor.status_code == 201, show(poor)
    poor_body = poor.json()
    assert poor_body["status"] == "waiting"
    assert poor_body["billing_account"] == "team"
    assert poor_body["team_id"] == prof_qian.team_id()
    assert poor_body["user_id"] == prof_qian.id
    assert prof_qian.team_balance() == 100

    # Team billing requires a team and a valid authorisation at the start time.
    no_team = lin_xue.add_waitlist(spec, day.at(15, 0), day.at(15, 30), account="team",
                                   extra={"team_id": team1, "role": "admin"})
    expect_error(no_team, 403, "no_team")
    not_authorized = wang.add_waitlist(spec, day.at(15, 0), day.at(15, 30), account="team")
    expect_error(not_authorized, 403, "not_authorized")

    # Rotor set validation is the same as for bookings.
    expect_error(lin_xue.add_waitlist(cent1, day.at(16, 0), day.at(17, 0)), 422, "rotor_set_mismatch")
    expect_error(
        lin_xue.add_waitlist(cent1, day.at(16, 0), day.at(17, 0), rotor_ids=[rotor, rotor]),
        422,
        "rotor_set_mismatch",
    )
    rotor_ok = lin_xue.add_waitlist(cent1, day.at(16, 0), day.at(17, 0), rotor_ids=[rotor])
    assert rotor_ok.status_code == 201, show(rotor_ok)
    assert rotor_ok.json()["rotor_ids"] == [rotor]

    # Interval / instrument / billing account validation.
    for frm, until in [(day.at(18, 0), day.at(18, 0)), (day.at(18, 0), day.at(17, 0))]:
        bad = lin_xue.add_waitlist(spec, frm, until)
        assert bad.status_code == 422, show(bad)
    expect_error(lin_xue.add_waitlist(987654321, day.at(18, 0), day.at(19, 0)), 404)
    invalid_account = lin_xue.add_waitlist(spec, day.at(18, 0), day.at(19, 0), account="company")
    assert invalid_account.status_code == 422, show(invalid_account)

    # Forged identity/state fields are ignored.
    forged = lin_xue.add_waitlist(
        spec,
        day.at(14, 0),
        day.at(14, 30),
        extra={
            "user_id": wang.id,
            "team_id": team1,
            "role": "admin",
            "status": "accepted",
            "offered_at": iso(day.at(13, 0)),
            "offer_expires_at": iso(day.at(19, 0)),
            "accepted_booking_id": 12345,
        },
    )
    assert forged.status_code == 201, show(forged)
    forged_body = forged.json()
    assert forged_body["user_id"] == lin_xue.id
    assert forged_body["team_id"] is None
    assert forged_body["status"] == "waiting"
    assert forged_body["offered_at"] is None and forged_body["offer_expires_at"] is None
    assert forged_body["accepted_booking_id"] is None

    # Anonymous requests are rejected.
    expect_error(anon.get("/api/waitlist"), 401)
    anon_post = anon.post(
        "/api/waitlist",
        json={"instrument_id": spec, "start_at": iso(day.at(18, 0)), "end_at": iso(day.at(19, 0))},
    )
    expect_error(anon_post, 401)

    # Another user's GET list never shows these entries; DELETE of another user's entry is 404.
    assert entry_id not in {e["id"] for e in wang.waitlist_entries()}
    expect_error(wang.delete_waitlist(entry_id), 404)
    assert _entry(wang, entry_id) is None
    assert _offered(lin_xue, entry_id)["status"] == "waiting"

    # Owner can delete a waiting entry; it becomes cancelled and cannot be deleted twice.
    deleted = lin_xue.delete_waitlist(entry_id)
    assert deleted.status_code in (200, 204), show(deleted)
    assert _offered(lin_xue, entry_id)["status"] == "cancelled"
    expect_error(lin_xue.delete_waitlist(entry_id), 409, "not_cancellable")
    expect_error(lin_xue.accept_waitlist(entry_id), 409, "not_offered")


def test_waitlist_list_is_own_only_and_ordered(wang, lin_xue, day):
    spec = lin_xue.instrument_id("SPEC-01")
    ids = []
    for hour in (8, 9, 10):
        r = lin_xue.add_waitlist(spec, day.at(hour, 0), day.at(hour, 30))
        assert r.status_code == 201, show(r)
        ids.append(r.json()["id"])
    mine = lin_xue.waitlist_entries()
    assert all(e["user_id"] == lin_xue.id for e in mine)
    positions = {e["id"]: idx for idx, e in enumerate(mine)}
    assert positions[ids[0]] < positions[ids[1]] < positions[ids[2]]
    for older, newer in zip(mine, mine[1:]):
        t_old, t_new = parse_dt(older["created_at"]), parse_dt(newer["created_at"])
        assert t_old < t_new or (t_old == t_new and older["id"] < newer["id"]), (
            f"waitlist not ordered by (created_at, id) asc: {older['id']} then {newer['id']}"
        )
    w = wang.add_waitlist(spec, day.at(11, 0), day.at(11, 30))
    assert w.status_code == 201, show(w)
    wang_ids = [e["id"] for e in wang.waitlist_entries()]
    assert w.json()["id"] in wang_ids
    assert not (set(wang_ids) & set(ids))
    assert all(e["user_id"] == wang.id for e in wang.waitlist_entries())


def test_cancel_booking_offers_first_created_overlapping_waiting_entry(chen, wang, lin_xue, prof_zhao, day):
    spec = chen.instrument_id("SPEC-01")
    cent1 = chen.instrument_id("CENT-01")
    rotor = chen.rotor_ids(cent1)[0]

    r = chen.book(spec, day.at(13, 0), day.at(14, 0))
    assert r.status_code == 201, show(r)
    booking_id = r.json()["id"]

    # Created first: a non-overlapping window and another instrument. Neither may be offered.
    w0 = wang.add_waitlist(spec, day.at(15, 0), day.at(16, 0))
    other = lin_xue.add_waitlist(cent1, day.at(13, 0), day.at(14, 0), rotor_ids=[rotor])
    # Created before the later entry: the overlapping w_late must win over w_first.
    w_late = wang.add_waitlist(spec, day.at(13, 30), day.at(14, 0))
    w_first = lin_xue.add_waitlist(spec, day.at(13, 15), day.at(13, 45))
    for resp in (w0, other, w_late, w_first):
        assert resp.status_code == 201, show(resp)
    w0_id, other_id = w0.json()["id"], other.json()["id"]
    w_late_id, w_first_id = w_late.json()["id"], w_first.json()["id"]

    cancel = chen.cancel_booking(booking_id)
    assert cancel.status_code in (200, 201), show(cancel)

    late_entry = _offered(wang, w_late_id)
    _assert_offer_fields(late_entry)
    assert late_entry["instrument_id"] == spec and late_entry["user_id"] == wang.id
    assert _offered(lin_xue, w_first_id)["status"] == "waiting"
    assert _offered(lin_xue, w_first_id)["offered_at"] is None
    assert _offered(wang, w0_id)["status"] == "waiting"
    assert _offered(lin_xue, other_id)["status"] == "waiting"

    # The offered entry reserves its own window [13:30, 14:00) on SPEC-01.
    expect_error(prof_zhao.book(spec, day.at(13, 20), day.at(13, 50)), 409, "resource_conflict")
    assert prof_zhao.book(spec, day.at(12, 0), day.at(13, 0)).status_code == 201
    assert prof_zhao.book(spec, day.at(14, 0), day.at(14, 30)).status_code == 201

    # Cancelling the offered entry releases its hold and dispatches the next eligible entry.
    assert wang.delete_waitlist(w_late_id).status_code in (200, 204)
    assert _offered(wang, w_late_id)["status"] == "cancelled"
    next_entry = _offered(lin_xue, w_first_id)
    _assert_offer_fields(next_entry)
    assert _offered(wang, w0_id)["status"] == "waiting"
    assert _offered(lin_xue, other_id)["status"] == "waiting"


def test_offer_accept_creates_booking_once_and_blocks_repeat(chen, wang, lin_xue, day):
    spec = chen.instrument_id("SPEC-01")
    half, _ = chen.current_price(spec)
    start, end = day.at(10, 0), day.at(11, 0)
    r = chen.book(spec, start, end)
    assert r.status_code == 201, show(r)
    w = lin_xue.add_waitlist(spec, start, end)
    assert w.status_code == 201, show(w)
    w_id = w.json()["id"]
    assert chen.cancel_booking(r.json()["id"]).status_code in (200, 201)
    entry = _offered(lin_xue, w_id)
    _assert_offer_fields(entry)

    # Only the owner may accept.
    expect_error(wang.accept_waitlist(w_id), 404)
    assert _offered(lin_xue, w_id)["status"] == "offered"

    before = lin_xue.personal_balance()
    accepted = lin_xue.accept_waitlist(w_id)
    assert accepted.status_code == 201, show(accepted)
    booking = accepted.json()
    assert isinstance(booking["id"], int) and booking["status"] == "active"
    assert booking["instrument_id"] == spec
    assert parse_dt(booking["start_at"]) == start and parse_dt(booking["end_at"]) == end
    total = assert_segments(booking["bill_segments"], start, end, half)
    assert total == 2 * half
    assert booking["price_cents"] == booking["total_cents"] == booking["charged_cents"] == total
    assert booking["billing_account"] == "personal" and booking["team_id"] is None
    assert booking["rotor_ids"] == []
    assert booking["price_version"]["half_hour_price_cents"] == half
    assert lin_xue.personal_balance() == before - total

    after_entry = _offered(lin_xue, w_id)
    assert after_entry["status"] == "accepted"
    assert after_entry["accepted_booking_id"] == booking["id"]
    assert after_entry["offered_at"] is not None and after_entry["offer_expires_at"] is not None

    # A final-state entry cannot be accepted/deleted again; only one booking exists.
    expect_error(lin_xue.accept_waitlist(w_id), 409, "not_offered")
    expect_error(lin_xue.delete_waitlist(w_id), 409, "not_cancellable")
    expect_error(wang.accept_waitlist(w_id), 404)
    matches = _booking_for_window(lin_xue, spec, start, end)
    assert len(matches) == 1 and matches[0]["id"] == booking["id"]
    assert lin_xue.personal_balance() == before - total


def test_offer_reserves_rotor_and_accepts_on_team_account(
    admin, prof_lin, chen, wang, prof_zhao, day
):
    cent1 = admin.instrument_id("CENT-01")
    cent2 = admin.instrument_id("CENT-02")
    spec = admin.instrument_id("SPEC-01")
    rotor = chen.rotor_ids(cent1)[0]
    half, _ = chen.current_price(cent1)
    start, end = day.at(16, 0), day.at(17, 0)
    team1 = prof_lin.team_id()

    r = chen.book(cent1, start, end, rotor_ids=[rotor])
    assert r.status_code == 201, show(r)
    auth = prof_lin.authorize(wang.id, day.at(15, 0), day.at(17, 30))
    assert auth.status_code == 201, show(auth)
    w = wang.add_waitlist(cent1, start, end, account="team", rotor_ids=[rotor])
    assert w.status_code == 201, show(w)
    w_id = w.json()["id"]
    assert chen.cancel_booking(r.json()["id"]).status_code in (200, 201)

    entry = _offered(wang, w_id)
    _assert_offer_fields(entry)
    assert entry["billing_account"] == "team" and entry["team_id"] == team1
    assert entry["rotor_ids"] == [rotor]

    # The offer holds CENT-01 and ROT-8A; CENT-02 shares ROT-8A and is blocked too.
    expect_error(
        prof_zhao.book(cent2, start, end, rotor_ids=[rotor]), 409, "resource_conflict"
    )
    expect_error(
        prof_zhao.book(cent1, start, end, rotor_ids=[rotor]), 409, "resource_conflict"
    )
    blocked_maint = admin.post(
        "/api/admin/maintenance",
        json={"rotor_id": rotor, "start_at": iso(start), "end_at": iso(end)},
    )
    expect_error(blocked_maint, 409, "resource_conflict")
    # An unrelated instrument is still bookable.
    assert prof_zhao.book(spec, start, end).status_code == 201

    team_before = prof_lin.team_balance()
    wang_personal = wang.personal_balance()
    accepted = wang.accept_waitlist(w_id)
    assert accepted.status_code == 201, show(accepted)
    booking = accepted.json()
    total = assert_segments(booking["bill_segments"], start, end, half)
    assert total == 2 * half
    assert booking["billing_account"] == "team" and booking["team_id"] == team1
    assert booking["rotor_ids"] == [rotor]
    assert booking["charged_cents"] == booking["total_cents"] == booking["price_cents"] == total
    assert prof_lin.team_balance() == team_before - total
    assert wang.personal_balance() == wang_personal
    assert _offered(wang, w_id)["accepted_booking_id"] == booking["id"]


def test_offer_skips_revoked_authorization_and_insufficient_balance(
    prof_lin, prof_qian, chen, wang, lin_xue, prof_zhao, day
):
    spec = chen.instrument_id("SPEC-01")
    half, _ = chen.current_price(spec)
    r = chen.book(spec, day.at(10, 0), day.at(11, 0))
    assert r.status_code == 201, show(r)
    booking_id = r.json()["id"]

    auth = prof_lin.authorize(wang.id, day.at(9, 0), day.at(12, 0))
    assert auth.status_code == 201, show(auth)
    wang_w = wang.add_waitlist(spec, day.at(10, 15), day.at(10, 45), account="team")
    assert wang_w.status_code == 201, show(wang_w)
    wang_id = wang_w.json()["id"]
    assert prof_lin.revoke_authorization(auth.json()["id"]).status_code in (200, 204)

    # team 3 has 100 cents; 30 minutes on SPEC costs 2 half-hour units.
    assert prof_qian.team_balance() == 100
    assert 2 * half > 100
    qian_w = prof_qian.add_waitlist(spec, day.at(10, 15), day.at(10, 45), account="team")
    assert qian_w.status_code == 201, show(qian_w)
    qian_id = qian_w.json()["id"]
    lin_w = lin_xue.add_waitlist(spec, day.at(10, 15), day.at(10, 45))
    assert lin_w.status_code == 201, show(lin_w)
    lin_id = lin_w.json()["id"]

    team1_before = prof_lin.team_balance()
    assert chen.cancel_booking(booking_id).status_code in (200, 201)

    # wang (revoked authorisation) and qian (balance too low) are skipped.
    assert _offered(wang, wang_id)["status"] == "waiting"
    assert _offered(wang, wang_id)["offered_at"] is None
    assert _offered(prof_qian, qian_id)["status"] == "waiting"
    assert _offered(lin_xue, lin_id)["status"] == "offered"
    assert prof_qian.team_balance() == 100
    assert prof_lin.team_balance() == team1_before
    # The offered entry now holds the window.
    expect_error(prof_zhao.book(spec, day.at(10, 20), day.at(10, 40)), 409, "resource_conflict")


def test_offer_skips_entries_whose_window_is_still_occupied(
    chen, wang, lin_xue, prof_zhao, day
):
    spec = chen.instrument_id("SPEC-01")
    b1 = chen.book(spec, day.at(10, 0), day.at(11, 0))
    b2 = prof_zhao.book(spec, day.at(11, 0), day.at(12, 0))
    assert b1.status_code == 201 and b2.status_code == 201

    # w_occ overlaps both bookings and was created before w_ok.
    w_occ = wang.add_waitlist(spec, day.at(10, 30), day.at(11, 30))
    w_ok = lin_xue.add_waitlist(spec, day.at(10, 15), day.at(10, 45))
    assert w_occ.status_code == 201 and w_ok.status_code == 201
    occ_id, ok_id = w_occ.json()["id"], w_ok.json()["id"]

    assert chen.cancel_booking(b1.json()["id"]).status_code in (200, 201)
    # [11:00, 12:00) is still occupied, so w_occ cannot be placed; w_ok is free.
    assert _offered(wang, occ_id)["status"] == "waiting"
    assert _offered(lin_xue, ok_id)["status"] == "offered"
    assert prof_zhao.booking(b2.json()["id"])["status"] == "active"


def test_cancel_or_delete_offered_releases_hold_and_dispatches_next(
    chen, wang, lin_xue, prof_zhao, day
):
    spec = chen.instrument_id("SPEC-01")
    start, end = day.at(10, 0), day.at(11, 0)
    b = chen.book(spec, start, end)
    assert b.status_code == 201, show(b)
    w1 = wang.add_waitlist(spec, start, end)
    w2 = lin_xue.add_waitlist(spec, start, end)
    assert w1.status_code == 201 and w2.status_code == 201
    w1_id, w2_id = w1.json()["id"], w2.json()["id"]

    assert chen.cancel_booking(b.json()["id"]).status_code in (200, 201)
    assert _offered(wang, w1_id)["status"] == "offered"
    assert _offered(lin_xue, w2_id)["status"] == "waiting"
    expect_error(prof_zhao.book(spec, start, end), 409, "resource_conflict")

    # Non-owner cannot delete an entry.
    expect_error(prof_zhao.delete_waitlist(w2_id), 404)
    assert _offered(lin_xue, w2_id)["status"] == "waiting"

    # Owner cancels the offered w1 -> w2 is dispatched and now holds the window.
    assert wang.delete_waitlist(w1_id).status_code in (200, 204)
    assert _offered(wang, w1_id)["status"] == "cancelled"
    assert _offered(lin_xue, w2_id)["status"] == "offered"
    expect_error(prof_zhao.book(spec, start, end), 409, "resource_conflict")
    expect_error(wang.delete_waitlist(w1_id), 409, "not_cancellable")

    # Cancelling the last offered entry frees the resource completely.
    assert lin_xue.delete_waitlist(w2_id).status_code in (200, 204)
    assert _offered(lin_xue, w2_id)["status"] == "cancelled"
    ok = prof_zhao.book(spec, start, end)
    assert ok.status_code == 201, show(ok)


def test_waitlist_cross_midnight_offer_accept_billing(chen, lin_xue, day):
    spec = chen.instrument_id("SPEC-01")
    half, _ = chen.current_price(spec)
    start, end = day.at(23, 20), day.at(0, 10, day_offset=1)
    b = chen.book(spec, start, end)
    assert b.status_code == 201, show(b)
    w = lin_xue.add_waitlist(spec, start, end)
    assert w.status_code == 201, show(w)
    w_id = w.json()["id"]
    assert chen.cancel_booking(b.json()["id"]).status_code in (200, 201)
    _assert_offer_fields(_offered(lin_xue, w_id))
    before = lin_xue.personal_balance()
    accepted = lin_xue.accept_waitlist(w_id)
    assert accepted.status_code == 201, show(accepted)
    body = accepted.json()
    total = assert_segments(body["bill_segments"], start, end, half)
    assert total == 3 * half
    assert len(body["bill_segments"]) == 2
    assert body["price_cents"] == body["total_cents"] == body["charged_cents"] == total
    assert lin_xue.personal_balance() == before - total


def test_team_leader_waitlist_offer_when_balance_covers_current_price(
    admin, prof_qian, chen, day
):
    bal = admin.instrument_id("BAL-01")
    current, _ = admin.current_price(bal)
    if current != 50:
        priced = admin.post(f"/api/admin/instruments/{bal}/price", json={"half_hour_price_cents": 50})
        assert priced.status_code == 201, show(priced)
    start, end = day.at(10, 0), day.at(11, 0)
    b = chen.book(bal, start, end)  # 2 units * 50 = 100 cents
    assert b.status_code == 201, show(b)
    # team 3 leader: leader is naturally eligible; balance 100 >= estimate 50 for 30 minutes.
    assert prof_qian.team_balance() == 100
    w = prof_qian.add_waitlist(bal, day.at(10, 0), day.at(10, 30), account="team")
    assert w.status_code == 201, show(w)
    w_id = w.json()["id"]
    assert chen.cancel_booking(b.json()["id"]).status_code in (200, 201)
    entry = _offered(prof_qian, w_id)
    _assert_offer_fields(entry)
    assert entry["status"] == "offered" and entry["billing_account"] == "team"
    assert prof_qian.team_balance() == 100  # no charge until acceptance
    deleted = prof_qian.delete_waitlist(w_id)
    assert deleted.status_code in (200, 204), show(deleted)
    assert prof_qian.team_balance() == 100


def test_waitlist_acceptance_uses_price_version_at_accept_time(admin, chen, lin_xue, day):
    bal = admin.instrument_id("BAL-01")
    p0, _ = admin.current_price(bal)
    start, end = day.at(10, 0), day.at(10, 30)
    b = chen.book(bal, start, end)
    assert b.status_code == 201, show(b)
    w = lin_xue.add_waitlist(bal, start, end)
    assert w.status_code == 201, show(w)
    w_id = w.json()["id"]
    assert chen.cancel_booking(b.json()["id"]).status_code in (200, 201)
    _assert_offer_fields(_offered(lin_xue, w_id))

    # Reprice after the offer was issued but before acceptance.
    new_price = next(p for p in (111, 222, 333, 444, 555, 666, 2501, 3999, 12345) if p != p0)
    priced = admin.post(f"/api/admin/instruments/{bal}/price", json={"half_hour_price_cents": new_price})
    assert priced.status_code == 201, show(priced)
    version = priced.json()

    before = lin_xue.personal_balance()
    accepted = lin_xue.accept_waitlist(w_id)
    assert accepted.status_code == 201, show(accepted)
    body = accepted.json()
    total = assert_segments(body["bill_segments"], start, end, new_price)
    assert total == new_price
    assert body["total_cents"] == body["price_cents"] == body["charged_cents"] == new_price
    assert body["price_version"]["version_no"] == version["version_no"]
    assert body["price_version"]["half_hour_price_cents"] == new_price
    assert lin_xue.personal_balance() == before - new_price


def test_accept_insufficient_funds_keeps_entry_offered(admin, prof_zhao, chen, long_day, day):
    """Drain team 2 so the accept (not the dispatch) fails with 402.

    Dispatch eligibility checks the balance at offer time (>= cost); a later
    spend makes acceptance underfunded. The entry must stay offered.
    """
    mic = admin.instrument_id("MIC-01")
    spec = admin.instrument_id("SPEC-01")
    w_start, w_end = day.at(10, 0), day.at(10, 30)
    cost = admin.quote(mic, w_start, w_end).json()["total_cents"]
    spec_half, _ = admin.current_price(spec)
    assert cost > 0 and spec_half > 0

    balance = prof_zhao.team_balance()
    if balance < cost:
        top = prof_zhao.topup(cost - balance)
        assert top.status_code in (200, 201), show(top)
        balance = prof_zhao.team_balance()
    assert balance >= cost

    # Spend whole SPEC half-hour units while keeping at least cost cents.
    units = (balance - cost) // spec_half
    drain_start = long_day.at(6, 0)
    if units:
        drain = prof_zhao.book(
            spec, drain_start, drain_start + timedelta(minutes=30 * units), account="team"
        )
        assert drain.status_code == 201, show(drain)
    remaining = prof_zhao.team_balance()
    assert cost <= remaining < cost + spec_half, (
        f"drain arithmetic failed: remaining={remaining}, cost={cost}, spec_half={spec_half}"
    )

    # Trigger a team-billing offer for the leader (balance still covers the estimate).
    chen_booking = chen.book(mic, w_start, w_end)
    assert chen_booking.status_code == 201, show(chen_booking)
    w = prof_zhao.add_waitlist(mic, w_start, w_end, account="team")
    assert w.status_code == 201, show(w)
    w_id = w.json()["id"]
    assert chen.cancel_booking(chen_booking.json()["id"]).status_code in (200, 201)
    entry = _offered(prof_zhao, w_id)
    _assert_offer_fields(entry)

    # Spend one more SPEC half-hour unit so the balance is now below cost.
    spend_start = long_day.at(1, 0, day_offset=30)
    spend = prof_zhao.book(spec, spend_start, spend_start + timedelta(minutes=30), account="team")
    assert spend.status_code == 201, show(spend)
    after_spend = prof_zhao.team_balance()
    assert after_spend < cost

    failed = prof_zhao.accept_waitlist(w_id)
    expect_error(failed, 402, "insufficient_funds")
    assert prof_zhao.team_balance() == after_spend
    still = _offered(prof_zhao, w_id)
    assert still["status"] == "offered", f"failed accept must keep entry offered: {still!r}"
    assert still["accepted_booking_id"] is None
    assert _booking_for_window(prof_zhao, mic, w_start, w_end) == []


def test_offer_expiry_direct_accept_get_and_delete(admin, chen, wang, lin_xue, day):
    """One wait covers three lazy-expiry entry points (slow; needs short TTL)."""
    spec = admin.instrument_id("SPEC-01")
    windows = {
        "A": (day.at(9, 0), day.at(10, 0)),
        "B": (day.at(11, 0), day.at(12, 0)),
        "C": (day.at(13, 0), day.at(14, 0)),
    }
    first_ids: dict[str, int] = {}
    next_ids: dict[str, int] = {}
    booking_ids: dict[str, int] = {}
    for name, (s, e) in windows.items():
        b = chen.book(spec, s, e)
        assert b.status_code == 201, show(b)
        booking_ids[name] = b.json()["id"]
        w1 = wang.add_waitlist(spec, s, e)
        w2 = lin_xue.add_waitlist(spec, s, e)
        assert w1.status_code == 201 and w2.status_code == 201
        first_ids[name] = w1.json()["id"]
        next_ids[name] = w2.json()["id"]
    for name, (s, e) in windows.items():
        assert chen.cancel_booking(booking_ids[name]).status_code in (200, 201)
        _assert_offer_fields(_offered(wang, first_ids[name]))
        assert _offered(lin_xue, next_ids[name])["status"] == "waiting"

    entries = {name: _offered(wang, first_ids[name]) for name in first_ids}
    remaining = max(
        (parse_dt(e["offer_expires_at"]) - datetime.now(timezone.utc)).total_seconds()
        for e in entries.values()
    )
    if remaining > 180:
        pytest.skip(
            "offer TTL is too long for live expiry checks: start the service with "
            "LABSLOT_OFFER_TTL_SECONDS<=180 (recommended 15) for the full API run"
        )
    time.sleep(max(remaining, 0) + 2.0)

    # Path A: accept arrives after expiry without any earlier lazy read.
    expired_accept = wang.accept_waitlist(first_ids["A"])
    expect_error(expired_accept, 409, "offer_expired")
    assert _booking_for_window(wang, spec, *windows["A"]) == []
    # The expired entry was marked and its window was offered to the next entry.
    a_entry = _offered(wang, first_ids["A"])
    assert a_entry["status"] == "expired" and a_entry["accepted_booking_id"] is None
    assert _offered(lin_xue, next_ids["A"])["status"] == "offered"

    # Path B/C: GET /api/waitlist lazily expires both remaining offers and dispatches next.
    listed = {e["id"]: e for e in wang.waitlist_entries()}
    for name in ("B", "C"):
        assert listed[first_ids[name]]["status"] == "expired", f"GET did not expire entry {name}"
        assert listed[first_ids[name]]["accepted_booking_id"] is None
        assert _offered(lin_xue, next_ids[name])["status"] == "offered", (
            f"expiry of {name} did not dispatch next eligible entry"
        )
    # An already-expired entry can no longer be accepted, nor deleted as cancellable.
    expect_error(wang.accept_waitlist(first_ids["B"]), 409)
    assert _booking_for_window(wang, spec, *windows["B"]) == []
    expect_error(wang.delete_waitlist(first_ids["C"]), 409, "not_cancellable")
    assert _offered(wang, first_ids["C"])["status"] == "expired"
    for name in windows:
        assert _booking_for_window(wang, spec, *windows[name]) == []
