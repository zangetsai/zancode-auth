"""SQLite: таблицы + потокобезопасные хелперы."""
import os
import sqlite3
import threading
import time

from .config import settings

_conn = None
# RLock: connect() при первом обращении берёт блокировку изнутри query/execute.
_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  name TEXT NOT NULL DEFAULT '',
  password_hash TEXT,
  provider TEXT NOT NULL DEFAULT 'local',
  google_sub TEXT,
  avatar TEXT,
  email_verified INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_flows (
  id TEXT PRIMARY KEY,
  email TEXT NOT NULL COLLATE NOCASE,
  purpose TEXT NOT NULL,
  name TEXT NOT NULL DEFAULT '',
  password_hash TEXT,
  code_hash TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  expires_at REAL NOT NULL,
  next_resend REAL NOT NULL,
  created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  created_at REAL NOT NULL,
  expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS oauth_txs (
  tx TEXT PRIMARY KEY,
  client TEXT NOT NULL,
  state TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  session_token TEXT,
  error TEXT,
  expires_at REAL NOT NULL,
  created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
"""


def connect() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        with _lock:
            if _conn is None:
                os.makedirs(os.path.dirname(os.path.abspath(settings.database_path)), exist_ok=True)
                _conn = sqlite3.connect(settings.database_path, check_same_thread=False)
                _conn.row_factory = sqlite3.Row
                _conn.execute("PRAGMA journal_mode=WAL")
                _conn.executescript(SCHEMA)
                _conn.commit()
    return _conn


def query(sql, params=()):
    with _lock:
        c = connect()
        cur = c.execute(sql, params)
        rows = cur.fetchall()
        return rows


def query_one(sql, params=()):
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql, params=()):
    with _lock:
        c = connect()
        cur = c.execute(sql, params)
        c.commit()
        return cur.rowcount


def user_row(user) -> dict:
    return {
        "id": user["id"],
        "email": user["email"],
        "name": user["name"],
        "provider": user["provider"],
        "avatar": user["avatar"],
        "emailVerified": bool(user["email_verified"]),
        "createdAt": user["created_at"],
    }


def now():
    return time.time()


def create_user(email: str, name: str, password_hash=None, provider="local",
                google_sub=None, avatar=None, email_verified=True) -> dict:
    uid = "u_" + secrets_hex()
    execute(
        "INSERT INTO users (id, email, name, password_hash, provider, google_sub, avatar, email_verified, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (uid, email, name, password_hash, provider, google_sub, avatar, 1 if email_verified else 0, now()))
    return {"id": uid, "email": email}


def secrets_hex():
    import secrets
    return secrets.token_hex(8)
