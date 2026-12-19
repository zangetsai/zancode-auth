"""Pydantic-схемы запросов/ответов."""
import re

from pydantic import BaseModel, Field, field_validator

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class EmailStartRequest(BaseModel):
    purpose: str = Field(..., pattern="^(register|login)$")
    email: str
    password: str = Field(..., min_length=1, max_length=128)
    name: str = ""

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        v = (v or "").strip().lower()
        if not EMAIL_RE.match(v):
            raise ValueError("Введите корректный email")
        if len(v) > 254:
            raise ValueError("Email слишком длинный")
        return v

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        v = (v or "").strip()
        if len(v) > 80:
            raise ValueError("Имя слишком длинное")
        return v


class EmailVerifyRequest(BaseModel):
    flowId: str = Field(..., min_length=1, max_length=64)
    code: str = Field(..., min_length=1, max_length=8)


class ResendRequest(BaseModel):
    flowId: str = Field(..., min_length=1, max_length=64)


class GoogleStartRequest(BaseModel):
    client: str = Field("desktop", pattern="^(desktop|web)$")


class SessionTokenRequest(BaseModel):
    token: str = Field(..., min_length=1, max_length=128)
