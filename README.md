# ZanCode Auth — облачный бэкенд авторизации

Единый сервис аутентификации для **десктопного приложения** и **веба**:

- вход/регистрация по **email + пароль + одноразовый код из письма** (письма шлёт
  сам сервер через SMTP: Gmail / Yandex / Mail.ru и т.д.);
- вход через **Google** (OAuth2, `email_verified` от Google — доверяем);
- пользователь подтверждает почту **один раз** при регистрации и далее входит по
  паролю (+код);
- сессии с TTL, защита паролей (PBKDF2), коды хранятся только хешем,
  ограничение попыток и повторной отправки.

## Общий контур

```
Десктоп ZanCode                 Веб (WebView / браузер)
   │  POST /api/auth/...            │  GET /web/
   ▼                                ▼
   └──────────► FastAPI + SQLite (этот проект)
                  │  SMTP  ──► письмо с кодом
                  │  Google OAuth2
```

Один аккаунт используется и в десктопе, и на сайте (общая БД, общие сессии).

## API

### Секция `email` — вход/регистрация по коду
| Метод | Путь | Назначение |
|---|---|---|
| POST | `/api/auth/email/start` | создать flow и отправить код (`purpose: register\|login`, `email`, `password`, `name*`) |
| POST | `/api/auth/email/verify` | подтвердить код (`flowId`, `code`) → `{session:{token,expiresAt,user}}` |
| POST | `/api/auth/email/resend` | отправить новый код (`flowId`), cooldown |

### Секция `google` — вход через Google
| Метод | Путь | Назначение |
|---|---|---|
| POST | `/api/auth/google/start` | начать OAuth (`client: desktop\|web`) → `{tx, url}` |
| (browser) | `/oauth/google/start?tx=…` | открыть страницу Google (или mock) |
| (browser) | `/oauth/google/callback` | колбэк Google |
| POST | `/api/auth/google/tx` | забрать результат один раз (`token: tx`) → `{status, session}` |

### Секция `session`
| Метод | Путь |
|---|---|
| GET | `/api/auth/me` |
| POST | `/api/auth/logout` |
| POST | `/api/auth/account/delete` |
| GET | `/api/auth/health` |

Веб-интерфейс входа: `GET /web/` (одностраничное приложение).

## Локальный запуск (Windows)

```powershell
copy .env.example .env      # и заполните значения
.\setup.ps1                 # venv + deps
.\run.ps1                   # uvicorn --reload на 127.0.0.1:8000
```

Откройте `http://127.0.0.1:8000/web/`.

## Docker

```bash
cp .env.example .env
docker compose up --build
```

База сохраняется в `./data/` (volume). При деплое (Render/Railway/Fly/VPS)
укажите те же переменные через интерфейс хостинга и `DATABASE_PATH=/app/data/zancode.db`.

## Переменные окружения (.env)

| Переменная | Назначение |
|---|---|
| `DATABASE_PATH` | путь к SQLite (по умолчанию `./data/zancode.db`) |
| `SECRET_KEY` | секрет для подписи (задайте длинную случайную строку!) |
| `SMTP_HOST` / `SMTP_PORT` | почтовый сервер (например `smtp.gmail.com:587`) |
| `SMTP_SECURITY` | `none` \| `ssl` \| `starttls` |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | пароль приложения (не обычный!) |
| `SMTP_FROM` / `SMTP_FROM_NAME` | отправитель |
| `MAIL_TOPIC` | тема письма |
| `BASE_URL` | публичный адрес бэкенда (для OAuth redirect) |
| `WEB_ORIGIN` | ориджин веб-клиента (если сайт отдельно) |
| `ALLOWED_ORIGINS` | доп. CORS-ориджины через запятую |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Google OAuth2 (Web application) |
| `GOOGLE_MOCK` | `1` — тестовый вход без реального Google (не для прода!) |
| `SESSION_TTL_DAYS` / `CODE_TTL_MIN` / `CODE_ATTEMPTS` / `RESEND_COOLDOWN_S` | лимиты |

## Безопасность

- пароли хешируются PBKDF2-SHA256 (150k итераций, соль 16 байт);
- код из письма в БД хранится только как SHA-256-хеш (письмо уходит с открытым кодом);
- сверка кода — timing-safe; 5 попыток, TTL 10 мин, повтор через 60 с;
- сессии — случайные токены (32 байта), в БД только хеш; TTL по умолчанию 30 дней;
- Google: в пускаем пользователей, у которых `email_verified` от Google.

## Тесты

```powershell
.\.venv\Scripts\python.exe tests\test_api.py
```

Поднимает локальный SMTP-перехватчик на 127.0.0.1:2525 и прогоняет сквозной сценарий
(email-код, Google mock), 23 проверки. `GOOGLE_MOCK=1`, SMTP — на перехватчик.
