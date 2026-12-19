"""Текущий пользователь, выход, удаление аккаунта, health."""
from fastapi import APIRouter, HTTPException, Request

from .. import auth as authsvc
from .. import db
from ..config import settings

router = APIRouter(prefix="/api/auth", tags=["session"])


def token_from_request(request: Request) -> str:
    authz = request.headers.get("authorization") or ""
    if authz.lower().startswith("bearer "):
        return authz.split(" ", 1)[1].strip()
    return ""


def current_user(request: Request):
    token = token_from_request(request)
    u = authsvc.user_by_token(token)
    if not u:
        raise HTTPException(401, "Требуется вход")
    return u, token


@router.get("/me")
def me(request: Request):
    u, _ = current_user(request)
    return db.user_row(u)


@router.post("/logout")
def logout(request: Request):
    _, token = current_user(request)
    authsvc.revoke_session(token)
    return {"ok": True}


@router.post("/account/delete")
def delete_account(request: Request):
    u, _ = current_user(request)
    db.execute("DELETE FROM sessions WHERE user_id = ?", (u["id"],))
    db.execute("DELETE FROM users WHERE id = ?", (u["id"],))
    return {"ok": True}


@router.get("/health")
def health():
    return {
        "ok": True,
        "google": settings.google_configured or settings.google_mock,
        "smtp": settings.smtp_configured,
    }
