from fastapi import APIRouter, Depends, Request, Response

from .. import config
from ..auth import (SESSION_COOKIE, create_session, public_user, require_user,
                    utcnow, verify_password)
from ..db import connection
from ..errors import ApiError
from ..schemas import LoginRequest

router = APIRouter(tags=["auth"])


@router.post("/auth/login")
def login(payload: LoginRequest, response: Response):
    with connection() as conn:
        row = conn.execute(
            """SELECT u.*, tm.team_id, tm.role_in_team AS team_role
               FROM users u LEFT JOIN team_members tm ON tm.user_id = u.id
               WHERE u.username = %s""",
            (payload.username,),
        ).fetchone()
        if row is None or not verify_password(payload.password, row["password_hash"]):
            raise ApiError(401, "invalid_credentials", "用户名或密码错误")
        token, _ = create_session(conn, row["id"])
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        samesite="lax",
        max_age=config.SESSION_TTL_HOURS * 3600,
        path="/",
    )
    return {"user": public_user(row)}


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with connection() as conn:
            conn.execute("DELETE FROM sessions WHERE token = %s", (token,))
    response.delete_cookie(SESSION_COOKIE, path="/")
    return Response(status_code=204)


@router.get("/me")
def me(user: dict = Depends(require_user)):
    return public_user(user)
