"""C2: cross-day bookings, required rotor packages, atomic resource holds,
database-backed conflicts and maintenance over instruments or rotors."""
from __future__ import annotations

from datetime import timedelta

from _util import (
    assert_segments,
    contains_code,
    expect_error,
    expected_bill,
    iso,
    parse_dt,
    show,
)


def _cent(slot, start_h, start_m, end_h, end_m, end_day=0):
    return slot.at(start_h, start_m), slot.at(end_h, end_m, day_offset=end_day)


def test_cross_day_and_multi_day_bookings_are_allowed(chen, day):
    spec_id = chen.instrument_id("SPEC-01")
    half, _ = chen.current_price(spec_id)

    # Single day window would have passed before; crossing midnight must now work.
    start, end = day.at(23, 20), day.at(0, 10, day_offset=1)
    before = chen.personal_balance()
    resp = chen.book(spec_id, start, end)
    assert resp.status_code == 201, show(resp)
    body = resp.json()
    total = assert_segments(body["bill_segments"], start, end, half)
    assert total == 3 * half  # 40 min -> 2 units + 10 min -> 1 unit
    assert body["price_cents"] == body["total_cents"] == body["charged_cents"] == total
    assert chen.personal_balance() == before - total

    # A three-day window is split at each UTC midnight.
    start2, end2 = day.at(22, 0, day_offset=2), day.at(2, 0, day_offset=4)
    resp2 = chen.book(spec_id, start2, end2)
    assert resp2.status_code == 201, show(resp2)
    body2 = resp2.json()
    total2 = assert_segments(body2["bill_segments"], start2, end2, half)
    assert total2 == (4 + 48 + 4) * half
    assert body2["price_cents"] == body2["total_cents"] == body2["charged_cents"] == total2

    # end_at <= start_at is still rejected.
    for start_bad, end_bad in [
        (day.at(8, 0), day.at(8, 0)),
        (day.at(9, 0), day.at(8, 0)),
        (day.at(0, 10, day_offset=1), day.at(23, 20)),
    ]:
        bad = chen.book(spec_id, start_bad, end_bad)
        assert bad.status_code == 422, show(bad)


def test_required_rotor_set_must_match_exactly(admin, chen, wang, day):
    cent1 = admin.instrument_id("CENT-01")
    cent2 = admin.instrument_id("CENT-02")
    spec = admin.instrument_id("SPEC-01")
    r1 = chen.rotor_ids(cent1)
    r2 = chen.rotor_ids(cent2)
    assert r1 and r2, (
        "instrument detail must expose required rotors (with ids) for the booking form: "
        f"CENT-01={admin.instrument_detail(cent1)!r}"
    )
    assert set(r1) == set(r2), f"CENT-01 and CENT-02 must share ROT-8A: {r1} vs {r2}"
    assert contains_code(admin.instrument_detail(cent1), "ROT-8A")
    assert contains_code(admin.instrument_detail(cent2), "ROT-8A")
    rotor = r1[0]

    before = chen.personal_balance()
    existing = {b["id"] for b in chen.bookings()}
    start, end = day.at(10, 0), day.at(11, 0)

    # Missing / empty / duplicated / extra / wrong rotors are all rejected.
    missing = chen.book(cent1, start, end)
    expect_error(missing, 422, "rotor_set_mismatch")
    expect_error(chen.book(cent1, start, end, rotor_ids=[]), 422, "rotor_set_mismatch")
    expect_error(chen.book(cent1, start, end, rotor_ids=[rotor, rotor]), 422, "rotor_set_mismatch")
    expect_error(chen.book(cent1, start, end, rotor_ids=[rotor, 987654321]), 422, "rotor_set_mismatch")
    expect_error(chen.book(cent1, start, end, rotor_ids=[987654321]), 422, "rotor_set_mismatch")
    # Rotor instruments need rotors on both instruments.
    expect_error(chen.book(cent2, start, end), 422, "rotor_set_mismatch")
    expect_error(chen.book(cent2, start, end, rotor_ids=[]), 422, "rotor_set_mismatch")
    assert chen.personal_balance() == before
    assert {b["id"] for b in chen.bookings()} == existing

    # Correct set succeeds and echoes the rotor ids.
    ok = chen.book(cent1, start, end, rotor_ids=[rotor])
    assert ok.status_code == 201, show(ok)
    assert ok.json()["rotor_ids"] == [rotor]
    ok2 = chen.book(cent2, day.at(11, 0), day.at(12, 0), rotor_ids=[rotor])
    assert ok2.status_code == 201, show(ok2)
    assert ok2.json()["rotor_ids"] == [rotor]

    # Instruments without required rotors accept only an empty/omitted set.
    w = day.at(12, 0)
    for rotor_ids in ([rotor], [987654321]):
        expect_error(chen.book(spec, w, w + timedelta(hours=1), rotor_ids=rotor_ids), 422, "rotor_set_mismatch")
    expect_error(
        chen.book(spec, w, w + timedelta(hours=1), rotor_ids=[rotor, rotor]),
        422,
        "rotor_set_mismatch",
    )
    explicit_empty = chen.book(spec, w, w + timedelta(hours=1), rotor_ids=[])
    assert explicit_empty.status_code == 201, show(explicit_empty)
    assert explicit_empty.json()["rotor_ids"] == []
    omitted = chen.book(spec, w + timedelta(hours=1), w + timedelta(hours=2))
    assert omitted.status_code == 201, show(omitted)
    assert omitted.json()["rotor_ids"] == []
    mic = chen.instrument_id("MIC-01")
    assert chen.book(mic, w, w + timedelta(hours=1)).status_code == 201
    expect_error(
        chen.book(mic, w + timedelta(hours=1), w + timedelta(hours=2), rotor_ids=[rotor]),
        422,
        "rotor_set_mismatch",
    )


