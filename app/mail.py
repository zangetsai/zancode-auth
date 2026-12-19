"""Отправка писем через smtplib (stdlib) — none / ssl / starttls."""
import smtplib
import ssl
from email.message import EmailMessage

from .config import settings


def build_message(to: str, subject: str, text: str) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = subject
    if settings.smtp_from_name and settings.smtp_from:
        msg["From"] = f"{settings.smtp_from_name} <{settings.smtp_from}>"
    else:
        msg["From"] = settings.smtp_from or "ZanCode <noreply@localhost>"
    msg["To"] = to
    msg.set_content(text)
    return msg


def send_mail(to: str, subject: str, text: str) -> None:
    if not settings.smtp_configured:
        raise RuntimeError("Почта для кодов не настроена на сервере (нет SMTP_HOST/SMTP_FROM)")
    msg = build_message(to, subject, text)
    sec = settings.smtp_security
    timeout = 25
    if sec == "ssl":
        ctx = ssl.create_default_context()
        server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, context=ctx, timeout=timeout)
    else:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=timeout)
        server.ehlo()
        if sec == "starttls":
            ctx = ssl.create_default_context()
            server.starttls(context=ctx)
            server.ehlo()
    try:
        if settings.smtp_username:
            server.login(settings.smtp_username, settings.smtp_password)
        server.send_message(msg)
    finally:
        try:
            server.quit()
        except Exception:
            try:
                server.close()
            except Exception:
                pass
