"""Настройки бэкенда (переменные окружения, см. .env.example)."""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except Exception:
    pass  # без python-dotenv — только окружение


def _bool(v, default=False):
    s = str(v or "").strip().lower()
    if not s:
        return default
    return s in ("1", "true", "yes", "on")


def _int(v, default):
    try:
        return int(str(v).strip())
    except Exception:
        return default


class Settings:
    def __init__(self):
        env = os.environ
        # База
        self.database_path = env.get("DATABASE_PATH", os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "zancode.db"))
        self.secret_key = env.get("SECRET_KEY", "")

        # SMTP
        sec = env.get("SMTP_SECURITY", "starttls").strip().lower()
        self.smtp_security = sec if sec in ("none", "ssl", "starttls") else "starttls"
        self.smtp_host = env.get("SMTP_HOST", "").strip()
        self.smtp_port = _int(env.get("SMTP_PORT"), 465 if self.smtp_security == "ssl" else 587)
        self.smtp_username = env.get("SMTP_USERNAME", "").strip()
        self.smtp_password = env.get("SMTP_PASSWORD", "").strip()
        self.smtp_from = env.get("SMTP_FROM", "").strip()
        self.smtp_from_name = env.get("SMTP_FROM_NAME", "ZanCode").strip() or "ZanCode"
        self.mail_topic = env.get("MAIL_TOPIC", "Код входа в ZanCode").strip() or "Код входа в ZanCode"

        # Адреса / CORS
        self.base_url = (env.get("BASE_URL", "http://127.0.0.1:8000").rstrip("/")) or "http://127.0.0.1:8000"
        self.web_origin = (env.get("WEB_ORIGIN", "").strip().rstrip("/")) if env.get("WEB_ORIGIN", "").strip() else self.base_url
        self.allowed_origins = [o.strip() for o in env.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]
        # Полный адрес, куда веб-клиент возвращается после входа через Google с ?session=<токен>.
        # По умолчанию — {web_origin}/web/ (как в штатном клиенте), но для ZanAi это
        # https://zangetsai.github.io/zanai/. Указывается в .env / переменных Render как WEB_REDIRECT.
        self.web_redirect = (env.get("WEB_REDIRECT", "").strip().rstrip("/")) or (self.web_origin + "/web/")

        # Google
        self.google_client_id = env.get("GOOGLE_CLIENT_ID", "").strip()
        self.google_client_secret = env.get("GOOGLE_CLIENT_SECRET", "").strip()
        self.google_mock = _bool(env.get("GOOGLE_MOCK"))

        # Лимиты
        self.session_ttl_days = _int(env.get("SESSION_TTL_DAYS"), 30)
        self.code_ttl_min = _int(env.get("CODE_TTL_MIN"), 10)
        self.code_attempts = _int(env.get("CODE_ATTEMPTS"), 5)
        self.resend_cooldown_s = _int(env.get("RESEND_COOLDOWN_S"), 60)

    @property
    def smtp_configured(self):
        return bool(self.smtp_host and self.smtp_from)

    @property
    def google_configured(self):
        return bool(self.google_client_id and self.google_client_secret)


settings = Settings()