def test_half_open_adjacency_and_overlap_conflicts(chen, wang, day):
    spec = chen.instrument_id("SPEC-01")
    # [08,09) [09,10) [10,11) [11,12) adjacent windows can coexist.
    assert chen.book(spec, day.at(9, 0), day.at(10, 0)).status_code == 201
    assert chen.book(spec, day.at(10, 0), day.at(11, 0)).status_code == 201
    assert wang.book(spec, day.at(11, 0), day.at(12, 0)).status_code == 201
    assert wang.book(spec, day.at(8, 0), day.at(9, 0)).status_code == 201

    before = wang.personal_balance()
    existing = {b["id"] for b in wang.bookings()}
    for s, e in [
        (day.at(9, 30), day.at(10, 30)),   # overlaps chen [09,10) and [10,11)
        (day.at(10, 30), day.at(11, 0)),   # overlaps chen [10,11)
        (day.at(11, 0), day.at(12, 0)),    # exactly wang's own active booking
        (day.at(10, 30), day.at(11, 30)),  # reversed-order overlap across two bookings
        (day.at(8, 30), day.at(9, 30)),    # overlaps chen [09,10)
    ]:
        r = wang.book(spec, s, e)
        expect_error(r, 409, "resource_conflict")
    assert wang.personal_balance() == before
    assert {b["id"] for b in wang.bookings()} == existing


def test_shared_required_rotor_conflicts_across_instruments(chen, wang, day):
    cent1 = chen.instrument_id("CENT-01")
    cent2 = chen.instrument_id("CENT-02")
    rotor = chen.rotor_ids(cent1)[0]
    assert rotor == wang.rotor_ids(cent2)[0]

    # A rotor hold on CENT-01 blocks CENT-02 for the same rotor time window.
    assert chen.book(cent1, day.at(13, 0), day.at(14, 0), rotor_ids=[rotor]).status_code == 201
    before = wang.personal_balance()
    existing = {b["id"] for b in wang.bookings()}
    expect_error(
        wang.book(cent2, day.at(13, 30), day.at(14, 30), rotor_ids=[rotor]),
        409,
        "resource_conflict",
    )
    assert wang.personal_balance() == before
    assert {b["id"] for b in wang.bookings()} == existing

    # Adjacent rotor windows are independent: [12,13) and [14,15) are allowed.
    assert wang.book(cent2, day.at(12, 0), day.at(13, 0), rotor_ids=[rotor]).status_code == 201
    assert wang.book(cent2, day.at(14, 0), day.at(15, 0), rotor_ids=[rotor]).status_code == 201

    # And the reverse direction: a CENT-02 hold blocks CENT-01.
    assert chen.book(cent2, day.at(16, 0), day.at(17, 0), rotor_ids=[rotor]).status_code == 201
    expect_error(
        wang.book(cent1, day.at(16, 30), day.at(17, 30), rotor_ids=[rotor]),
        409,
        "resource_conflict",
    )


