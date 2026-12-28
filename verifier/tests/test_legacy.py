"""Legacy contract regression tests (TASK section 2).

These assertions describe behaviour that exists in the starter as well as in
the completed system: login/session handling, instrument filtering, personal
same-day bookings with whole-hour windows (where legacy hourly billing and the
new half-hour billing agree), cancellation, and admin maintenance.

Legacy prices used here are the frozen seed prices of instruments that this
verifier never reprices (SPEC-01, MIC-01, CENT-01, CENT-02).  BAL-01 is the
only repriced instrument and is deliberately excluded by the price band used
below (see conftest.SAFE_BAL_HALF_PRICES).
"""
from __future__ import annotations

from datetime import timedelta

from _util import expect_error, iso, parse_dt, show

SEED_CODES = {"MIC-01", "SPEC-01", "CENT-01", "CENT-02", "BAL-01"}


def _codes(resp) -> list[str]:
    assert resp.status_code == 200, show(resp)
    return [item["code"] for item in resp.json()]


def test_health_login_logout_and_me(api_factory):
    anon = api_factory(None)
    resp = anon.get("/api/health")
    assert resp.status_code == 200, show(resp)
    assert resp.json() == {"status": "ok", "database": "ok"}

    # Wrong credentials are rejected and do not create a session.
    bad = anon.post("/api/auth/login", json={"username": "chen.yu", "password": "wrong-password"})
    expect_error(bad, 401)
    expect_error(anon.get("/api/me"), 401)
    missing_user = anon.post("/api/auth/login", json={"username": "no.such.user", "password": "labslot-demo"})
    expect_error(missing_user, 401)

    chen = api_factory("chen.yu")
    set_cookie = chen.login_resp.headers.get("set-cookie", "")
    assert "labslot_session=" in set_cookie, f"login must set labslot_session: {set_cookie!r}"
    assert "httponly" in set_cookie.lower(), f"session cookie must be HttpOnly: {set_cookie!r}"

    me = chen.me()
    assert me.get("username") == "chen.yu"
    assert isinstance(me.get("id"), int)
    assert isinstance(me.get("display_name"), str) and me["display_name"]
    assert isinstance(me.get("role"), str) and me["role"] and me["role"] != "admin"
    assert isinstance(me.get("personal_balance_cents"), int)
    assert "password" not in me and "password_hash" not in me

    # Session cookie alone authenticates /api/me.
    resp = chen.post("/api/auth/logout")
    assert resp.status_code in (200, 204), show(resp)
    expect_error(chen.get("/api/me"), 401)
    expect_error(chen.get("/api/bookings"), 401)


def test_anonymous_cannot_use_booking_or_admin_endpoints(anon):
    expect_error(anon.get("/api/me"), 401)
    expect_error(anon.get("/api/bookings"), 401)
    expect_error(
        anon.post(
            "/api/bookings",
            json={
                "instrument_id": 1,
                "start_at": "2031-01-05T08:00:00Z",
                "end_at": "2031-01-05T09:00:00Z",
            },
        ),
        401,
    )
    expect_error(
        anon.post(
            "/api/admin/maintenance",
            json={
                "instrument_id": 1,
                "start_at": "2031-01-05T08:00:00Z",
                "end_at": "2031-01-05T09:00:00Z",
            },
        ),
        401,
    )


