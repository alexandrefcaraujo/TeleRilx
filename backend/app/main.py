"""FastAPI entry point.

Run from the backend/ folder:
    uvicorn app.main:app --host 127.0.0.1 --port 8000 --timeout-graceful-shutdown 3 --reload

The timeout matters: an open page holds a live progress connection (SSE) that
never ends, so without it Ctrl+C would hang and skip the final queue save.
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import telegram_client as tg
from .config import ROOT_DIR
from .config import settings
from .routers import auth, dialogs, downloads, status, videos
from .services.downloader import manager
from .services.store import Store


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Connect to Telegram on startup and disconnect on shutdown
    await tg.connect()
    # Creates or migrates the schema (and imports the old queue.json/folders.json)
    store = Store(settings.db_path)
    manager.start(settings.max_parallel, store)
    # Restore the saved queue if already logged in; otherwise right after login
    if tg.client.is_connected() and await tg.client.is_user_authorized():
        manager.restore()
    yield
    await manager.stop()  # saves the queue one last time, so close the store after it
    store.close()
    await tg.disconnect()


app = FastAPI(title="TeleRilx", version="1.0.0", lifespan=lifespan)

# API routes
app.include_router(status.router)
app.include_router(auth.router)
app.include_router(dialogs.router)
app.include_router(videos.router)
app.include_router(downloads.router)

# Static frontend served at "/". Mounted last so it does not
# shadow the /api/* routes.
app.mount("/", StaticFiles(directory=ROOT_DIR / "frontend", html=True), name="frontend")