def test_failed_package_is_atomic_no_hold_no_charge(admin, chen, wang, prof_lin, prof_zhao, day):
    cent1 = admin.instrument_id("CENT-01")
    cent2 = admin.instrument_id("CENT-02")
    rotor = chen.rotor_ids(cent1)[0]

    def maint(**payload):
        return admin.post("/api/admin/maintenance", json=payload)

    # --- Scenario A: instrument free, rotor busy --------------------------------
    a_start, a_end = day.at(10, 0), day.at(11, 0)
    assert chen.book(cent1, a_start, a_end, rotor_ids=[rotor]).status_code == 201
    wang_before = wang.personal_balance()
    wang_ids = {b["id"] for b in wang.bookings()}
    expect_error(wang.book(cent2, a_start, a_end, rotor_ids=[rotor]), 409, "resource_conflict")
    assert wang.personal_balance() == wang_before
    assert {b["id"] for b in wang.bookings()} == wang_ids
    # CENT-02's instrument resource must not have been left occupied by the failed package.
    r = maint(instrument_id=cent2, start_at=iso(a_start), end_at=iso(a_end))
    assert r.status_code in (200, 201), show(r)
    # Cancel the legitimate hold; the rotor must then be free (the failed attempt leaked nothing).
    assert chen.cancel_booking(_find_booking(chen, cent1, a_start)).status_code in (200, 201)
    r = maint(rotor_id=rotor, start_at=iso(a_start), end_at=iso(a_end))
    assert r.status_code in (200, 201), f"failed package leaked a rotor hold: {show(r)}"
    r = maint(instrument_id=cent1, start_at=iso(a_start), end_at=iso(a_end))
    assert r.status_code in (200, 201), f"released booking left an instrument hold: {show(r)}"

    # --- Scenario B: rotor free, instrument busy --------------------------------
    b_start, b_end = day.at(11, 0), day.at(12, 0)
    r = maint(instrument_id=cent2, start_at=iso(b_start), end_at=iso(b_end))
    assert r.status_code in (200, 201), show(r)
    wang_before = wang.personal_balance()
    wang_ids = {b["id"] for b in wang.bookings()}
    expect_error(wang.book(cent2, b_start, b_end, rotor_ids=[rotor]), 409, "resource_conflict")
    assert wang.personal_balance() == wang_before
    assert {b["id"] for b in wang.bookings()} == wang_ids
    # The rotor was free before and must remain free after the rejected package.
    r = maint(rotor_id=rotor, start_at=iso(b_start), end_at=iso(b_end))
    assert r.status_code in (200, 201), f"failed package leaked a rotor hold: {show(r)}"

    # --- Scenario C: team billing atomicity -------------------------------------
    c_start, c_end = day.at(13, 0), day.at(14, 0)
    before_team2 = prof_zhao.team_balance()
    zhao_ids = {b["id"] for b in prof_zhao.bookings()}
    assert prof_lin.book(cent1, c_start, c_end, account="team", rotor_ids=[rotor]).status_code == 201
    expect_error(
        prof_zhao.book(cent2, c_start, c_end, account="team", rotor_ids=[rotor]),
        409,
        "resource_conflict",
    )
    assert prof_zhao.team_balance() == before_team2
    assert {b["id"] for b in prof_zhao.bookings()} == zhao_ids
    assert prof_lin.cancel_booking(_find_booking(prof_lin, cent1, c_start)).status_code in (200, 201)
    assert prof_zhao.team_balance() == before_team2
    r = maint(rotor_id=rotor, start_at=iso(c_start), end_at=iso(c_end))
    assert r.status_code in (200, 201), f"failed team package leaked a rotor hold: {show(r)}"
    r = maint(instrument_id=cent2, start_at=iso(c_start), end_at=iso(c_end))
    assert r.status_code in (200, 201), f"failed team package leaked an instrument hold: {show(r)}"


def _find_booking(actor, instrument_id, start):
    for item in actor.bookings():
        if item.get("instrument_id") == instrument_id and parse_dt(item["start_at"]) == parse_dt(start):
            if item.get("status") == "active":
                return item["id"]
    raise AssertionError(f"active booking not found for instrument {instrument_id} at {start}")


