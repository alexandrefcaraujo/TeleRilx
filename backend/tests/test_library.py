"""Tests the "already downloaded?" logic: history, disk, neither."""
import pytest

from app.services.library import disk_index, find_on_disk, mark_downloaded
from app.services.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    yield s
    s.close()


@pytest.fixture
def folder(tmp_path):
    f = tmp_path / "Curso"
    f.mkdir()
    return f


def video(msg_id, caption="", file_name=None, size=100):
    return {"msg_id": msg_id, "caption": caption, "file_name": file_name, "mime": "video/mp4", "size": size}


def put(folder, name, size=100):
    (folder / name).write_bytes(b"0" * size)


def test_in_history(store, folder):
    store.record_download(-1, 1, "Curso", "Aula 1.mp4", "/outro/hd/Aula 1.mp4", 100, "done")
    videos = [video(1, "Aula 1")]
    mark_downloaded(store, -1, "Curso", folder, videos)  # nothing on disk: moved to another drive
    assert videos[0]["downloaded"] is True


def test_on_disk_only_is_recorded(store, folder):
    put(folder, "Aula 1.mp4")
    videos = [video(1, "Aula 1")]
    mark_downloaded(store, -1, "Curso", folder, videos)
    assert videos[0]["downloaded"] is True
    row = store.get_download(-1, 1)
    assert (row["status"], row["file_name"], row["path"]) == ("skipped", "Aula 1.mp4", str(folder / "Aula 1.mp4"))


def test_neither(store, folder):
    videos = [video(1, "Aula 1")]
    mark_downloaded(store, -1, "Curso", folder, videos)
    assert videos[0]["downloaded"] is False
    assert store.get_download(-1, 1) is None


def test_history_of_another_chat_does_not_count(store, folder):
    store.record_download(-2, 1, "Outro", "Aula 1.mp4", "/x/Aula 1.mp4", 100, "done")
    videos = [video(1, "Aula 1")]
    mark_downloaded(store, -1, "Curso", folder, videos)
    assert videos[0]["downloaded"] is False


@pytest.mark.parametrize("on_disk", ["Aula 1.mp4", "001 - Aula 1.mp4", "07 - Aula 1.mp4", "aula 1.MP4"])
def test_name_with_or_without_prefix(folder, on_disk):
    put(folder, on_disk)
    assert find_on_disk(disk_index(folder), video(1, "Aula 1")) == on_disk


def test_caption_that_starts_like_a_prefix(folder):
    put(folder, "01 - Introdução.mp4")  # downloaded without the prefix option
    assert find_on_disk(disk_index(folder), video(1, "01 - Introdução")) == "01 - Introdução.mp4"


def test_other_naming_strategy(folder):
    put(folder, "001 - aula01.mp4")  # downloaded with the file name strategy
    assert find_on_disk(disk_index(folder), video(1, "Aula 1 - legenda", file_name="aula01.mp4")) == "001 - aula01.mp4"


def test_size_must_match(folder):
    put(folder, "Aula 1.mp4", size=99)
    assert find_on_disk(disk_index(folder), video(1, "Aula 1")) is None


def test_unknown_size_is_not_trusted(folder):
    put(folder, "Aula 1.mp4")
    assert find_on_disk(disk_index(folder), video(1, "Aula 1", size=None)) is None


def test_part_file_does_not_count(folder):
    put(folder, "Aula 1.mp4.-1_1.part")
    assert find_on_disk(disk_index(folder), video(1, "Aula 1")) is None


def test_missing_folder(store, tmp_path):
    videos = [video(1, "Aula 1")]
    mark_downloaded(store, -1, "Curso", tmp_path / "nao-existe", videos)
    assert videos[0]["downloaded"] is False
