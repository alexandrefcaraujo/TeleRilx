"""Tests the SQLite store: schema, history, queue and the import of the old JSON files."""
import json
import sqlite3

import pytest

from app.services.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "telerilx.db")
    yield s
    s.close()


def job(msg_id, **kw):
    return {"dialog_id": -100, "dialog_title": "Canal", "msg_id": msg_id, "name": f"{msg_id}.mp4",
            "path": f"/d/{msg_id}.mp4", "size": 10, "status": "queued", "error": None, "kind": "video", **kw}


def test_schema_created_with_version(store):
    assert store.version == 2
    tables = {r[0] for r in store.con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"downloads", "queue", "folders"} <= tables


def test_reopen_keeps_data_and_version(tmp_path):
    s = Store(tmp_path / "t.db")
    s.record_download(-100, 1, "Canal", "a.mp4", "/d/a.mp4", 10, "done")
    s.close()
    s = Store(tmp_path / "t.db")
    assert s.version == 2
    assert s.downloaded_ids(-100) == {1}


def test_record_and_get_download(store):
    store.record_download(-100, 7, "Canal", "Aula.mp4", "/d/Aula.mp4", 123, "done")
    row = store.get_download(-100, 7)
    assert {k: row[k] for k in ("dialog_id", "msg_id", "dialog_title", "file_name", "path", "size", "status")} == {
        "dialog_id": -100, "msg_id": 7, "dialog_title": "Canal", "file_name": "Aula.mp4",
        "path": "/d/Aula.mp4", "size": 123, "status": "done"}
    assert row["completed_at"].endswith("+00:00")
    assert store.get_download(-100, 8) is None
    assert store.get_download(-200, 7) is None  # same message id, other chat


def test_record_again_updates_the_row(store):
    store.record_download(-100, 7, "Canal", "Aula.mp4", "/d/Aula.mp4", 123, "skipped")
    store.record_download(-100, 7, "Canal", "Aula.mp4", "/hd/Aula.mp4", 123, "done")
    assert store.get_download(-100, 7)["path"] == "/hd/Aula.mp4"
    assert store.con.execute("SELECT COUNT(*) FROM downloads").fetchone()[0] == 1


def test_invalid_status_rejected(store):
    with pytest.raises(sqlite3.IntegrityError):
        store.record_download(-100, 7, "Canal", "a.mp4", "/d/a.mp4", 1, "error")


def test_queue_save_replaces_and_keeps_order(store):
    store.save_queue([job(3), job(1), job(2, status="error", error="falhou")])
    assert [j["msg_id"] for j in store.load_queue()] == [3, 1, 2]
    assert store.load_queue()[2] == job(2, status="error", error="falhou")
    store.save_queue([job(1)])
    assert store.load_queue() == [job(1)]


def test_failed_save_keeps_previous_queue(store):
    store.save_queue([job(1)])
    with pytest.raises(sqlite3.IntegrityError):
        store.save_queue([job(2, status="weird")])
    assert store.load_queue() == [job(1)]


def test_imports_legacy_json_once(tmp_path):
    (tmp_path / "queue.json").write_text(json.dumps([
        job(1), job(2, status="error", error="falhou"), job(3, status="downloading")
    ]), encoding="utf-8")
    (tmp_path / "folders.json").write_text(json.dumps({"curso": -100, "curso (2)": -200}), encoding="utf-8")

    s = Store(tmp_path / "telerilx.db")
    queue = s.load_queue()
    assert [j["msg_id"] for j in queue] == [1, 2, 3]
    assert [j["status"] for j in queue] == ["queued", "error", "queued"]
    assert s.folder_owners() == {"curso": -100, "curso (2)": -200}
    assert not (tmp_path / "queue.json").exists()
    assert (tmp_path / "queue.json.migrated").exists()
    assert (tmp_path / "folders.json.migrated").exists()
    s.close()

    # A queue.json that shows up later is no longer read
    (tmp_path / "queue.json").write_text(json.dumps([job(9)]), encoding="utf-8")
    s = Store(tmp_path / "telerilx.db")
    assert [j["msg_id"] for j in s.load_queue()] == [1, 2, 3]
    assert (tmp_path / "queue.json").exists()


def test_corrupted_legacy_json_is_ignored(tmp_path):
    (tmp_path / "queue.json").write_text("[{half", encoding="utf-8")
    s = Store(tmp_path / "telerilx.db")
    assert s.version == 2
    assert s.load_queue() == []


def test_failed_migration_changes_nothing(tmp_path, monkeypatch):
    (tmp_path / "queue.json").write_text(json.dumps([job(1)]), encoding="utf-8")
    monkeypatch.setattr("app.services.store._INSERT_QUEUE_V1", "INSERT INTO no_such_table VALUES (?)")
    with pytest.raises(sqlite3.OperationalError):
        Store(tmp_path / "telerilx.db")
    monkeypatch.undo()
    con = sqlite3.connect(tmp_path / "telerilx.db")
    assert con.execute("PRAGMA user_version").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'").fetchone()[0] == 0
    con.close()
    assert (tmp_path / "queue.json").exists()  # kept for the next try
    s = Store(tmp_path / "telerilx.db")  # the next start migrates normally
    assert [j["msg_id"] for j in s.load_queue()] == [1]


def test_v1_database_gets_kind_video(tmp_path):
    """A database from before documents: its rows become videos, which they are."""
    db = tmp_path / "telerilx.db"
    con = sqlite3.connect(db, isolation_level=None)
    for sql in __import__("app.services.store", fromlist=["_SCHEMA_V1"])._SCHEMA_V1:
        con.execute(sql)
    con.execute("INSERT INTO downloads VALUES (-100, 1, 'Canal', 'a.mp4', '/d/a.mp4', 10, 'done', 'x')")
    con.execute("INSERT INTO queue (dialog_id, dialog_title, msg_id, name, path, size, status) "
                "VALUES (-100, 'Canal', 2, 'b.mp4', '/d/b.mp4', 10, 'queued')")
    con.execute("PRAGMA user_version = 1")
    con.close()
    s = Store(db)
    assert s.version == 2
    assert s.get_download(-100, 1)["kind"] == "video"
    assert [j["kind"] for j in s.load_queue()] == ["video"]
    s.close()


def test_downloaded_count_by_kind(store):
    store.record_download(-100, 1, "Canal", "a.mp4", "/d/a.mp4", 10, "done")
    store.record_download(-100, 2, "Canal", "b.pdf", "/d/b.pdf", 10, "done", "document")
    store.record_download(-200, 3, "Outro", "c.pdf", "/d/c.pdf", 10, "done", "document")
    assert [store.downloaded_count(-100, k) for k in ("video", "document", "all")] == [1, 1, 2]


def test_invalid_kind_rejected(store):
    with pytest.raises(sqlite3.IntegrityError):
        store.record_download(-100, 7, "Canal", "a.mp4", "/d/a.mp4", 1, "done", "photo")


def test_folder_claims(store):
    store.claim_folder("curso", -100)
    store.claim_folder("curso", -200)  # already owned: unchanged
    assert store.folder_owners() == {"curso": -100}