def test_instrument_list_category_price_filters_and_detail(anon, chen, day):
    # Unfiltered list: exactly the five seed instruments, sorted by id ascending.
    resp = anon.get("/api/instruments")
    assert resp.status_code == 200, show(resp)
    items = resp.json()
    assert isinstance(items, list)
    assert {item["code"] for item in items} == SEED_CODES
    ids = [item["id"] for item in items]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)
    for item in items:
        assert isinstance(item["name"], str) and item["name"]
        assert isinstance(item["category"], str) and item["category"]

    # Category filter.
    assert _codes(anon.get("/api/instruments", params={"category": "样品制备"})) == [
        item["code"] for item in sorted(
            (i for i in items if i["code"] in {"CENT-01", "CENT-02"}), key=lambda i: i["id"]
        )
    ]
    assert set(_codes(anon.get("/api/instruments", params={"category": "不存在的类别"}))) == set()

    # Price band [1500, 5000]: seed prices MIC 4000, SPEC 2400, CENT-01 3000,
    # CENT-02 2000; BAL-01 is kept outside this band by the verifier.
    band = anon.get(
        "/api/instruments",
        params={"min_price_cents": 1500, "max_price_cents": 5000},
    )
    assert set(_codes(band)) == {"MIC-01", "SPEC-01", "CENT-01", "CENT-02"}
    band_ids = [i["id"] for i in band.json()]
    assert band_ids == sorted(band_ids)

    # Inclusive lower and upper bounds (2400 and 3000 are seed hourly prices).
    assert set(_codes(anon.get("/api/instruments", params={"min_price_cents": 2400, "max_price_cents": 3000}))) == {
        "SPEC-01",
        "CENT-01",
    }
    assert _codes(
        anon.get(
            "/api/instruments",
            params={"category": "样品制备", "min_price_cents": 2500, "max_price_cents": 3100},
        )
    ) == ["CENT-01"]

    # Detail + 404 for unknown id.
    for item in items:
        detail = anon.get(f"/api/instruments/{item['id']}")
        assert detail.status_code == 200, show(detail)
        assert detail.json()["code"] == item["code"]
    expect_error(anon.get("/api/instruments/987654321"), 404)

    # Availability filter: unique free window -> every seed instrument is free.
    free_start = day.at(20, 0)
    free_end = day.at(21, 0)
    params = {"available_from": iso(free_start), "available_to": iso(free_end)}
    assert set(_codes(anon.get("/api/instruments", params=params))) == SEED_CODES

    # Only one of available_from/available_to is ignored.
    assert set(_codes(anon.get("/api/instruments", params={"available_from": iso(free_start)}))) == SEED_CODES
    assert set(_codes(anon.get("/api/instruments", params={"available_to": iso(free_end)}))) == SEED_CODES

    # An active booking removes just its instrument inside the overlapping window.
    spec_id = chen.instrument_id("SPEC-01")
    assert chen.book(spec_id, day.at(18, 0), day.at(19, 0)).status_code == 201
    occupied = anon.get(
        "/api/instruments",
        params={"available_from": iso(day.at(18, 30)), "available_to": iso(day.at(19, 30))},
    )
    assert set(_codes(occupied)) == SEED_CODES - {"SPEC-01"}
    # Half-open adjacency: [19:00, 20:00) does not conflict with [18:00, 19:00).
    adjacent = anon.get(
        "/api/instruments",
        params={"available_from": iso(day.at(19, 0)), "available_to": iso(day.at(20, 0))},
    )
    assert set(_codes(adjacent)) == SEED_CODES


def test_personal_booking_price_deduction_visibility_and_cancel(admin, chen, wang, day):
    spec_id = chen.instrument_id("SPEC-01")
    start, end = day.at(10, 0), day.at(12, 0)  # 2 whole hours: 4800 old and new
    before = chen.personal_balance()

    resp = chen.book(spec_id, start, end)
    assert resp.status_code == 201, show(resp)
    booking = resp.json()
    booking_id = booking["id"]
    assert isinstance(booking_id, int)
    assert booking["status"] == "active"
    assert booking["instrument_id"] == spec_id
    assert booking["price_cents"] == 4800
    assert parse_dt(booking["start_at"]) == start
    assert parse_dt(booking["end_at"]) == end
    assert chen.personal_balance() == before - 4800

    # Owner and admin can read; another user gets 404.
    assert chen.booking(booking_id)["status"] == "active"
    assert admin.booking(booking_id)["id"] == booking_id
    expect_error(wang.get(f"/api/bookings/{booking_id}"), 404)

    # Another user cannot cancel; the booking is untouched.
    expect_error(wang.cancel_booking(booking_id), 404)
    assert chen.booking(booking_id)["status"] == "active"
    assert chen.personal_balance() == before - 4800

    # Admin may cancel on behalf of the owner; refund goes to the original payer.
    cancel = admin.cancel_booking(booking_id)
    assert cancel.status_code in (200, 201), show(cancel)
    cancelled = cancel.json()
    assert cancelled["status"] == "cancelled"
    assert cancelled["refunded_cents"] == 4800
    assert chen.personal_balance() == before
    assert chen.booking(booking_id)["status"] == "cancelled"

    # Repeated cancel is rejected and never refunds twice.
    expect_error(chen.cancel_booking(booking_id), 409, "not_active")
    assert chen.personal_balance() == before


