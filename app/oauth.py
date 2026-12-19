"""Google OAuth2 (authorization code flow): authorize URL, exchange, userinfo."""
import urllib.parse

import httpx

from .config import settings

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


def authorize_url(state: str, redirect_uri: str) -> str:
    p = {
        "client_id": settings.google_client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "select_account",
    }
    return AUTH_URL + "?" + urllib.parse.urlencode(p)


def exchange_code(code: str, redirect_uri: str) -> dict:
    data = {
        "code": code,
        "client_id": settings.google_client_id,
        "client_secret": settings.google_client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }
    r = httpx.post(TOKEN_URL, data=data, timeout=25)
    r.raise_for_status()
    j = r.json()
    if "access_token" not in j:
        raise RuntimeError("Google не вернул access_token")
    return j


def userinfo(access_token: str) -> dict:
    r = httpx.get(USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"}, timeout=25)
    r.raise_for_status()
    return r.json()


def support_mock() -> bool:
    return settings.google_mock
