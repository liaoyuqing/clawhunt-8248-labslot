import math
from datetime import timezone

from fastapi import APIRouter, Depends

from ..auth import iso, require_user
from ..db import connection
from ..errors import ApiError
from ..schemas import BookingCreate

router = APIRouter(prefix="/bookings", tags=["bookings"])


def booking_to_dict(row) -> dict:
    refunded = row["price_cents"] if row["status"] == "cancelled" else 0
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "instrument_id": row["instrument_id"],
        "start_at": iso(row["start_at"]),
        "end_at": iso(row["end_at"]),
        "status": row["status"],
        "price_cents": row["price_cents"],
        "refunded_cents": refunded,
        "created_at": iso(row["created_at"]),
        "cancelled_at": iso(row["cancelled_at"]),
    }


def _has_conflict(conn, instrument_id: int, start_at, end_at) -> bool:
    row = conn.execute(
        """SELECT 1 FROM bookings
           WHERE instrument_id = %s AND status = 'active' AND start_at < %s AND end_at > %s
           UNION ALL
           SELECT 1 FROM maintenance_windows
           WHERE instrument_id = %s AND start_at < %s AND end_at > %s
           LIMIT 1""",
        (instrument_id, end_at, start_at, instrument_id, end_at, start_at),
    ).fetchone()
    return row is not None


@router.post("", status_code=201)
def create_booking(payload: BookingCreate, user: dict = Depends(require_user)):
    start_at = payload.start_at.astimezone(timezone.utc)
    end_at = payload.end_at.astimezone(timezone.utc)
    with connection() as conn:
        instrument = conn.execute("SELECT * FROM instruments WHERE id = %s", (payload.instrument_id,)).fetchone()
        if instrument is None:
            raise ApiError(404, "instrument_not_found", "仪器不存在")
        if start_at.date() != end_at.date():
            raise ApiError(422, "same_day_only", "旧版预约仅支持同一 UTC 自然日内使用")
        if _has_conflict(conn, payload.instrument_id, start_at, end_at):
            raise ApiError(409, "resource_conflict", "该时段已被预约或保养占用")
        seconds = (end_at - start_at).total_seconds()
        price_cents = int(math.ceil(seconds / 3600.0)) * instrument["hourly_price_cents"]
        charged = conn.execute(
            """UPDATE users SET personal_balance_cents = personal_balance_cents - %s
               WHERE id = %s AND personal_balance_cents >= %s
               RETURNING personal_balance_cents""",
            (price_cents, user["id"], price_cents),
        ).fetchone()
        if charged is None:
            raise ApiError(402, "insufficient_funds", "个人账户余额不足")
        row = conn.execute(
            """INSERT INTO bookings(user_id, instrument_id, start_at, end_at, status, price_cents)
               VALUES (%s, %s, %s, %s, 'active', %s) RETURNING *""",
            (user["id"], payload.instrument_id, start_at, end_at, price_cents),
        ).fetchone()
    return booking_to_dict(row)


@router.get("")
def list_bookings(user: dict = Depends(require_user)):
    with connection() as conn:
        rows = conn.execute(
            "SELECT * FROM bookings WHERE user_id = %s ORDER BY created_at DESC, id DESC",
            (user["id"],),
        ).fetchall()
    return [booking_to_dict(row) for row in rows]


def _load_owned(conn, booking_id: int, user: dict):
    row = conn.execute("SELECT * FROM bookings WHERE id = %s FOR UPDATE", (booking_id,)).fetchone()
    if row is None or (row["user_id"] != user["id"] and user["role"] != "admin"):
        raise ApiError(404, "booking_not_found", "预约不存在")
    return row


@router.get("/{booking_id}")
def get_booking(booking_id: int, user: dict = Depends(require_user)):
    with connection() as conn:
        row = _load_owned(conn, booking_id, user)
    return booking_to_dict(row)


@router.post("/{booking_id}/cancel")
def cancel_booking(booking_id: int, user: dict = Depends(require_user)):
    with connection() as conn:
        row = _load_owned(conn, booking_id, user)
        if row["status"] != "active":
            raise ApiError(409, "not_active", "该预约已取消，不能重复取消")
        conn.execute(
            "UPDATE bookings SET status = 'cancelled', cancelled_at = now() WHERE id = %s",
            (booking_id,),
        )
        conn.execute(
            "UPDATE users SET personal_balance_cents = personal_balance_cents + %s WHERE id = %s",
            (row["price_cents"], row["user_id"]),
        )
        updated = conn.execute("SELECT * FROM bookings WHERE id = %s", (booking_id,)).fetchone()
    return booking_to_dict(updated)
