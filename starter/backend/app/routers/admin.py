from fastapi import APIRouter, Depends

from ..auth import iso, require_admin
from ..db import connection
from ..errors import ApiError
from ..schemas import MaintenanceCreate

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/maintenance", status_code=201)
def create_maintenance(payload: MaintenanceCreate, admin: dict = Depends(require_admin)):
    with connection() as conn:
        instrument = conn.execute("SELECT id FROM instruments WHERE id = %s", (payload.instrument_id,)).fetchone()
        if instrument is None:
            raise ApiError(404, "instrument_not_found", "仪器不存在")
        conflict = conn.execute(
            """SELECT 1 FROM bookings
               WHERE instrument_id = %s AND status = 'active' AND start_at < %s AND end_at > %s
               UNION ALL
               SELECT 1 FROM maintenance_windows
               WHERE instrument_id = %s AND start_at < %s AND end_at > %s
               LIMIT 1""",
            (payload.instrument_id, payload.end_at, payload.start_at, payload.instrument_id, payload.end_at, payload.start_at),
        ).fetchone()
        if conflict is not None:
            raise ApiError(409, "resource_conflict", "该时段与已有预约或保养冲突")
        row = conn.execute(
            """INSERT INTO maintenance_windows(instrument_id, start_at, end_at, reason, created_by)
               VALUES (%s, %s, %s, %s, %s) RETURNING *""",
            (payload.instrument_id, payload.start_at, payload.end_at, payload.reason, admin["id"]),
        ).fetchone()
    return {
        "id": row["id"],
        "instrument_id": row["instrument_id"],
        "start_at": iso(row["start_at"]),
        "end_at": iso(row["end_at"]),
        "reason": row["reason"],
        "created_at": iso(row["created_at"]),
    }
