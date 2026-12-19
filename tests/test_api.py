"""Сквозные тесты облачного бэкенда (email+код и Google mock). Запуск из папки backend:

    .venv\\Scripts\\python.exe tests\\test_api.py

Перед запуском поднимается локальный SMTP-сервер-перехватчик на 127.0.0.1:2525.
"""
import os
import re
import sys
import tempfile

os.environ["SECRET_KEY"] = "test-secret-key"

_TMP = tempfile.mkdtemp(prefix="zc-cloud-test-")
os.environ["DATABASE_PATH"] = os.path.join(_TMP, "zancode.db")
os.environ["SMTP_HOST"] = "127.0.0.1"
os.environ["SMTP_PORT"] = "2525"
os.environ["SMTP_SECURITY"] = "none"
os.environ["SMTP_USERNAME"] = "sender@example.com"
os.environ["SMTP_PASSWORD"] = "capture-password"
os.environ["SMTP_FROM"] = "sender@example.com"
os.environ["SMTP_FROM_NAME"] = "ZanCode Test"
os.environ["GOOGLE_MOCK"] = "1"
os.environ["BASE_URL"] = "http://127.0.0.1:8000"
os.environ["RESEND_COOLDOWN_S"] = "60"
os.environ["CODE_ATTEMPTS"] = "5"

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

from tests.smtp_capture import SMTPServer, latest_mail, mail_body  # noqa: E402

MAILDIR = os.path.join(_TMP, "mail")
server = SMTPServer("127.0.0.1", 2525, MAILDIR)

from app.main import app  # noqa: E402  (config уже прочитан из env до импорта)

client = TestClient(app)

PASS = 0
FAIL = 0
FAILED = []


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS {name}")
    else:
        FAIL += 1
        FAILED.append(name)
        print(f"FAIL {name}" + (f" :: {extra}" if extra else ""))


def code_from_mail(n_before=None):
    """Берём последнее письмо после n_before захваченных и вытаскиваем 6-значный код."""
    if n_before is None:
        prev = latest_mail(MAILDIR)
        n_before = int(os.path.basename(prev).split("_")[1].split(".")[0]) if prev else 0
    # дождаться нового письма
    path = None
    import time
    for _ in range(50):
        cur = latest_mail(MAILDIR)
        if cur:
            n = int(os.path.basename(cur).split("_")[1].split(".")[0])
            if n > n_before:
                path = cur
                break
        time.sleep(0.1)
    if not path:
        return None
    body = mail_body(path)
    m = re.search(r"\b(\d{6})\b", body)
    return m.group(1) if m else None


def count_mail():
    import glob
    return len(glob.glob(os.path.join(MAILDIR, "mail_*.json")))


