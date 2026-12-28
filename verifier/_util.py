"""Pure helpers for the LabSlot black-box verifier.

This module deliberately has no dependency on the application code under test.
All times are handled in UTC; integer cents are used everywhere.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

UTC = timezone.utc


def parse_dt(value: Any) -> datetime:
    """Parse a server timestamp into an aware UTC datetime."""
    if isinstance(value, datetime):
        dt = value
    else:
        assert isinstance(value, str) and value.strip(), f"not a timestamp: {value!r}"
        text = value.strip()
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        # The contract always uses UTC with an explicit offset. Accept a naive
        # value as UTC; the instant is what matters.
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def show(resp) -> str:
    req = getattr(resp, "request", None)
    where = f"{req.method} {req.url}" if req is not None else "<response>"
    text = getattr(resp, "text", "")
    return f"{where} -> {resp.status_code}: {text[:700]}"


def error_detail(resp) -> dict:
    try:
        body = resp.json()
    except Exception as exc:  # pragma: no cover - diagnostic path
        raise AssertionError(f"error response is not JSON: {show(resp)}") from exc
    detail = body.get("detail") if isinstance(body, dict) else None
    assert isinstance(detail, dict), f"detail must be an object, got: {show(resp)}"
    assert isinstance(detail.get("code"), str) and detail["code"], (
        f"detail.code missing: {show(resp)}"
    )
    assert isinstance(detail.get("message"), str) and detail["message"].strip(), (
        f"detail.message missing: {show(resp)}"
    )
    return detail


def expect_error(resp, status: int, code: str | None = None) -> dict:
    """Assert the unified error shape and (optionally) the exact error code."""
    assert resp.status_code == status, f"expected HTTP {status}, got {show(resp)}"
    detail = error_detail(resp)
    if code is not None:
        assert detail["code"] == code, (
            f"expected code {code!r}, got {detail['code']!r}: {show(resp)}"
        )
    return detail


def expected_bill(start: datetime, end: datetime, half_hour_price_cents: int) -> list[dict]:
    """Independent implementation of TASK C4 segmented half-hour billing.

    The window is split at every UTC midnight; every segment is rounded up to a
    multiple of 1800 seconds independently.
    """
    start = parse_dt(start)
    end = parse_dt(end)
    assert end > start
    assert isinstance(half_hour_price_cents, int) and half_hour_price_cents > 0
    segments: list[dict] = []
    cur = start
    while cur < end:
        next_midnight = datetime(cur.year, cur.month, cur.day, tzinfo=UTC) + timedelta(days=1)
        seg_end = min(end, next_midnight)
        seconds = int((seg_end - cur).total_seconds())
        half_units = (seconds + 1799) // 1800
        segments.append(
            {
                "start_at": cur,
                "end_at": seg_end,
                "seconds": seconds,
                "half_units": half_units,
                "half_hour_price_cents": half_hour_price_cents,
                "amount_cents": half_units * half_hour_price_cents,
            }
        )
        cur = seg_end
    return segments


def assert_segments(segments: Any, start: datetime, end: datetime, half_hour_price_cents: int) -> int:
    """Check every billing segment and return the expected total in cents."""
    assert isinstance(segments, list), f"bill_segments must be a list, got {type(segments)!r}"
    expected = expected_bill(start, end, half_hour_price_cents)
    assert len(segments) == len(expected), (
        f"expected {len(expected)} bill segments, got {len(segments)}: {segments!r}"
    )
    for idx, (got, exp) in enumerate(zip(segments, expected)):
        assert isinstance(got, dict), f"segment {idx} is not an object: {got!r}"
        assert parse_dt(got.get("start_at")) == exp["start_at"], (
            f"segment {idx} start_at mismatch: {got!r} vs {exp['start_at']}"
        )
        assert parse_dt(got.get("end_at")) == exp["end_at"], (
            f"segment {idx} end_at mismatch: {got!r} vs {exp['end_at']}"
        )
        for field in ("seconds", "half_units", "half_hour_price_cents", "amount_cents"):
            assert got.get(field) == exp[field], (
                f"segment {idx} {field} mismatch: got {got.get(field)!r}, expected {exp[field]!r}: {got!r}"
            )
        assert isinstance(got.get("amount_cents"), int) and isinstance(got.get("half_units"), int)
    return sum(seg["amount_cents"] for seg in expected)


def amount_variants(cents: int) -> list[str]:
    """Accepted textual renderings of an integer-cent amount (cents or yuan)."""
    values = {str(cents), f"{cents / 100:.2f}"}
    if cents % 100 == 0:
        values.add(str(cents // 100))
        values.add(f"{cents // 100}.00")
    return sorted(values, key=len, reverse=True)


def text_has_amount(text: str, cents: int) -> bool:
    cleaned = text.replace(",", "").replace("，", "")
    return any(variant in cleaned for variant in amount_variants(cents))


def text_has_units(text: str, units: int) -> bool:
    return re.search(rf"(?<![0-9]){units}(?![0-9])", text.replace(",", "")) is not None


def extract_rotor_ids(obj: Any) -> list[int]:
    """Collect rotor ids from an instrument payload without assuming one field name.

    TASK section 4 requires the instrument detail page to expose the required
    rotors, but it does not pin down the JSON key. Recognise the natural variants
    (required_rotors [{id, code}], rotors, required_rotor_ids, rotor_ids) and any
    dict carrying a ROT-* code plus an id/rotor_id.
    """
    ids: list[int] = []

    def add(value: Any) -> None:
        if isinstance(value, int) and not isinstance(value, bool) and value not in ids:
            ids.append(value)

    def add_items(items: Any) -> None:
        if not isinstance(items, list):
            return
        for item in items:
            if isinstance(item, int) and not isinstance(item, bool):
                add(item)
            elif isinstance(item, dict):
                for key in ("id", "rotor_id"):
                    add(item.get(key))

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key in ("id", "rotor_id"):
                value = node.get(key)
                code = node.get("code")
                if (
                    isinstance(value, int)
                    and not isinstance(value, bool)
                    and isinstance(code, str)
                    and code.upper().startswith("ROT-")
                ):
                    add(value)
            for key, value in node.items():
                lk = str(key).lower()
                if lk in {
                    "rotors",
                    "required_rotors",
                    "required_rotor",
                    "rotor_ids",
                    "required_rotor_ids",
                    "required_rotors_ids",
                }:
                    add_items(value)
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(obj)
    return ids


def contains_code(obj: Any, code: str) -> bool:
    """True if a payload anywhere contains a string equal to code."""
    if isinstance(obj, str):
        return obj == code
    if isinstance(obj, dict):
        return any(contains_code(v, code) for v in obj.values())
    if isinstance(obj, list):
        return any(contains_code(v, code) for v in obj)
    return False


def find_text(value: Any, needle: str) -> bool:
    """Recursive JSON text search (used to assert server error messages are shown)."""
    if isinstance(value, str):
        return needle in value
    if isinstance(value, dict):
        return any(find_text(v, needle) for v in value.values())
    if isinstance(value, list):
        return any(find_text(v, needle) for v in value)
    return False
