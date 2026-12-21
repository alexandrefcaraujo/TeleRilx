"""Tests the video/document list route against a fake Telegram client."""
import asyncio

import pytest

from app.routers import videos
from app.services.store import Store
from tests.fakes import FakeClient, msg


@pytest.fixture
def chat(monkeypatch, tmp_path):
    """Install a fake chat; downloads go to tmp_path/downloads/Canal."""
    def install(messages):
        async def fake_resolve(dialog_id):
            return object()

        store = Store(tmp_path / "t.db")
        monkeypatch.setattr(videos, "resolve_entity", fake_resolve)
        monkeypatch.setattr(videos.tg, "client", FakeClient(messages))
        monkeypatch.setattr(videos.manager, "store", store)
        monkeypatch.setattr(videos.utils, "get_display_name", lambda entity: "Canal")
        monkeypatch.setattr(videos.settings, "download_dir", tmp_path / "downloads")
        return store
    return install


def listing(**kw):
    return asyncio.run(videos.list_videos(-100, **kw))


def test_messages_without_file_are_skipped(chat):
    chat([msg(1, caption="Aula 1"), msg(2, "none"), msg(3, caption="Aula 3")])
    page = listing(limit=3)
    assert [v["msg_id"] for v in page["items"]] == [1, 3]
    assert page["next_offset"] is None
    page = listing(limit=1)
    assert [v["msg_id"] for v in page["items"]] == [1]
    assert page["next_offset"] == 1


def test_kinds_and_totals(chat):
    chat([msg(1, caption="Aula 1"), msg(2, "doc", name="Apostila.pdf"),
          msg(3, "doc", name="Aula 2.mkv", mime="application/octet-stream"), msg(4, "doc", name="Lista.zip")])
    videos_page = listing(kind="video")
    assert [(v["msg_id"], v["kind"]) for v in videos_page["items"]] == [(1, "video")]
    assert (videos_page["total"], videos_page["video_total"]) == (1, 1)
    docs = listing(kind="document")
    assert [(v["name"], v["duration"], v["video_file"]) for v in docs["items"]] == [
        ("Apostila.pdf", None, False), ("Aula 2.mkv", None, True), ("Lista.zip", None, False)]
    assert (docs["total"], docs["video_total"]) == (3, 1)
    assert listing(kind="all")["total"] == 4
    assert "prefix" not in docs["items"][0]  # previewed by the frontend, exact at enqueue


def test_list_reads_only_the_page(chat):
    chat([msg(i, caption=f"Aula {i}") for i in range(1, 6)])
    listing(limit=2)
    client = videos.tg.client
    # One walk of the video filter (stopped after the page) plus two counts
    assert client.calls == ["InputMessagesFilterVideo", "count:InputMessagesFilterVideo",
                            "count:InputMessagesFilterDocument"]


def test_invalid_kind(chat):
    chat([])
    with pytest.raises(videos.HTTPException):
        listing(kind="photos")


def test_downloaded_flag_and_count(chat, tmp_path):
    store = chat([msg(1, caption="Aula 1"), msg(2, caption="Aula 2"), msg(3, caption="Aula 3"),
                  msg(4, "doc", name="Apostila.pdf")])
    store.record_download(-100, 1, "Canal", "x.mp4", "/outro/hd/x.mp4", 10, "done")  # history
    store.record_download(-100, 4, "Canal", "Apostila.pdf", "/x/Apostila.pdf", 10, "done", "document")
    folder = tmp_path / "downloads" / "Canal"
    folder.mkdir(parents=True)
    (folder / "02 - Aula 2.mp4").write_bytes(b"0" * 10)  # on disk only
    page = listing()
    assert [v["downloaded"] for v in page["items"]] == [True, True, False]
    assert page["downloaded_count"] == 2  # the downloaded document does not count among videos
    assert store.get_download(-100, 2)["path"] == str(folder / "02 - Aula 2.mp4")
    assert listing(kind="all")["downloaded_count"] == 3
