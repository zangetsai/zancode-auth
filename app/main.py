"""ZanCode Auth — облачный бэкенд авторизации (FastAPI)."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .routers import email_auth, google_auth, session

app = FastAPI(title="ZanCode Auth", version="1.0.0")

_origins = []
for o in [settings.web_origin, *settings.allowed_origins]:
    if o and o not in _origins:
        _origins.append(o)
if _origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(email_auth.router)
app.include_router(google_auth.router)
app.include_router(google_auth.browser)
app.include_router(session.router)

_WEB = Path(__file__).resolve().parent.parent / "web"
app.mount("/web", StaticFiles(directory=str(_WEB), html=True), name="web")


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/web/")
