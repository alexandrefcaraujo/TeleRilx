"""Tests the video list route against fake Telegram messages."""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

from app.routers import videos


def message(msg_id, has_file=True):
    file = SimpleNamespace(size=10, duration=1, width=1, height=1, mime_type="video/mp4") if has_file else None
    return SimpleNamespace(id=msg_id, date=datetime(2026, 1, 1, tzinfo=timezone.utc), document=None,
                           file=file, message=f"Aula {msg_id}", grouped_id=None)


def test_messages_without_file_are_skipped(monkeypatch):
    msgs = [message(1), message(2, has_file=False), message(3)]

    async def fake_resolve(dialog_id):
        return object()

    async def iter_messages(entity, limit, **kwargs):
        for m in msgs[:limit]:
            yield m

    async def get_messages(entity, limit, filter):
        return SimpleNamespace(total=len(msgs))

    monkeypatch.setattr(videos, "resolve_entity", fake_resolve)
    monkeypatch.setattr(videos.tg, "client", SimpleNamespace(iter_messages=iter_messages, get_messages=get_messages))
    monkeypatch.setattr(videos.manager, "store", None)

    page = asyncio.run(videos.list_videos(-100, limit=3))
    assert [v["msg_id"] for v in page["items"]] == [1, 3]
    assert page["next_offset"] == 3  # full page of messages: there may be more

    page = asyncio.run(videos.list_videos(-100, limit=2))
    assert [v["msg_id"] for v in page["items"]] == [1]
    assert page["next_offset"] == 2  # the skipped message still counts for paging
