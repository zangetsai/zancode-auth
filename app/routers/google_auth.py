"""Google OAuth2 + сессии.

Транзакция (tx):
  desktop/web клиент создаёт tx -> открывается браузер на /oauth/google/start?tx=
  -> Google (или mock) -> callback -> создаётся сессия -> tx.status=done
  -> клиент забирает токен один раз через /api/auth/google/tx.
"""
import html as html_mod

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import auth as authsvc
from .. import db
from ..config import settings
from ..oauth import authorize_url, exchange_code, support_mock, userinfo
from ..schemas import GoogleStartRequest, SessionTokenRequest
from ..security import gen_tx, hash_token, normalize_email

router = APIRouter(prefix="/api/auth/google", tags=["google"])
browser = APIRouter(tags=["google-browser"])

TX_TTL = 5 * 60  # 5 минут на завершение


def _create_tx(client: str, now=None) -> dict:
    now = now or db.now()
    tx = gen_tx()
    db.execute(
        "INSERT INTO oauth_txs (tx, client, state, status, expires_at, created_at) VALUES (?,?,?,?,?,?)",
        (tx, client, tx, "pending", now + TX_TTL, now))
    return db.query_one("SELECT * FROM oauth_txs WHERE tx = ?", (tx,))


def _page(title: str, body_html: str) -> HTMLResponse:
    return HTMLResponse(
        "<!doctype html><html lang='ru'><head><meta charset='utf-8'>"
        f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html_mod.escape(title)}</title>"
        "<style>body{font-family:system-ui,Segoe UI,Arial;background:#08120f;color:#e8f4ef;"
        "display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0}"
        ".card{background:#0d1c17;border:1px solid #1d3a30;border-radius:14px;padding:28px 32px;"
        "max-width:400px;width:100%;box-shadow:0 8px 30px #0008}h1{font-size:20px;margin:0 0 12px}"
        "input,button{width:100%;box-sizing:border-box;padding:11px 12px;border-radius:10px;"
        "border:1px solid #24503f;background:#0b1712;color:#e8f4ef;font-size:15px;margin:6px 0}"
        "button{background:#1f8a63;border:none;cursor:pointer;font-weight:600}"
        ".muted{color:#7f9c90;font-size:13px;margin-top:10px}</style></head><body>"
        f"<div class='card'>{body_html}</div></body></html>")


MOCK_FORM = """
<h1>Google (тест)</h1>
<p class="muted">Тестовый режим без реального Google: укажите любую почту, она будет считаться подтверждённой.</p>
<form method="get" action="/oauth/google/mock">
  <input type="hidden" name="tx" value="{tx}">
  <input type="text" name="email" placeholder="you@example.com" autocomplete="off">
  <input type="password" name="password" placeholder="пароль (не проверяется)">
  <button type="submit">Войти как Google-пользователь</button>
</form>
"""


def _finalize(tx_row, info: dict):
    """Создаёт/находит пользователя по данным Google и фиксирует сессию в tx."""
    email = normalize_email(info.get("email", ""))
    sub = str(info.get("sub", ""))
    name = (info.get("name") or info.get("given_name") or email.split("@")[0]).strip()
    if not email:
        db.execute("UPDATE oauth_txs SET status='failed', error=? WHERE tx=?", ("Google не вернул email.", tx_row["tx"]))
        return
    if not info.get("email_verified", False):
        db.execute("UPDATE oauth_txs SET status='failed', error=? WHERE tx=?",
                   ("Google не подтвердил эту почту.", tx_row["tx"]))
        return

    existing = db.query_one("SELECT * FROM users WHERE google_sub = ?", (sub,))
    if not existing:
        existing = db.query_one("SELECT * FROM users WHERE email = ?", (email,))
        if existing and existing["provider"] == "google" and existing["google_sub"] and existing["google_sub"] != sub:
            # Тот же email, но другой google-аккаунт
            db.execute("UPDATE oauth_txs SET status='failed', error=? WHERE tx=?",
                       ("Этот email уже привязан к другому Google-аккаунту.", tx_row["tx"]))
            return

    if existing:
        updates = []
        params = []
        if not existing["google_sub"]:
            updates.append("google_sub = ?")
            params.append(sub)
        if existing["provider"] == "local" and not existing["google_sub"]:
            updates.append("provider = 'google'")
        if not existing["email_verified"]:
            updates.append("email_verified = 1")
        if existing["name"] != name and existing["name"]:
            name = existing["name"]
        if updates:
            db.execute(f"UPDATE users SET {', '.join(updates)} WHERE id = ?", (*params, existing["id"]))
        user_id = existing["id"]
    else:
        user_id = db.create_user(email=email, name=name, provider="google",
                                 google_sub=sub, email_verified=True,
                                 avatar=info.get("picture") or "")["id"]

    token, expires_at = authsvc.create_session(user_id)
    db.execute("UPDATE oauth_txs SET status='done', session_token=?, error=NULL WHERE tx=?",
               (token, tx_row["tx"]))


