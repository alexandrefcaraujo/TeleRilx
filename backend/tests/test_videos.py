"""Tests the video list route against fake Telegram messages."""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

from app.routers import videos
from app.services.store import Store


def message(msg_id, has_file=True):
    file = SimpleNamespace(size=10, duration=1, width=1, height=1, mime_type="video/mp4") if has_file else None
    return SimpleNamespace(id=msg_id, date=datetime(2026, 1, 1, tzinfo=timezone.utc), document=None,
                           file=file, message=f"Aula {msg_id}", grouped_id=None)


def setup(monkeypatch, tmp_path, msgs):
    """Fake Telegram with these messages; downloads go to tmp_path/downloads/Canal."""

    async def fake_resolve(dialog_id):
        return object()

    async def iter_messages(entity, limit, **kwargs):
        for m in msgs[:limit]:
            yield m

    async def get_messages(entity, limit, filter):
        return SimpleNamespace(total=len(msgs))

    monkeypatch.setattr(videos, "resolve_entity", fake_resolve)
    monkeypatch.setattr(videos.tg, "client", SimpleNamespace(iter_messages=iter_messages, get_messages=get_messages))
    store = Store(tmp_path / "t.db")
    monkeypatch.setattr(videos.manager, "store", store)
    monkeypatch.setattr(videos.utils, "get_display_name", lambda entity: "Canal")
    monkeypatch.setattr(videos.settings, "download_dir", tmp_path / "downloads")
    return store


def test_messages_without_file_are_skipped(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, [message(1), message(2, has_file=False), message(3)])
    page = asyncio.run(videos.list_videos(-100, limit=3))
    assert [v["msg_id"] for v in page["items"]] == [1, 3]
    assert page["next_offset"] == 3  # full page of messages: there may be more

    page = asyncio.run(videos.list_videos(-100, limit=2))
    assert [v["msg_id"] for v in page["items"]] == [1]
    assert page["next_offset"] == 2  # the skipped message still counts for paging


def test_downloaded_flag_and_count(monkeypatch, tmp_path):
    store = setup(monkeypatch, tmp_path, [message(1), message(2), message(3)])
    store.record_download(-100, 1, "Canal", "x.mp4", "/outro/hd/x.mp4", 10, "done")  # history
    folder = tmp_path / "downloads" / "Canal"
    folder.mkdir(parents=True)
    (folder / "02 - Aula 2.mp4").write_bytes(b"0" * 10)  # on disk only
    page = asyncio.run(videos.list_videos(-100))
    assert [v["downloaded"] for v in page["items"]] == [True, True, False]
    assert page["downloaded_count"] == 2
    assert store.get_download(-100, 2)["path"] == str(folder / "02 - Aula 2.mp4")
