"""Вход/регистрация по email + одноразовый код (письмо через SMTP).

Код генерируется один раз, письмо отправляется ОТКРЫТЫМ кодом, а в БД
сохраняется только SHA-256-хеш кода. Сверка при verify — по хешу (timing-safe).
"""
from fastapi import APIRouter, HTTPException

from .. import auth as authsvc
from .. import db
from ..config import settings
from ..mail import send_mail
from ..schemas import EmailStartRequest, EmailVerifyRequest, ResendRequest
from ..security import (gen_code, gen_flow_id, hash_token,
                        make_password_hash, normalize_email, verify_password)

router = APIRouter(prefix="/api/auth/email", tags=["email"])


def _flow_resp(flow) -> dict:
    return {
        "flowId": flow["id"],
        "resendIn": max(0, int(flow["next_resend"] - db.now())),
        "expiresIn": max(0, int(flow["expires_at"] - db.now())),
    }


def _session_resp(user_id: str) -> dict:
    token, expires_at = authsvc.create_session(user_id)
    u = db.query_one("SELECT * FROM users WHERE id = ?", (user_id,))
    return {"token": token, "expiresAt": expires_at, "user": db.user_row(u)}


def _mail_body(purpose: str, code: str) -> str:
    what = "регистрации" if purpose == "register" else "входа"
    ttl_min = settings.code_ttl_min
    return (
        "Здравствуйте!\n\n"
        f"Ваш код для {what} в ZanCode: {code}\n\n"
        f"Код действует {ttl_min} минут. Никому не сообщайте его.\n"
        "Если вы не запрашивали код, просто проигнорируйте это письмо.\n\n"
        "— " + settings.smtp_from_name
    )


def _create_flow(email: str, purpose: str, name: str, password_hash: str | None) -> str:
    code = gen_code()
    flow_id = gen_flow_id()
    ttl = settings.code_ttl_min * 60
    db.execute(
        "INSERT INTO auth_flows (id, email, purpose, name, password_hash, code_hash, attempts,"
        " expires_at, next_resend, created_at) VALUES (?,?,?,?,?,?,0,?,?,?)",
        (flow_id, email, purpose, name, password_hash, hash_token(code),
         db.now() + ttl, db.now() + settings.resend_cooldown_s, db.now()))
    send_mail(email, settings.mail_topic, _mail_body(purpose, code))
    return flow_id


@router.post("/start")
def start(req: EmailStartRequest):
    email = normalize_email(req.email)
    purpose = req.purpose

    if purpose == "register":
        if len(req.password) < 6:
            raise HTTPException(400, "Пароль должен быть не короче 6 символов")
        if not req.name:
            raise HTTPException(400, "Укажите имя")
        if authsvc.email_occupied(email):
            raise HTTPException(409, "Аккаунт с таким email уже существует. Войдите с паролем.")
        try:
            flow_id = _create_flow(email, purpose, req.name, make_password_hash(req.password))
        except Exception as e:
            raise HTTPException(502, "Не удалось отправить письмо с кодом. Проверьте настройки SMTP на сервере.") from e
    else:
        u = db.query_one("SELECT * FROM users WHERE email = ?", (email,))
        if not u:
            raise HTTPException(400, "Неверный email или пароль")
        if u["provider"] == "google":
            raise HTTPException(400, "Аккаунт привязан к Google. Войдите через Google.")
        if not verify_password(req.password, u["password_hash"] or ""):
            raise HTTPException(400, "Неверный email или пароль")
        try:
            flow_id = _create_flow(email, purpose, u["name"] or "", None)
        except Exception as e:
            raise HTTPException(502, "Не удалось отправить письмо с кодом. Проверьте настройки SMTP на сервере.") from e

    flow = db.query_one("SELECT * FROM auth_flows WHERE id = ?", (flow_id,))
    return _flow_resp(flow)


@router.post("/verify")
def verify(req: EmailVerifyRequest):
    now = db.now()
    flow = db.query_one("SELECT * FROM auth_flows WHERE id = ?", (req.flowId,))
    if not flow:
        raise HTTPException(400, "Код не найден. Запросите новый.")
    if flow["expires_at"] <= now:
        db.execute("DELETE FROM auth_flows WHERE id = ?", (flow["id"],))
        raise HTTPException(400, "Код истёк. Запросите новый код.")
    if flow["attempts"] >= settings.code_attempts:
        db.execute("DELETE FROM auth_flows WHERE id = ?", (flow["id"],))
        raise HTTPException(400, "Слишком много неверных попыток. Запросите новый код.")

    if hash_token(req.code) != flow["code_hash"]:
        db.execute("UPDATE auth_flows SET attempts = attempts + 1 WHERE id = ?", (flow["id"],))
        left = settings.code_attempts - (flow["attempts"] + 1)
        raise HTTPException(400, f"Неверный код. Осталось попыток: {max(0, left)}")

    email = flow["email"]
    if flow["purpose"] == "register":
        if authsvc.email_occupied(email):
            db.execute("DELETE FROM auth_flows WHERE id = ?", (flow["id"],))
            raise HTTPException(409, "Аккаунт с таким email уже существует.")
        db.create_user(email=email, name=flow["name"] or "",
                       password_hash=flow["password_hash"], provider="local", email_verified=True)
        user_id = db.query_one("SELECT id FROM users WHERE email = ?", (email,))["id"]
    else:
        u = db.query_one("SELECT * FROM users WHERE email = ?", (email,))
        if not u:
            db.execute("DELETE FROM auth_flows WHERE id = ?", (flow["id"],))
            raise HTTPException(400, "Аккаунт не найден.")
        user_id = u["id"]

    db.execute("DELETE FROM auth_flows WHERE id = ?", (flow["id"],))
    # Обёртка "session" — как в google_auth.tx и как ожидает веб-клиент/тест.
    return {"session": _session_resp(user_id)}


@router.post("/resend")
def resend(req: ResendRequest):
    now = db.now()
    flow = db.query_one("SELECT * FROM auth_flows WHERE id = ?", (req.flowId,))
    if not flow:
        raise HTTPException(400, "Код не найден. Запросите новый.")
    wait = flow["next_resend"] - now
    if wait > 0:
        raise HTTPException(429, f"Код можно отправлять не чаще раза в {settings.resend_cooldown_s} с (осталось {int(wait)} с).")
    code = gen_code()
    db.execute("UPDATE auth_flows SET code_hash = ?, next_resend = ?, attempts = 0 WHERE id = ?",
               (hash_token(code), now + settings.resend_cooldown_s, flow["id"]))
    try:
        send_mail(flow["email"], settings.mail_topic, _mail_body(flow["purpose"], code))
    except Exception as e:
        raise HTTPException(502, "Не удалось отправить письмо. Проверьте настройки SMTP.") from e
    return _flow_resp(db.query_one("SELECT * FROM auth_flows WHERE id = ?", (flow["id"],)))
