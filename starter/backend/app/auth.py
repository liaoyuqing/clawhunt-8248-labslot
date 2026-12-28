import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, Request

from . import config
from .db import connection
from .errors import ApiError

PBKDF2_ITERATIONS = 120_000
SESSION_COOKIE = "labslot_session"


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt, expected = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iterations))
        return hmac.compare_digest(digest.hex(), expected)
    except (ValueError, AttributeError):
        return False


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def public_user(row) -> dict:
    return {
        "id": row["id"],
        "username": row["username"],
        "display_name": row["display_name"],
        "role": row["role"],
        "personal_balance_cents": row["personal_balance_cents"],
        "team_id": row.get("team_id"),
        "team_role": row.get("team_role"),
    }


def create_session(conn, user_id: int) -> tuple[str, datetime]:
    token = secrets.token_urlsafe(32)
    expires_at = utcnow() + timedelta(hours=config.SESSION_TTL_HOURS)
    conn.execute(
        "INSERT INTO sessions(token, user_id, expires_at) VALUES (%s, %s, %s)",
        (token, user_id, expires_at),
    )
    return token, expires_at


def _user_from_token(conn, token: str):
    return conn.execute(
        """SELECT u.id, u.username, u.display_name, u.role, u.personal_balance_cents,
                  tm.team_id, tm.role_in_team AS team_role, s.expires_at
           FROM sessions s JOIN users u ON u.id = s.user_id
           LEFT JOIN team_members tm ON tm.user_id = u.id
           WHERE s.token = %s""",
        (token,),
    ).fetchone()


def require_user(request: Request) -> dict:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise ApiError(401, "unauthenticated", "请先登录")
    with connection() as conn:
        row = _user_from_token(conn, token)
        if row is None or row["expires_at"] <= utcnow():
            raise ApiError(401, "unauthenticated", "登录已失效，请重新登录")
        return public_user(row)


def require_admin(user: dict = Depends(require_user)) -> dict:
    if user["role"] != "admin":
        raise ApiError(403, "admin_required", "需要管理员权限")
    return user
