"""Криптографические утилиты: пароли, коды, токены, timing-safe сравнение."""
import base64
import hashlib
import hmac
import secrets
import string


def _pbkdf2(password: str, salt: bytes, iterations: int = 150_000) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)


def make_password_hash(password: str) -> str:
    """Возвращает 'salt_b64:hash_b64'."""
    salt = secrets.token_bytes(16)
    dk = _pbkdf2(password, salt)
    return base64.urlsafe_b64encode(salt).decode() + ":" + base64.urlsafe_b64encode(dk).decode()


def verify_password(password: str, stored: str) -> bool:
    if not stored:
        return False
    try:
        salt_b64, hash_b64 = stored.split(":", 1)
        salt = base64.urlsafe_b64decode(salt_b64.encode())
        dk = _pbkdf2(password, salt)
        expect = base64.urlsafe_b64encode(dk).decode()
        return hmac.compare_digest(expect, hash_b64)
    except Exception:
        return False


def gen_code(n: int = 6) -> str:
    return "".join(secrets.choice(string.digits) for _ in range(n))


def gen_flow_id() -> str:
    return secrets.token_urlsafe(16)


def gen_session_token() -> str:
    return secrets.token_urlsafe(32)


def gen_tx() -> str:
    return secrets.token_urlsafe(16)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def codes_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(str(a or ""), str(b or ""))


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()
