"""Concurrency: 32 simultaneous writers against one resource or one offer."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest

from _util import parse_dt


def _parallel(clones, fn) -> list:
    barrier = threading.Barrier(len(clones))

    def run(index: int):
        barrier.wait(timeout=30)
        return fn(index)

    with ThreadPoolExecutor(max_workers=len(clones)) as executor:
        return list(executor.map(run, range(len(clones))))


def _same_window(actor, instrument_id: int, start, end) -> list[dict]:
    return [
        b
        for b in actor.bookings()
        if b.get("instrument_id") == instrument_id
        and parse_dt(b["start_at"]) == parse_dt(start)
        and parse_dt(b["end_at"]) == parse_dt(end)
    ]


def test_concurrency_32_same_instrument_one_winner(admin, chen, wang, day):
    spec = admin.instrument_id("SPEC-01")
    half, _ = chen.current_price(spec)
    start, end = day.at(14, 0), day.at(14, 30)
    # Two different payers (chen.yu and wang.fang) are used deliberately: a
    # single payer row lock would serialise all writes and mask an app-layer
    # check-then-insert race. With distinct payers the 32 attempts only meet
    # on the shared instrument, which is exactly what the database must guard.
    before = chen.personal_balance() + wang.personal_balance()
    actors = [chen if index % 2 == 0 else wang for index in range(32)]
    clones = [actor.clone() for actor in actors]
    # Warm the server connection pool before the burst so all requests are
    # truly in flight together; otherwise pool growth alone can hide a race.
    warm = _parallel(clones, lambda index: clones[index].get("/api/me").status_code)
    assert warm == [200] * 32

    def attempt(index: int):
        resp = clones[index].book(spec, start, end)
        try:
            body = resp.json()
        except Exception:
            body = None
        return resp.status_code, body

    results = _parallel(clones, attempt)
    codes = [status for status, _ in results]
    assert not [c for c in codes if c >= 500], f"5xx under concurrency: {codes}"
    winners = [(index, body) for index, (status, body) in enumerate(results) if status == 201]
    conflicts = [(status, body) for status, body in results if status == 409]
    assert len(winners) == 1, f"exactly one booking must win, got statuses {codes}"
    assert len(conflicts) == 31, f"all other attempts must be 409, got statuses {codes}"
    for status, body in conflicts:
        assert isinstance(body, dict) and isinstance(body.get("detail"), dict), body
        assert body["detail"]["code"] == "resource_conflict", body

    _, winner = winners[0]
    assert winner["price_cents"] == half and winner["charged_cents"] == half
    assert chen.personal_balance() + wang.personal_balance() == before - half, (
        "exactly one of the two payers must be charged once"
    )
    matches = _same_window(chen, spec, start, end) + _same_window(wang, spec, start, end)
    assert len(matches) == 1 and matches[0]["id"] == winner["id"]


def test_concurrency_32_shared_rotor_one_winner(admin, chen, day):
    cent1 = admin.instrument_id("CENT-01")
    cent2 = admin.instrument_id("CENT-02")
    rotor = chen.rotor_ids(cent1)[0]
    assert rotor in chen.rotor_ids(cent2)
    start, end = day.at(16, 0), day.at(16, 30)
    before = chen.personal_balance()
    clones = [chen.clone() for _ in range(32)]
    # Warm the server connection pool before the burst so all requests are
    # truly in flight together; otherwise pool growth alone can hide a race.
    warm = _parallel(clones, lambda index: clones[index].get("/api/me").status_code)
    assert warm == [200] * 32

    def attempt(index: int):
        instrument = cent1 if index % 2 == 0 else cent2
        resp = clones[index].book(instrument, start, end, rotor_ids=[rotor])
        try:
            body = resp.json()
        except Exception:
            body = None
        return resp.status_code, body, instrument

    results = _parallel(clones, attempt)
    codes = [status for status, _, _ in results]
    assert not [c for c in codes if c >= 500], f"5xx under concurrency: {codes}"
    winners = [(body, instrument) for status, body, instrument in results if status == 201]
    conflicts = [body for status, body, _ in results if status == 409]
    assert len(winners) == 1, f"exactly one shared-rotor booking must win, got {codes}"
    assert len(conflicts) == 31, f"all other attempts must be 409, got {codes}"
    for body in conflicts:
        assert isinstance(body, dict) and body["detail"]["code"] == "resource_conflict", body

    winner, instrument = winners[0]
    assert chen.personal_balance() == before - winner["charged_cents"], (
        "only the winning booking may be charged"
    )
    assert len(_same_window(chen, instrument, start, end)) == 1
    # No booking on the other instrument may exist for the same window either.
    other = cent2 if instrument == cent1 else cent1
    assert _same_window(chen, other, start, end) == []


def test_concurrency_32_waitlist_accept_one_winner(admin, chen, lin_xue, day):
    spec = admin.instrument_id("SPEC-01")
    start, end = day.at(10, 0), day.at(11, 0)
    booking = chen.book(spec, start, end)
    assert booking.status_code == 201
    entry_resp = lin_xue.add_waitlist(spec, start, end)
    assert entry_resp.status_code == 201
    entry_id = entry_resp.json()["id"]
    assert chen.cancel_booking(booking.json()["id"]).status_code in (200, 201)
    entry = lin_xue.waitlist_entry(entry_id)
    assert entry is not None and entry["status"] == "offered"
    remaining = (parse_dt(entry["offer_expires_at"]) - datetime.now(timezone.utc)).total_seconds()
    if remaining < 3:
        pytest.skip(
            "offer TTL leaves less than 3s; use LABSLOT_OFFER_TTL_SECONDS>=10 for concurrency checks"
        )

    before = lin_xue.personal_balance()
    clones = [lin_xue.clone() for _ in range(32)]

    def attempt(index: int):
        resp = clones[index].accept_waitlist(entry_id)
        try:
            body = resp.json()
        except Exception:
            body = None
        return resp.status_code, body

    results = _parallel(clones, attempt)
    codes = [status for status, _ in results]
    assert not [c for c in codes if c >= 500], f"5xx under concurrency: {codes}"
    winners = [body for status, body in results if status == 201]
    conflicts = [body for status, body in results if status == 409]
    assert len(winners) == 1, f"exactly one accept must win, got {codes}"
    assert len(conflicts) == 31, f"all other accepts must be 409, got {codes}"
    for body in conflicts:
        assert isinstance(body, dict) and body["detail"]["code"] in {"not_offered", "offer_expired"}, body

    winner = winners[0]
    assert lin_xue.personal_balance() == before - winner["charged_cents"], (
        "the accepted booking must be charged exactly once"
    )
    matches = _same_window(lin_xue, spec, start, end)
    assert len(matches) == 1 and matches[0]["id"] == winner["id"]
    final_entry = lin_xue.waitlist_entry(entry_id)
    assert final_entry["status"] == "accepted"
    assert final_entry["accepted_booking_id"] == winner["id"]
