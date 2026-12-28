from datetime import datetime, timezone

from fastapi import APIRouter, Query

from ..db import connection
from ..errors import ApiError

router = APIRouter(prefix="/instruments", tags=["instruments"])


def parse_query_dt(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ApiError(422, "invalid_time", "时间格式应为带时区的 ISO 8601") from exc
    if parsed.tzinfo is None:
        raise ApiError(422, "invalid_time", "时间必须带时区（UTC）")
    return parsed.astimezone(timezone.utc)


def instrument_to_dict(row) -> dict:
    return {
        "id": row["id"],
        "code": row["code"],
        "name": row["name"],
        "category": row["category"],
        "location": row["location"],
        "description": row["description"],
        "hourly_price_cents": row["hourly_price_cents"],
    }


def is_available(conn, instrument_id: int, start_at: datetime, end_at: datetime) -> bool:
    busy = conn.execute(
        """SELECT 1 FROM bookings
           WHERE instrument_id = %s AND status = 'active' AND start_at < %s AND end_at > %s
           UNION ALL
           SELECT 1 FROM maintenance_windows
           WHERE instrument_id = %s AND start_at < %s AND end_at > %s
           LIMIT 1""",
        (instrument_id, end_at, start_at, instrument_id, end_at, start_at),
    ).fetchone()
    return busy is None


@router.get("")
def list_instruments(
    category: str | None = None,
    min_price_cents: int | None = None,
    max_price_cents: int | None = None,
    available_from: str | None = None,
    available_to: str | None = None,
):
    start_at = end_at = None
    if available_from is not None and available_to is not None:
        start_at = parse_query_dt(available_from)
        end_at = parse_query_dt(available_to)
        if end_at <= start_at:
            raise ApiError(422, "invalid_interval", "available_to 必须晚于 available_from")
    with connection() as conn:
        sql = "SELECT * FROM instruments WHERE TRUE"
        params: list = []
        if category is not None:
            sql += " AND category = %s"
            params.append(category)
        if min_price_cents is not None:
            sql += " AND hourly_price_cents >= %s"
            params.append(min_price_cents)
        if max_price_cents is not None:
            sql += " AND hourly_price_cents <= %s"
            params.append(max_price_cents)
        sql += " ORDER BY id"
        rows = conn.execute(sql, params).fetchall()
        result = []
        for row in rows:
            item = instrument_to_dict(row)
            if start_at is not None:
                item["available"] = is_available(conn, row["id"], start_at, end_at)
                if not item["available"]:
                    continue
            else:
                item["available"] = None
            result.append(item)
    return result


@router.get("/{instrument_id}")
def get_instrument(instrument_id: int):
    with connection() as conn:
        row = conn.execute("SELECT * FROM instruments WHERE id = %s", (instrument_id,)).fetchone()
    if row is None:
        raise ApiError(404, "instrument_not_found", "仪器不存在")
    item = instrument_to_dict(row)
    item["available"] = None
    return item
