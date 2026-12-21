"""SQLite storage at data/telerilx.db (standard library sqlite3, no ORM).

Tables:
  downloads  history of finished files, one row per (dialog_id, msg_id). It lets
             the app know a file was already downloaded even after it was
             renamed or moved to another folder/drive. kind = video | document.
  queue      pending jobs (queued or failed), restored when the server starts.
  folders    which chat owns each download folder (see services/folders.py).

The schema version lives in PRAGMA user_version. Each step in _MIGRATIONS takes
the database from version N to N+1, inside a single transaction.

Before this database existed, the queue and the folder owners were saved as
data/queue.json and data/folders.json. The first migration imports them and
renames them to *.migrated; after that they are never read again.
"""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

_SCHEMA_V1 = (
    """CREATE TABLE downloads (
        dialog_id    INTEGER NOT NULL,
        msg_id       INTEGER NOT NULL,
        dialog_title TEXT    NOT NULL,
        file_name    TEXT    NOT NULL,
        path         TEXT    NOT NULL,
        size         INTEGER,
        status       TEXT    NOT NULL CHECK (status IN ('done', 'skipped')),
        completed_at TEXT    NOT NULL,
        PRIMARY KEY (dialog_id, msg_id)
    )""",
    """CREATE TABLE queue (
        position     INTEGER PRIMARY KEY,
        dialog_id    INTEGER NOT NULL,
        dialog_title TEXT    NOT NULL,
        msg_id       INTEGER NOT NULL,
        name         TEXT    NOT NULL,
        path         TEXT    NOT NULL UNIQUE,
        size         INTEGER,
        status       TEXT    NOT NULL CHECK (status IN ('queued', 'error')),
        error        TEXT
    )""",
    """CREATE TABLE folders (
        name_key  TEXT    PRIMARY KEY,
        dialog_id INTEGER NOT NULL
    )""",
)

# v2: the kind of file (video | document), so the list can count downloaded
# videos and documents apart without reading the whole chat. Rows from v1 can
# only be videos: documents did not exist yet.
_SCHEMA_V2 = tuple(
    f"ALTER TABLE {table} ADD COLUMN kind TEXT NOT NULL DEFAULT 'video' "
    "CHECK (kind IN ('video', 'document'))"
    for table in ("downloads", "queue")
)

_QUEUE_COLS = ("dialog_id", "dialog_title", "msg_id", "name", "path", "size", "status", "error", "kind")
_DOWNLOAD_COLS = ("dialog_id", "msg_id", "dialog_title", "file_name", "path", "size", "status", "kind",
                  "completed_at")


# ON CONFLICT only skips a repeated path. (INSERT OR IGNORE would also silently
# drop rows that break the CHECK on status.)
def _insert_queue(cols: tuple[str, ...]) -> str:
    return (f"INSERT INTO queue ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) "
            "ON CONFLICT (path) DO NOTHING")


_V1_QUEUE_COLS = _QUEUE_COLS[:-1]  # the queue before "kind" (v2)
_INSERT_QUEUE = _insert_queue(_QUEUE_COLS)
_INSERT_QUEUE_V1 = _insert_queue(_V1_QUEUE_COLS)  # used by the v1 import, before the column exists