def test_booking_list_order_and_isolation(chen, wang, day):
    spec_id = chen.instrument_id("SPEC-01")
    r1 = chen.book(spec_id, day.at(13, 0), day.at(14, 0))
    r2 = chen.book(spec_id, day.at(15, 0), day.at(16, 0))
    r3 = wang.book(spec_id, day.at(17, 0), day.at(18, 0))
    assert r1.status_code == r2.status_code == r3.status_code == 201
    b1, b2, b3 = r1.json()["id"], r2.json()["id"], r3.json()["id"]

    mine = chen.bookings()
    ids = [b["id"] for b in mine]
    assert b1 in ids and b2 in ids and b3 not in ids
    # created_at descending, ties broken by id descending.
    for newer, older in zip(mine, mine[1:]):
        t_new, t_old = parse_dt(newer["created_at"]), parse_dt(older["created_at"])
        assert t_new > t_old or (t_new == t_old and newer["id"] > older["id"]), (
            f"bookings not ordered by (created_at, id) desc: {newer['id']} before {older['id']}"
        )
    wang_ids = [b["id"] for b in wang.bookings()]
    assert b3 in wang_ids and b1 not in wang_ids and b2 not in wang_ids
    assert not (set(ids) & set(wang_ids))


def test_personal_booking_validation_conflict_and_half_open_boundaries(chen, wang, day):
    spec_id = chen.instrument_id("SPEC-01")
    # Invalid intervals.
    for start, end in [
        (day.at(8, 0), day.at(8, 0)),
        (day.at(9, 0), day.at(8, 0)),
        (day.at(8, 0, day_offset=1), day.at(8, 0)),
    ]:
        resp = chen.book(spec_id, start, end)
        assert resp.status_code == 422, show(resp)
    # Unknown/missing instrument and malformed time.
    expect_error(chen.book(987654321, day.at(8, 0), day.at(9, 0)), 404)
    missing = chen.post(
        "/api/bookings",
        json={"instrument_id": spec_id, "start_at": iso(day.at(8, 0))},
    )
    assert missing.status_code == 422, show(missing)
    malformed = chen.post(
        "/api/bookings",
        json={"instrument_id": spec_id, "start_at": "not-a-time", "end_at": iso(day.at(9, 0))},
    )
    assert malformed.status_code == 422, show(malformed)

    # Valid booking + overlapping attempt by another user.
    assert chen.book(spec_id, day.at(9, 0), day.at(10, 0)).status_code == 201
    wang_before = wang.personal_balance()
    wang_ids_before = {b["id"] for b in wang.bookings()}
    expect_error(wang.book(spec_id, day.at(9, 30), day.at(10, 30)), 409, "resource_conflict")
    assert wang.personal_balance() == wang_before
    assert {b["id"] for b in wang.bookings()} == wang_ids_before

    # Half-open adjacency on both sides is allowed.
    assert wang.book(spec_id, day.at(10, 0), day.at(11, 0)).status_code == 201
    assert wang.book(spec_id, day.at(8, 0), day.at(9, 0)).status_code == 201

    # A user cannot overlap their own active booking either.
    before = wang.personal_balance()
    expect_error(wang.book(spec_id, day.at(8, 30), day.at(9, 30)), 409, "resource_conflict")
    assert wang.personal_balance() == before


def test_admin_maintenance_legacy_flow(admin, chen, prof_lin, anon, day):
    mic_id = admin.instrument_id("MIC-01")

    def maintenance(actor, instrument_id, start, end, reason="保养"):
        return actor.post(
            "/api/admin/maintenance",
            json={
                "instrument_id": instrument_id,
                "start_at": iso(start),
                "end_at": iso(end),
                "reason": reason,
            },
        )

    first = maintenance(admin, mic_id, day.at(10, 0), day.at(12, 0), "年度校准")
    assert first.status_code in (200, 201), show(first)

    # Maintenance blocks bookings and itself.
    expect_error(chen.book(mic_id, day.at(10, 30), day.at(11, 0)), 409, "resource_conflict")
    expect_error(chen.book(mic_id, day.at(11, 0), day.at(12, 0)), 409, "resource_conflict")
    expect_error(maintenance(admin, mic_id, day.at(11, 0), day.at(11, 30)), 409, "resource_conflict")

    # Adjacent windows are not conflicts.
    booked = chen.book(mic_id, day.at(12, 0), day.at(13, 0))
    assert booked.status_code == 201, show(booked)
    assert maintenance(admin, mic_id, day.at(13, 0), day.at(14, 0)).status_code in (200, 201)
    # Maintenance cannot overlap an active booking created first.
    expect_error(maintenance(admin, mic_id, day.at(12, 30), day.at(13, 0)), 409, "resource_conflict")

    # Authorisation and validation for maintenance.
    expect_error(maintenance(prof_lin, mic_id, day.at(16, 0), day.at(17, 0)), 403)
    expect_error(maintenance(anon, mic_id, day.at(16, 0), day.at(17, 0)), 401)
    expect_error(maintenance(admin, 987654321, day.at(16, 0), day.at(17, 0)), 404)
    bad = maintenance(admin, mic_id, day.at(16, 0), day.at(16, 0))
    assert bad.status_code == 422, show(bad)
