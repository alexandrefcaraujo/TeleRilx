"""Reusable route dependencies."""
from fastapi import HTTPException

from . import telegram_client as tg


async def require_auth() -> None:
    """Block the route when there is no connection or no login."""
    if not tg.client.is_connected():
        raise HTTPException(503, f"Sem conexão com o Telegram: {tg.last_connection_error}")
    if not await tg.client.is_user_authorized():
        raise HTTPException(401, "Faça login primeiro.")
