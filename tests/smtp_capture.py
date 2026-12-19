"""Минимальный SMTP-сервер-перехватчик для тестов (без внешних зависимостей).

Захватывает письма в mail.json:
  {n, mail_from, rcpt, auth_user, raw}
Поддерживает EHLO/HELO, MAIL FROM, RCPT TO, DATA, AUTH LOGIN (3 шага) и QUIT.
"""
import base64
import json
import os
import socket
import threading


class SMTPServer:
    def __init__(self, host: str, port: int, maildir: str):
        self.maildir = maildir
        self.n = 0
        os.makedirs(maildir, exist_ok=True)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((host, port))
        self.sock.listen(16)
        self.sock.settimeout(1.0)
        threading.Thread(target=self._loop, daemon=True).start()

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass

    def _loop(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    @staticmethod
    def _send(conn, text: str):
        conn.sendall((text + "\r\n").encode("latin1"))

    def _save(self, mail_from, rcpts, auth_user, raw):
        self.n += 1
        rec = {"n": self.n, "mail_from": mail_from, "rcpt": rcpts, "auth_user": auth_user, "raw": raw}
        with open(os.path.join(self.maildir, f"mail_{self.n}.json"), "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False)

    def _handle(self, conn):
        try:
            conn.settimeout(15)
            self._send(conn, "220 localhost ESMTP capture")
            buf = b""
            mail_from = ""
            rcpts = []
            auth_user = ""
            in_data = False
            data_lines = []
            auth_stage = 0  # 0 none, 1 wait user, 2 wait pass
            while True:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    line = line.rstrip(b"\r").decode("latin1")
                    if in_data:
                        if line == ".":
                            in_data = False
                            raw = "\r\n".join(data_lines)
                            self._save(mail_from, rcpts, auth_user, raw)
                            self._send(conn, "250 2.0.0 OK: queued")
                        else:
                            data_lines.append(line)
                        continue
                    up = line.upper()
                    if up.startswith("EHLO") or up.startswith("HELO"):
                        self._send(conn, "250-localhost\r\n250-AUTH LOGIN PLAIN\r\n250 8BITMIME")
                    elif up.startswith("MAIL FROM:"):
                        mail_from = line[10:].strip()
                        self._send(conn, "250 OK")
                    elif up.startswith("RCPT TO:"):
                        rcpts.append(line[8:].strip())
                        self._send(conn, "250 OK")
                    elif up.startswith("AUTH LOGIN") or up.startswith("AUTH"):
                        auth_stage = 1
                        if " " in line and up.startswith("AUTH LOGIN"):
                            parts = line.split()
                            if len(parts) >= 3:
                                try:
                                    auth_user = base64.b64decode(parts[2]).decode("latin1")
                                    auth_stage = 2
                                except Exception:
                                    auth_stage = 1
                        self._send(conn, "334 VXNlcm5hbWU6")
                    elif auth_stage == 1:
                        try:
                            auth_user = base64.b64decode(line).decode("latin1")
                        except Exception:
                            auth_user = line
                        auth_stage = 2
                        self._send(conn, "334 UGFzc3dvcmQ6")
                    elif auth_stage == 2:
                        auth_stage = 0
                        self._send(conn, "235 2.7.0 Authentication successful")
                    elif up == "DATA":
                        in_data = True
                        data_lines = []
                        self._send(conn, "354 End data with <CR><LF>.<CR><LF>")
                    elif up.startswith("QUIT"):
                        self._send(conn, "221 2.0.0 Bye")
                        break
                    else:
                        self._send(conn, "250 OK")
        except Exception:
            pass
        finally:
            try:
                conn.close()
            except Exception:
                pass


def latest_mail(maildir):
    files = [f for f in os.listdir(maildir) if f.startswith("mail_") and f.endswith(".json")]
    if not files:
        return None
    files.sort(key=lambda f: int(f[5:-5]))
    return os.path.join(maildir, files[-1])


def mail_body(path):
    """Возвращает декодированное тело письма (обрабатывает base64/CTE)."""
    import email
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    msg = email.message_from_string(data["raw"])
    payload = msg.get_payload(decode=True)
    if payload is None:
        return ""
    charset = msg.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset)
    except Exception:
        return payload.decode("utf-8", "replace")