def _read_json(path: Path):
    """Content of a legacy JSON file, or None if missing or corrupted."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path
        # isolation_level=None: no implicit transactions. _tx() opens them
        # explicitly, which also makes the CREATE TABLEs of a migration atomic.
        self.con = sqlite3.connect(path, isolation_level=None)
        self.con.row_factory = sqlite3.Row
        # WAL: a crash in the middle of a write never corrupts the database
        self.con.execute("PRAGMA journal_mode=WAL")
        self._migrate()

    def close(self) -> None:
        self.con.close()

    @contextmanager
    def _tx(self):
        self.con.execute("BEGIN IMMEDIATE")
        try:
            yield self.con
        except BaseException:
            self.con.execute("ROLLBACK")
            raise
        self.con.execute("COMMIT")

    # ---------- schema ----------
    @property
    def version(self) -> int:
        return self.con.execute("PRAGMA user_version").fetchone()[0]

    def _migrate(self) -> None:
        migrations = [self._to_v1, self._to_v2]  # index N migrates from version N to N+1
        while (version := self.version) < len(migrations):
            with self._tx() as con:
                after = migrations[version](con)  # optional follow-up callable
                con.execute(f"PRAGMA user_version = {version + 1}")
            if after:
                after()  # runs only once the step is committed

    def _to_v1(self, con: sqlite3.Connection):
        for sql in _SCHEMA_V1:
            con.execute(sql)

        # Import the JSON files used before the database
        data_dir = self.path.parent
        legacy = [data_dir / "queue.json", data_dir / "folders.json"]
        queue = _read_json(legacy[0])
        if isinstance(queue, list):
            for it in queue:
                row = {**{c: None for c in _V1_QUEUE_COLS}, "status": "queued", **it}
                if row["status"] != "error":
                    row["status"] = "queued"
                # v1 columns only: "kind" arrives in v2 (and defaults to video)
                con.execute(_INSERT_QUEUE_V1, [row[c] for c in _V1_QUEUE_COLS])
        folders = _read_json(legacy[1])
        if isinstance(folders, dict):
            con.executemany("INSERT OR IGNORE INTO folders VALUES (?, ?)", folders.items())

        def rename_legacy() -> None:
            # Kept as *.migrated (not deleted) in case anything needs checking
            for p in legacy:
                if p.exists():
                    os.replace(p, p.with_name(p.name + ".migrated"))
        return rename_legacy

    def _to_v2(self, con: sqlite3.Connection):
        for sql in _SCHEMA_V2:
            con.execute(sql)

    # ---------- history ----------
    def record_download(self, dialog_id: int, msg_id: int, dialog_title: str, file_name: str,
                        path: str, size: int | None, status: str, kind: str = "video") -> None:
        """Add a finished file; if it was there already, keep the latest path and date."""
        self.record_downloads([(dialog_id, msg_id, dialog_title, file_name, path, size, status, kind)])

    def record_downloads(self, rows: list[tuple]) -> None:
        """Same as record_download for many files, in one transaction.

        rows: (dialog_id, msg_id, dialog_title, file_name, path, size, status, kind)
        """
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._tx() as con:
            con.executemany(
                f"""INSERT INTO downloads ({', '.join(_DOWNLOAD_COLS)}) VALUES ({', '.join('?' * len(_DOWNLOAD_COLS))})
                   ON CONFLICT (dialog_id, msg_id) DO UPDATE SET
                     dialog_title = excluded.dialog_title, file_name = excluded.file_name,
                     path = excluded.path, size = excluded.size, status = excluded.status,
                     kind = excluded.kind, completed_at = excluded.completed_at""",
                [(*row, now) for row in rows],
            )

    def get_download(self, dialog_id: int, msg_id: int) -> dict | None:
        row = self.con.execute(
            "SELECT * FROM downloads WHERE dialog_id = ? AND msg_id = ?", (dialog_id, msg_id)
        ).fetchone()
        return dict(row) if row else None

    def downloaded_ids(self, dialog_id: int) -> set[int]:
        """Message ids of this chat that are in the history."""
        rows = self.con.execute("SELECT msg_id FROM downloads WHERE dialog_id = ?", (dialog_id,))
        return {r[0] for r in rows}

    def downloaded_count(self, dialog_id: int, kind: str = "all") -> int:
        """How many files of this chat are in the history; kind = video | document | all."""
        sql, args = "SELECT COUNT(*) FROM downloads WHERE dialog_id = ?", [dialog_id]
        if kind != "all":
            sql, args = sql + " AND kind = ?", args + [kind]
        return self.con.execute(sql, args).fetchone()[0]

    # ---------- queue ----------
    def save_queue(self, jobs: list[dict]) -> None:
        """Replace the saved queue with this list (same keys as _QUEUE_COLS), in order."""
        with self._tx() as con:
            con.execute("DELETE FROM queue")
            con.executemany(
                _INSERT_QUEUE,
                ([j[c] for c in _QUEUE_COLS] for j in jobs),
            )

    def load_queue(self) -> list[dict]:
        rows = self.con.execute(f"SELECT {', '.join(_QUEUE_COLS)} FROM queue ORDER BY position")
        return [dict(r) for r in rows]

    # ---------- folders ----------
    def folder_owners(self) -> dict[str, int]:
        return {r[0]: r[1] for r in self.con.execute("SELECT name_key, dialog_id FROM folders")}

    def claim_folder(self, name_key: str, dialog_id: int) -> None:
        with self._tx() as con:
            con.execute("INSERT OR IGNORE INTO folders VALUES (?, ?)", (name_key, dialog_id))
