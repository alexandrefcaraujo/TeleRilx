"""Telegram login flow: phone -> code -> 2FA password (if enabled).

The intermediate state (phone and phone_code_hash) lives in memory: the app is
local and single-user, so it needs neither a database nor cookies.
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from telethon import errors

from .. import telegram_client as tg
from ..services.downloader import manager

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Holds what Telegram returns in step 1 and expects back in step 2
_pending: dict[str, str] = {}


class PhoneIn(BaseModel):
    phone: str  # international format, e.g. +5565999999999


class CodeIn(BaseModel):
    code: str


class PasswordIn(BaseModel):
    password: str


def _me_dict(me) -> dict:
    """Only the fields the frontend needs, without exposing the whole object."""
    return {
        "id": me.id,
        "name": " ".join(filter(None, [me.first_name, me.last_name])),
        "username": me.username,
    }


def _require_connection() -> None:
    if not tg.client.is_connected():
        raise HTTPException(503, f"Sem conexão com o Telegram: {tg.last_connection_error}")


@router.get("/me")
async def me() -> dict:
    _require_connection()
    if not await tg.client.is_user_authorized():
        return {"authorized": False}
    return {"authorized": True, "user": _me_dict(await tg.client.get_me())}


@router.post("/send-code")
async def send_code(body: PhoneIn) -> dict:
    """Step 1: Telegram sends the code to the Telegram app (or SMS)."""
    _require_connection()
    phone = body.phone.replace(" ", "").replace("-", "")
    try:
        sent = await tg.client.send_code_request(phone)
    except errors.PhoneNumberInvalidError:
        raise HTTPException(400, "Número inválido. Use o formato +5565999999999.")
    except errors.FloodWaitError as e:
        raise HTTPException(429, f"Muitas tentativas. Aguarde {e.seconds} segundos.")
    _pending["phone"] = phone
    _pending["hash"] = sent.phone_code_hash
    return {"ok": True}


@router.post("/sign-in")
async def sign_in(body: CodeIn) -> dict:
    """Step 2: check the code. If the account has 2FA, ask for the password."""
    _require_connection()
    if "phone" not in _pending:
        raise HTTPException(400, "Peça o código primeiro.")
    try:
        me = await tg.client.sign_in(
            phone=_pending["phone"],
            code=body.code.strip(),
            phone_code_hash=_pending["hash"],
        )
    except errors.SessionPasswordNeededError:
        # Correct code, but the account has two-step verification
        return {"ok": False, "needs_password": True}
    except errors.PhoneCodeInvalidError:
        raise HTTPException(400, "Código incorreto.")
    except errors.PhoneCodeExpiredError:
        _pending.clear()
        raise HTTPException(400, "Código expirou. Peça outro.")
    _pending.clear()
    manager.restore()  # downloads pending from before the login go back to the queue
    return {"ok": True, "user": _me_dict(me)}


@router.post("/password")
async def password(body: PasswordIn) -> dict:
    """Step 3 (2FA only): two-step verification password."""
    _require_connection()
    try:
        me = await tg.client.sign_in(password=body.password)
    except errors.PasswordHashInvalidError:
        raise HTTPException(400, "Senha incorreta.")
    _pending.clear()
    manager.restore()  # downloads pending from before the login go back to the queue
    return {"ok": True, "user": _me_dict(me)}


@router.post("/logout")
async def logout() -> dict:
    """Log out of Telegram and delete the .session file."""
    _require_connection()
    await tg.client.log_out()
    # log_out() disconnects; reconnect so a new login works without a restart
    await tg.connect()
    return {"ok": True}
