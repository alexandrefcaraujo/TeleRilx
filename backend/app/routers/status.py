"""Diagnostics: is the app up? Is it talking to Telegram?"""
from fastapi import APIRouter

from .. import telegram_client as tg
from ..config import settings

router = APIRouter(prefix="/api", tags=["status"])


@router.get("/health")
async def health() -> dict:
    """Just confirms the server responds."""
    return {"ok": True}


@router.get("/status")
async def status() -> dict:
    """Connection and authentication state with Telegram."""
    connected = tg.client.is_connected()
    # is_user_authorized() can only be called while connected
    authorized = await tg.client.is_user_authorized() if connected else False
    return {
        "connected": connected,
        "authorized": authorized,
        "error": tg.last_connection_error,
        "download_dir": str(settings.download_dir),
    }
