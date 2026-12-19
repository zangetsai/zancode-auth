"""Изолированная проверка сервера-перехватчика по протоколу (сырой сокет)."""
import base64
import os
import socket
import sys
import tempfile
import time

os.environ["SECRET_KEY"] = "k"
_TMP = tempfile.mkdtemp(prefix="zc-smtp-")
os.environ["DATABASE_PATH"] = os.path.join(_TMP, "d.db")
os.environ["SMTP_HOST"] = "127.0.0.1"
os.environ["SMTP_PORT"] = "2525"
os.environ["SMTP_SECURITY"] = "none"
os.environ["SMTP_USERNAME"] = "sender@example.com"
os.environ["SMTP_PASSWORD"] = "pw"
os.environ["SMTP_FROM"] = "sender@example.com"

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.smtp_capture import SMTPServer  # noqa: E402

MAILDIR = os.path.join(_TMP, "mail")
srv = SMTPServer("127.0.0.1", 2525, MAILDIR)
time.sleep(0.2)


def rd(s, label):
    s.settimeout(6)
    try:
        data = s.recv(4096).decode("latin1")
        print(f"{label}: <- {data!r}", flush=True)
        return data
    except Exception as e:
        print(f"{label}: <- recv err {e!r}", flush=True)
        return None


print("connect", flush=True)
s = socket.create_connection(("127.0.0.1", 2525), timeout=6)
rd(s, "greet")
s.sendall(b"EHLO localhost\r\n")
rd(s, "ehlo")
s.sendall(b"AUTH LOGIN\r\n")
rd(s, "auth")
s.sendall(base64.b64encode(b"sender@example.com") + b"\r\n")
rd(s, "user")
s.sendall(base64.b64encode(b"pw") + b"\r\n")
rd(s, "pass")
s.sendall(b"MAIL FROM:<sender@example.com>\r\n")
rd(s, "mail")
s.sendall(b"RCPT TO:<to@example.com>\r\n")
rd(s, "rcpt")
s.sendall(b"DATA\r\n")
rd(s, "data")
s.sendall(b"Subject: Test\r\n\r\nHello 123456\r\n.\r\n")
rd(s, "dot")
s.sendall(b"QUIT\r\n")
rd(s, "quit")
s.close()
print("mails:", os.listdir(MAILDIR), flush=True)
