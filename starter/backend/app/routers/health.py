from fastapi import APIRouter

from ..db import connection

router = APIRouter()


@router.get("/health")
def health():
    with connection() as conn:
        conn.execute("SELECT 1").fetchone()
    return {"status": "ok", "database": "ok"}
