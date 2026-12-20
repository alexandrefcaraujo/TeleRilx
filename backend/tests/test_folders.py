"""Tests which download folder each chat gets."""
import asyncio
from types import SimpleNamespace

from app.config import settings
from app.routers import downloads
from app.services.folders import FolderRegistry


def test_same_title_gets_separate_folders(tmp_path):
    reg = FolderRegistry(tmp_path / "folders.json")
    assert reg.folder_for(-1, "Curso") == "Curso"
    assert reg.folder_for(-2, "Curso") == "Curso (2)"
    assert reg.folder_for(-3, "curso ★") == "curso (3)"  # same folder on Windows
    assert reg.folder_for(-1, "Curso") == "Curso"  # stable


def test_survives_restart(tmp_path):
    file = tmp_path / "folders.json"
    FolderRegistry(file).folder_for(-1, "Curso")
    FolderRegistry(file).folder_for(-2, "Curso")
    # asked in the opposite order after a restart
    reg = FolderRegistry(file)
    assert reg.folder_for(-2, "Curso") == "Curso (2)"
    assert reg.folder_for(-1, "Curso") == "Curso"


def test_real_title_equal_to_a_generated_one(tmp_path):
    reg = FolderRegistry(tmp_path / "folders.json")
    reg.folder_for(-1, "Curso")
    reg.folder_for(-2, "Curso")
    assert reg.folder_for(-3, "Curso (2)") == "Curso (2) (2)"


def test_title_without_usable_characters(tmp_path):
    reg = FolderRegistry(tmp_path / "folders.json")
    assert reg.folder_for(-1, "🔥🔥") == "chat_-1"


def test_corrupted_file_is_ignored(tmp_path):
    for content in ("{half", "[]"):
        (tmp_path / "folders.json").write_text(content, encoding="utf-8")
        assert FolderRegistry(tmp_path / "folders.json").folder_for(-1, "Curso") == "Curso"


def test_enqueue_separates_chats_with_the_same_title(tmp_path, monkeypatch):
    """Both chats have "Aula.mp4": the second one used to be ignored."""
    async def fake_resolve(dialog_id):
        return object()

    async def fake_messages(entity, **kwargs):
        yield object()

    manager = downloads.manager.__class__()
    monkeypatch.setattr(downloads, "manager", manager)
    monkeypatch.setattr(downloads, "registry", FolderRegistry(tmp_path / "folders.json"))
    monkeypatch.setattr(downloads, "resolve_entity", fake_resolve)
    monkeypatch.setattr(downloads.tg, "client", SimpleNamespace(iter_messages=fake_messages))
    monkeypatch.setattr(downloads.utils, "get_display_name", lambda entity: "Curso")
    monkeypatch.setattr(downloads, "video_dict", lambda m: {"msg_id": 1, "caption": "Aula", "size": 10})

    async def main():
        return [await downloads.enqueue(downloads.EnqueueIn(dialog_id=d, prefix=False)) for d in (-1, -2)]

    results = asyncio.run(main())
    assert [r["queued"] for r in results] == [1, 1]
    assert [j.path for j in manager.jobs.values()] == [
        settings.download_dir / "Curso" / "Aula.mp4",
        settings.download_dir / "Curso (2)" / "Aula.mp4",
    ]
