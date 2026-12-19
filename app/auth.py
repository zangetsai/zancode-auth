"""Сессии и общие хелперы авторизации."""
import time

from . import db
from .config import settings
from .security import gen_session_token, hash_token, normalize_email


def create_session(user_id: str):
    token = gen_session_token()
    ttl = settings.session_ttl_days * 86400
    expires = db.now() + ttl
    db.execute(
        "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?,?,?,?)",
        (hash_token(token), user_id, db.now(), expires))
    return token, expires


def user_by_token(token: str):
    if not token:
        return None
    row = db.query_one(
        "SELECT s.token_hash, s.expires_at, u.* FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = ?",
        (hash_token(token),))
    if not row:
        return None
    if row["expires_at"] <= db.now():
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (row["token_hash"],))
        return None
    return row


def revoke_session(token: str):
    db.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(token),))


def email_occupied(email: str) -> bool:
    return db.query_one("SELECT id FROM users WHERE email = ?", (normalize_email(email),)) is not None