def test_maintenance_on_rotor_and_instrument(admin, chen, prof_lin, anon, day):
    cent1 = admin.instrument_id("CENT-01")
    cent2 = admin.instrument_id("CENT-02")
    spec = admin.instrument_id("SPEC-01")
    rotor = chen.rotor_ids(cent1)[0]

    def maint(actor, **payload):
        return actor.post("/api/admin/maintenance", json=payload)

    w_start, w_end = day.at(10, 0), day.at(11, 0)
    first = maint(admin, rotor_id=rotor, start_at=iso(w_start), end_at=iso(w_end), reason="转子保养")
    assert first.status_code in (200, 201), show(first)

    # Rotor maintenance blocks both instruments sharing the rotor, not unrelated instruments.
    expect_error(chen.book(cent1, w_start, w_end, rotor_ids=[rotor]), 409, "resource_conflict")
    expect_error(chen.book(cent2, w_start, w_end, rotor_ids=[rotor]), 409, "resource_conflict")
    spec_ok = chen.book(spec, w_start, w_end)
    assert spec_ok.status_code == 201, show(spec_ok)
    # Adjacent booking after the maintenance end is allowed.
    after = chen.book(cent1, day.at(11, 0), day.at(12, 0), rotor_ids=[rotor])
    assert after.status_code == 201, show(after)
    # Overlapping maintenance on the same rotor is rejected; on a separate resource is fine.
    expect_error(
        maint(admin, rotor_id=rotor, start_at=iso(day.at(10, 30)), end_at=iso(day.at(11, 30))),
        409,
        "resource_conflict",
    )
    other_resource = maint(admin, instrument_id=cent1, start_at=iso(w_start), end_at=iso(w_end))
    assert other_resource.status_code in (200, 201), show(other_resource)
    # Instrument maintenance overlapping an active booking is rejected.
    expect_error(
        maint(admin, instrument_id=spec, start_at=iso(day.at(10, 30)), end_at=iso(day.at(11, 0))),
        409,
        "resource_conflict",
    )

    # Exactly one of instrument_id / rotor_id must be provided.
    both = maint(admin, instrument_id=cent1, rotor_id=rotor, start_at=iso(w_start), end_at=iso(w_end))
    assert both.status_code == 422, show(both)
    neither = maint(admin, start_at=iso(w_start), end_at=iso(w_end))
    assert neither.status_code == 422, show(neither)
    expect_error(
        maint(admin, instrument_id=987654321, start_at=iso(w_start), end_at=iso(w_end)),
        404,
    )
    expect_error(
        maint(admin, rotor_id=987654321, start_at=iso(w_start), end_at=iso(w_end)),
        404,
    )
    bad_range = maint(admin, instrument_id=cent2, start_at=iso(w_start), end_at=iso(w_start))
    assert bad_range.status_code == 422, show(bad_range)

    expect_error(
        maint(prof_lin, instrument_id=cent2, start_at=iso(day.at(15, 0)), end_at=iso(day.at(16, 0))),
        403,
    )
    expect_error(
        maint(anon, instrument_id=cent2, start_at=iso(day.at(15, 0)), end_at=iso(day.at(16, 0))),
        401,
    )

    # Availability over the maintenance window checks the rotor too.
    resp = anon.get(
        "/api/instruments",
        params={"available_from": iso(w_start), "available_to": iso(w_end)},
    )
    assert resp.status_code == 200, show(resp)
    codes = {item["code"] for item in resp.json()}
    assert "CENT-01" not in codes and "CENT-02" not in codes and "SPEC-01" not in codes
    assert {"MIC-01", "BAL-01"} <= codes


def test_availability_filter_checks_instrument_and_all_rotors(admin, chen, anon, day):
    cent1 = admin.instrument_id("CENT-01")
    cent2 = admin.instrument_id("CENT-02")
    rotor = chen.rotor_ids(cent1)[0]
    all_codes = {"MIC-01", "SPEC-01", "CENT-01", "CENT-02", "BAL-01"}

    def available(start, end):
        resp = anon.get(
            "/api/instruments",
            params={"available_from": iso(start), "available_to": iso(end)},
        )
        assert resp.status_code == 200, show(resp)
        items = resp.json()
        ids = [i["id"] for i in items]
        assert ids == sorted(ids), "instruments must stay sorted by id"
        return {i["code"] for i in items}

    w1 = (day.at(10, 0), day.at(11, 0))
    w2 = (day.at(12, 0), day.at(13, 0))
    assert available(*w1) == all_codes
    assert chen.book(cent1, w1[0], w1[1], rotor_ids=[rotor]).status_code == 201
    # CENT-01 is busy on its instrument; CENT-02 is free itself but shares the rotor.
    assert available(*w1) == {"MIC-01", "SPEC-01", "BAL-01"}
    # Half-open boundaries: touching windows do not block availability.
    assert available(day.at(11, 0), day.at(12, 0)) == all_codes
    assert available(day.at(9, 0), day.at(10, 0)) == all_codes

    # Rotor maintenance removes both rotor instruments from availability.
    r = admin.post(
        "/api/admin/maintenance",
        json={"rotor_id": rotor, "start_at": iso(w2[0]), "end_at": iso(w2[1])},
    )
    assert r.status_code in (200, 201), show(r)
    assert available(*w2) == {"MIC-01", "SPEC-01", "BAL-01"}
    assert available(day.at(13, 0), day.at(14, 0)) == all_codes

    # available_from/available_to only take effect when both are supplied.
    partial = anon.get("/api/instruments", params={"available_from": iso(w1[0])})
    assert partial.status_code == 200, show(partial)
    assert {i["code"] for i in partial.json()} == all_codes
