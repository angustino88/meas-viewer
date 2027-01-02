from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, Db
from app.core.config import get_settings
from app.domain.models import User
from app.services import auth, roles

router = APIRouter(prefix="/auth", tags=["login"])


class LoginRequest(BaseModel):
    id_token: str = Field(max_length=16_384)
    nonce_secret: str = Field(min_length=43, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


def _user(user: User) -> dict:
    return {
        "id": user.id,
        "name": user.display_name,
        "username": user.username,
        "role": roles.role_of(user),
        "features": sorted(roles.features_of(user)),
        "signals": roles.signals_of(user),
        "team": user.in_team and {"id": user.in_team.team_id, "name": user.in_team.team.name},
    }


@router.get("/config")
def config() -> dict:
    """What the start page needs, also to start a login. None of this is secret."""
    s = get_settings()
    return {
        "authority": f"{s.aad_authority}/{s.aad_tenant_id}",
        "client_id": s.aad_client_id,
        "authors": s.authors,
    }


@router.get("/me")
def me(user: CurrentUser) -> dict:
    return {"user": _user(user)}


@router.post("/login")
def login(body: LoginRequest, response: Response, s: Db) -> dict:
    settings = get_settings()
    try:
        user, token = auth.login(s, body.id_token, body.nonce_secret)
    except auth.LoginRefused as exc:
        raise HTTPException(401, str(exc)) from exc
    except auth.LoginUnavailable as exc:
        raise HTTPException(503, "The server cannot reach Microsoft to check the login.") from exc
    response.set_cookie(
        auth.COOKIE,
        token,
        max_age=settings.session_hours * 3600,
        path="/api",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="strict",
    )
    return {"user": _user(user)}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, s: Db) -> None:
    auth.logout(s, request.cookies.get(auth.COOKIE))
    response.delete_cookie(auth.COOKIE, path="/api")
