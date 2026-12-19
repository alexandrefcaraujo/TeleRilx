"""Single Telethon client instance shared by the whole app."""
from telethon import TelegramClient

from .config import settings

# One client per process: Telethon does not like several connections
# using the same session file at the same time.
client = TelegramClient(
    str(settings.session_path),
    settings.api_id,
    settings.api_hash,
    device_model="TeleRilx",
    app_version="1.0.0",
)

# Last connection error, shown by /api/status
last_connection_error: str | None = None


async def connect() -> None:
    """Connect to Telegram without crashing the server if it fails."""
    global last_connection_error
    try:
        await client.connect()
        last_connection_error = None
    except Exception as exc:  # network, invalid API_ID etc.
        last_connection_error = f"{type(exc).__name__}: {exc}"


async def disconnect() -> None:
    if client.is_connected():
        await client.disconnect()


async def resolve_entity(dialog_id: int):
    """Find the entity by peer id.

    get_entity uses the session cache (filled when dialogs are listed).
    If it is not there, walk the dialogs once to fill it.
    """
    try:
        return await client.get_entity(dialog_id)
    except ValueError:
        async for d in client.iter_dialogs():
            if d.id == dialog_id:
                return d.entity
    raise LookupError(f"Grupo/canal {dialog_id} não encontrado.")
