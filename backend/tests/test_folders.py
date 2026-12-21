"""Tests which download folder each chat gets, and how enqueue uses the history."""
import asyncio
from types import SimpleNamespace

import pytest

from app.config import settings
from app.routers import downloads
from app.services.folders import folder_for, peek_folder
from app.services.store import Store
from tests.fakes import FakeClient, msg


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    yield s
    s.close()


def test_same_title_gets_separate_folders(store):
    assert folder_for(store, -1, "Curso") == "Curso"
    assert folder_for(store, -2, "Curso") == "Curso (2)"
    assert folder_for(store, -3, "curso ★") == "curso (3)"  # same folder on Windows
    assert folder_for(store, -1, "Curso") == "Curso"  # stable


def test_survives_restart(tmp_path):
    db = tmp_path / "t.db"
    for dialog_id in (-1, -2):
        s = Store(db)
        folder_for(s, dialog_id, "Curso")
        s.close()
    # asked in the opposite order after a restart
    s = Store(db)
    assert folder_for(s, -2, "Curso") == "Curso (2)"
    assert folder_for(s, -1, "Curso") == "Curso"


def test_real_title_equal_to_a_generated_one(store):
    folder_for(store, -1, "Curso")
    folder_for(store, -2, "Curso")
    assert folder_for(store, -3, "Curso (2)") == "Curso (2) (2)"


def test_peek_does_not_reserve(store):
    folder_for(store, -1, "Curso")
    assert peek_folder(store, -2, "Curso") == "Curso (2)"
    assert peek_folder(store, -3, "Outro") == "Outro"
    assert store.folder_owners() == {"curso": -1}


def test_title_without_usable_characters(store):
    assert folder_for(store, -1, "🔥🔥") == "chat_-1"


@pytest.fixture
def fake_chats(store, monkeypatch):
    """Every chat is titled "Curso" and has two videos: "Aula 1" and "Aula 2"."""
    async def fake_resolve(dialog_id):
        return object()

    manager = downloads.manager.__class__()
    manager.store = store
    monkeypatch.setattr(downloads, "manager", manager)
    monkeypatch.setattr(downloads, "resolve_entity", fake_resolve)
    monkeypatch.setattr(downloads.tg, "client", FakeClient([msg(1, caption="Aula 1"), msg(2, caption="Aula 2")]))
    monkeypatch.setattr(downloads.utils, "get_display_name", lambda entity: "Curso")
    return manager


def enqueue(**kw):
    kw.setdefault("prefix", False)
    return asyncio.run(downloads.enqueue(downloads.EnqueueIn(**kw)))


def test_enqueue_separates_chats_with_the_same_title(fake_chats):
    """Both chats have "Aula 1.mp4": the second one used to be ignored."""
    results = [enqueue(dialog_id=d, msg_ids=[1]) for d in (-1, -2)]
    assert [r["queued"] for r in results] == [1, 1]
    assert [j.path for j in fake_chats.jobs.values()] == [
        settings.download_dir / "Curso" / "Aula 1.mp4",
        settings.download_dir / "Curso (2)" / "Aula 1.mp4",
    ]


def test_enqueue_skips_videos_in_the_history(fake_chats, store):
    store.record_download(-1, 1, "Curso", "Aula 1.mp4", "/outro/hd/Aula 1.mp4", 10, "done")
    store.record_download(-2, 2, "Curso", "Aula 2.mp4", "/x/Aula 2.mp4", 10, "done")  # other chat
    r = enqueue(dialog_id=-1)
    assert (r["queued"], r["already_downloaded"]) == (1, 1)
    assert [j.msg_id for j in fake_chats.jobs.values()] == [2]


def test_enqueue_skips_videos_on_disk(fake_chats, store, tmp_path, monkeypatch):
    monkeypatch.setattr(downloads.settings, "download_dir", tmp_path)
    (tmp_path / "Curso").mkdir()
    (tmp_path / "Curso" / "Aula 1.mp4").write_bytes(b"0" * 10)  # same name and size
    (tmp_path / "Curso" / "Aula 2.mp4").write_bytes(b"0" * 9)  # different size: another file
    r = enqueue(dialog_id=-1)
    assert (r["queued"], r["already_downloaded"]) == (1, 1)
    assert [j.msg_id for j in fake_chats.jobs.values()] == [2]
    assert store.get_download(-1, 1)["status"] == "skipped"


def test_enqueue_skips_exact_deduped_name(fake_chats, store, tmp_path, monkeypatch):
    """Two videos named "Aula": the second is "Aula (2).mp4", which only the exact check finds."""
    monkeypatch.setattr(downloads.settings, "download_dir", tmp_path)
    monkeypatch.setattr(downloads.tg, "client", FakeClient([msg(1, caption="Aula"), msg(2, caption="Aula")]))
    (tmp_path / "Curso").mkdir()
    (tmp_path / "Curso" / "Aula (2).mp4").write_bytes(b"0" * 10)
    r = enqueue(dialog_id=-1, msg_ids=[2])
    assert (r["queued"], r["already_downloaded"]) == (0, 1)
    assert store.downloaded_ids(-1) == {2}


def test_enqueue_documents_numbered_after_their_lesson(fake_chats, store, monkeypatch):
    chat = [msg(1, "doc", name="Cronograma.pdf"), msg(2, caption="Aula 1"),
            msg(3, "doc", name="Slides.pptx", mime="application/octet-stream"),
            msg(4, "doc", name="Aula 2.mkv", mime="application/octet-stream"), msg(5, caption="Aula 3")]
    monkeypatch.setattr(downloads.tg, "client", FakeClient(chat))
    enqueue(dialog_id=-1, kind="all", prefix=True)
    # The .mkv sent as a generic file counts as material of lesson 1
    assert [(j.name, j.kind) for j in fake_chats.jobs.values()] == [
        ("00.1 - Cronograma.pdf", "document"), ("01 - Aula 1.mp4", "video"), ("01.1 - Slides.pptx", "document"),
        ("01.2 - Aula 2.mkv", "document"), ("02 - Aula 3.mp4", "video")]
    # Only documents: same numbers, so the material still lands next to its lesson
    fake_chats.jobs.clear()
    enqueue(dialog_id=-2, kind="document", prefix=True)
    assert [j.name for j in fake_chats.jobs.values()] == [
        "00.1 - Cronograma.pdf", "01.1 - Slides.pptx", "01.2 - Aula 2.mkv"]
    # Only videos: the same numbers as before documents existed, read from the video filter alone
    fake_chats.jobs.clear()
    fake_chats_client = downloads.tg.client
    fake_chats_client.calls.clear()
    enqueue(dialog_id=-3, kind="video", prefix=True)
    assert [j.name for j in fake_chats.jobs.values()] == ["01 - Aula 1.mp4", "02 - Aula 3.mp4"]
    assert fake_chats_client.calls == ["InputMessagesFilterVideo"]


def test_enqueue_redownload_ignores_the_history(fake_chats, store):
    store.record_download(-1, 1, "Curso", "Aula 1.mp4", "/outro/hd/Aula 1.mp4", 10, "done")
    r = enqueue(dialog_id=-1, redownload=True)
    assert (r["queued"], r["already_downloaded"]) == (2, 0)