@router.post("/start")
def start(req: GoogleStartRequest):
    row = _create_tx(req.client)
    url = f"{settings.base_url}/oauth/google/start?tx={row['tx']}"
    return {"tx": row["tx"], "url": url, "expiresIn": TX_TTL}


@router.post("/tx")
def get_tx(req: SessionTokenRequest):
    row = db.query_one("SELECT * FROM oauth_txs WHERE tx = ?", (req.token,))
    if not row or row["expires_at"] <= db.now():
        return {"status": "expired"}
    if row["status"] == "pending":
        return {"status": "pending"}
    if row["status"] == "failed":
        detail = row["error"] or "Ошибка входа через Google."
        db.execute("DELETE FROM oauth_txs WHERE tx = ?", (row["tx"],))
        return {"status": "failed", "error": detail}
    if row["status"] == "done" and row["session_token"]:
        token = row["session_token"]
        db.execute("DELETE FROM oauth_txs WHERE tx = ?", (row["tx"],))
        u = authsvc.user_by_token(token)
        if not u:
            return {"status": "failed", "error": "Сессия Google не создана."}
        return {"status": "done", "session": {"token": token, "expiresAt": u["expires_at"], "user": db.user_row(u)}}
    db.execute("DELETE FROM oauth_txs WHERE tx = ?", (row["tx"],))
    return {"status": "expired"}


@browser.get("/oauth/google/start", response_class=HTMLResponse)
def browser_start(tx: str):
    row = db.query_one("SELECT * FROM oauth_txs WHERE tx = ?", (tx,))
    if not row or row["expires_at"] <= db.now():
        return _page("Истёк срок", "<h1>Ссылка больше не действительна</h1><p class='muted'>Вернитесь в приложение и попробуйте снова.</p>")
    if support_mock():
        return _page("Google (тест)", MOCK_FORM.format(tx=tx))
    if not settings.google_configured:
        return _page("Google не настроен",
                     "<h1>Вход через Google не настроен</h1><p class='muted'>Администратор ещё не указал Client ID/Secret на сервере.</p>")
    redirect_uri = f"{settings.base_url}/oauth/google/callback"
    return RedirectResponse(authorize_url(state=tx, redirect_uri=redirect_uri))


@browser.get("/oauth/google/mock", response_class=HTMLResponse)
def browser_mock(tx: str, email: str, password: str = ""):
    row = db.query_one("SELECT * FROM oauth_txs WHERE tx = ?", (tx,))
    if not row or row["expires_at"] <= db.now():
        return _page("Истёк срок", "<h1>Ссылка больше не действительна</h1>")
    email = normalize_email(email)
    if not email or "@" not in email:
        return _page("Ошибка", "<h1>Укажите корректную почту</h1>")
    info = {
        "sub": hash_token(email + "|mock"),
        "email": email,
        "email_verified": True,
        "name": email.split("@")[0].title(),
        "picture": "",
    }
    _finalize(row, info)
    return _redirect_after_done(row)


@browser.get("/oauth/google/callback", response_class=HTMLResponse)
def browser_callback(code: str = "", state: str = "", error: str = ""):
    row = db.query_one("SELECT * FROM oauth_txs WHERE tx = ?", (state,))
    if not row or row["expires_at"] <= db.now():
        return _page("Истёк срок", "<h1>Ссылка больше не действительна</h1>")
    if error or not code:
        db.execute("UPDATE oauth_txs SET status='failed', error=? WHERE tx=?",
                   ("Вход через Google отменён или отклонён.", state))
        return _redirect_after_done(row)
    if support_mock():
        pass
    elif not settings.google_configured:
        db.execute("UPDATE oauth_txs SET status='failed', error=? WHERE tx=?",
                   ("Вход через Google не настроен на сервере.", state))
        return _redirect_after_done(row)
    else:
        try:
            redirect_uri = f"{settings.base_url}/oauth/google/callback"
            tokens = exchange_code(code, redirect_uri)
            info = userinfo(tokens["access_token"])
        except Exception as e:
            db.execute("UPDATE oauth_txs SET status='failed', error=? WHERE tx=?",
                       ("Не удалось получить данные Google: " + str(e), state))
            return _redirect_after_done(row)
        _finalize(row, info)
    return _redirect_after_done(row)


def _redirect_after_done(row):
    final = db.query_one("SELECT * FROM oauth_txs WHERE tx = ?", (row["tx"],))
    if final and final["status"] == "done" and final["session_token"]:
        if final["client"] == "web":
            target = f"{settings.web_origin}/web/?session={final['session_token']}"
        else:
            target = f"{settings.base_url}/oauth/done"
    else:
        target = f"{settings.base_url}/oauth/done"
    return RedirectResponse(target)


@browser.get("/oauth/done", response_class=HTMLResponse)
def done_page():
    return _page("Готово",
                 "<h1>Вход завершён</h1><p class='muted'>Можно закрыть это окно и вернуться в приложение ZanCode.</p>")