def main():
    # --- health ---
    j = client.get("/api/auth/health").json()
    check("health ok", j.get("ok") is True and j.get("google") is True and j.get("smtp") is True, str(j))

    # --- регистрация: start -> письмо с кодом -> verify ---
    n0 = count_mail()
    r = client.post("/api/auth/email/start", json={
        "purpose": "register", "name": "Тест Юзер", "email": "alice@example.com", "password": "secret123"})
    check("register start returns flow", r.status_code == 200 and r.json().get("flowId"), str(r.json()))
    flow_id = r.json()["flowId"]
    check("register start sends mail", count_mail() > n0)
    code = code_from_mail(n0)
    check("registration email contains 6-digit code", bool(code), str(code))

    # неверный код
    r = client.post("/api/auth/email/verify", json={"flowId": flow_id, "code": "000000"})
    check("verify rejects wrong code", r.status_code == 400 and "Осталось попыток" in r.json()["detail"], str(r.json()))
    # правильный код
    r = client.post("/api/auth/email/verify", json={"flowId": flow_id, "code": code})
    check("verify correct code returns session+user", r.status_code == 200 and r.json()["session"]["token"]
          and r.json()["session"]["user"]["email"] == "alice@example.com", str(r.json()))
    tok = r.json()["session"]["token"]

    # me
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
    check("me returns user", r.status_code == 200 and r.json()["email"] == "alice@example.com"
          and r.json()["emailVerified"] is True, str(r.json()))
    check("me without token -> 401", client.get("/api/auth/me").status_code == 401)

    # --- дубликат регистрации ---
    r = client.post("/api/auth/email/start", json={
        "purpose": "register", "name": "Alice", "email": "ALICE@example.com", "password": "secret123"})
    check("duplicate register rejected", r.status_code == 409, str(r.json()))

    # --- вход неправильным паролем (не раскрываем email) ---
    r = client.post("/api/auth/email/start", json={
        "purpose": "login", "email": "alice@example.com", "password": "badpass"})
    check("login wrong password rejected", r.status_code == 400 and "Неверный email или пароль" in r.json()["detail"], str(r.json()))

    # --- вход правильным паролем + код ---
    ln = count_mail()
    r = client.post("/api/auth/email/start", json={
        "purpose": "login", "email": "alice@example.com", "password": "secret123"})
    check("login start returns flow", r.status_code == 200 and r.json().get("flowId"), str(r.json()))
    lf = r.json()["flowId"]
    lcode = code_from_mail(ln)
    r = client.post("/api/auth/email/verify", json={"flowId": lf, "code": lcode})
    check("login verify returns session", r.status_code == 200 and r.json()["session"]["user"]["email"] == "alice@example.com")

    # --- cooldown на resend ---
    r = client.post("/api/auth/email/start", json={
        "purpose": "register", "name": "Боб", "email": "bob@example.com", "password": "secret123"})
    fid = r.json()["flowId"]
    r = client.post("/api/auth/email/resend", json={"flowId": fid})
    check("resend during cooldown blocked", r.status_code == 429, str(r.json()))

    # --- Google mock: desktop (tx-опрос), создание нового юзера ---
    r = client.post("/api/auth/google/start", json={"client": "desktop"})
    tx = r.json()["tx"]
    check("google start returns tx+url", r.status_code == 200 and tx and "oauth/google/start" in r.json()["url"])
    client.get("/oauth/google/mock", params={"tx": tx, "email": "carol@example.com", "password": "x"})
    r = client.post("/api/auth/google/tx", json={"token": tx})
    check("google mock desktop session", r.status_code == 200 and r.json()["status"] == "done"
          and r.json()["session"]["user"]["provider"] == "google", str(r.json()))
    gt = r.json()["session"]["token"]
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {gt}"})
    check("google mock user has verified email", r.status_code == 200 and r.json()["email"] == "carol@example.com"
          and r.json()["emailVerified"] is True and r.json()["provider"] == "google", str(r.json()))

    # повторное использование tx запрещено
    r = client.post("/api/auth/google/tx", json={"token": tx})
    check("google tx consumed once", r.status_code == 200 and r.json()["status"] == "expired", str(r.json()))

    # --- Google mock: link на существующий локальный аккаунт (тот же email) ---
    r = client.post("/api/auth/google/start", json={"client": "web"})
    tx2 = r.json()["tx"]
    client.get("/oauth/google/mock", params={"tx": tx2, "email": "alice@example.com"})
    r = client.post("/api/auth/google/tx", json={"token": tx2})
    check("google mock links to local account by email", r.status_code == 200 and r.json()["status"] == "done"
          and r.json()["session"]["user"]["email"] == "alice@example.com", str(r.json()))

    # --- logout + повторная авторизация токена ---
    r = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {tok}"})
    check("logout ok", r.status_code == 200)
    check("me after logout -> 401", client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401)

    # --- исчерпание попыток ---
    r = client.post("/api/auth/email/start", json={
        "purpose": "register", "name": "Дэн", "email": "dan@example.com", "password": "secret123"})
    fid2 = r.json()["flowId"]
    for i in range(5):
        r = client.post("/api/auth/email/verify", json={"flowId": fid2, "code": "111111"})
    check("attempts exhausted -> flow gone", r.status_code == 400 and "попыт" in r.json()["detail"], str(r.json()))

    # --- удаление аккаунта ---
    r = client.post("/api/auth/account/delete", headers={"Authorization": f"Bearer {gt}"})
    check("delete account ok", r.status_code == 200)
    check("me after delete -> 401", client.get("/api/auth/me", headers={"Authorization": f"Bearer {gt}"}).status_code == 401)

    print(f"\nPASS={PASS} FAIL={FAIL}")
    server.close()
    if FAILED:
        print("failed:", FAILED)
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
