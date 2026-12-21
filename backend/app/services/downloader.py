"""Background download queue.

- N workers (MAX_PARALLEL in .env) consume an asyncio.Queue.
- Each file is downloaded as "<name>.<chat id>_<message id>.part" and renamed
  only when complete.
- If the .part already exists, it resumes where it stopped.
- If the final file already exists with the right size, it is skipped; with a
  different size it is another video, so the job fails instead of replacing it.
- The pending queue is saved to the database every few seconds and
  restored when the server starts (or right after login).
- Finished videos ("done" or "skipped") go to the download history.
"""
import asyncio
import itertools
import os
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path

from telethon import errors

from .. import telegram_client as tg
from .store import Store

# 512 KB chunks: Telegram requires aligned offsets and chunks that do not cross
# a 1 MB boundary, so offsets that are multiples of 512 KB satisfy both rules.
CHUNK = 512 * 1024
MAX_ATTEMPTS = 4

FINISHED = {"done", "skipped", "canceled", "error"}


class _Canceled(Exception):
    pass


@dataclass
class Job:
    id: int
    dialog_id: int
    dialog_title: str
    msg_id: int
    name: str
    path: Path
    size: int | None
    entity: object = field(default=None, repr=False)  # Telethon entity; None = resolve later
    downloaded: int = 0
    status: str = "queued"  # queued | downloading | done | skipped | canceled | error
    error: str | None = None
    speed: float = 0.0  # bytes/s
    kind: str = "video"  # video | document (kept in the history)

    @property
    def part_path(self) -> Path:
        """Temporary file. The ids tie it to one video: two videos may share the
        same final name, and resuming from the other's .part would corrupt the file."""
        return self.path.with_name(f"{self.path.name}.{self.dialog_id}_{self.msg_id}.part")

    def public(self) -> dict:
        return {
            "id": self.id, "dialog_id": self.dialog_id, "dialog_title": self.dialog_title, "msg_id": self.msg_id,
            "name": self.name, "path": str(self.path), "size": self.size,
            "downloaded": self.downloaded, "status": self.status, "kind": self.kind,
            "error": self.error, "speed": round(self.speed),
        }


class DownloadManager:
    def __init__(self) -> None:
        self.jobs: dict[int, Job] = {}
        self._queue: asyncio.Queue[Job] = asyncio.Queue()
        self._ids = itertools.count(1)
        self._cancel: set[int] = set()
        self._workers: list[asyncio.Task] = []
        self.store: Store | None = None
        self._restored = False
        self._last_saved: list[dict] | None = None

    # ---------- lifecycle ----------
    def start(self, workers: int, store: Store | None = None) -> None:
        self.store = store
        self._workers = [asyncio.create_task(self._worker()) for _ in range(workers)]
        if store:
            self._workers.append(asyncio.create_task(self._autosave()))

    async def stop(self) -> None:
        for w in self._workers:
            w.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)
        self.save()  # make sure the final state is on disk

    # ---------- persistence ----------
    def save(self) -> None:
        """Save only what is still pending: queued, downloading or failed."""
        if not self.store or not self._restored:
            return  # never overwrite the saved queue before restoring it
        pending = [
            {"dialog_id": j.dialog_id, "dialog_title": j.dialog_title, "msg_id": j.msg_id,
             "name": j.name, "path": str(j.path), "size": j.size,
             "status": "error" if j.status == "error" else "queued", "error": j.error, "kind": j.kind}
            for j in self.jobs.values() if j.status in ("queued", "downloading", "error")
        ]
        if pending == self._last_saved:
            return  # nothing changed since the last save
        self.store.save_queue(pending)  # one transaction: never leaves half a queue
        self._last_saved = pending

    def restore(self) -> int:
        """Reload the saved queue. Runs once (at a logged-in startup or after login)."""
        if self._restored:
            return 0
        self._restored = True
        if not self.store:
            return 0
        saved = self.store.load_queue()
        active = {str(j.path) for j in self.jobs.values()}
        n = 0
        for it in saved:
            if it["path"] in active:
                continue
            job = Job(next(self._ids), it["dialog_id"], it["dialog_title"], it["msg_id"],
                      it["name"], Path(it["path"]), it["size"],
                      status=it.get("status", "queued"), error=it.get("error"),
                      kind=it.get("kind") or "video")
            self.jobs[job.id] = job
            if job.status == "queued":
                self._queue.put_nowait(job)
            n += 1
        return n

    async def _autosave(self) -> None:
        while True:
            await asyncio.sleep(3)
            try:
                self.save()
            except (OSError, sqlite3.Error):
                pass  # disk full, database busy: try again next cycle

    # ---------- operations ----------
    def add(self, dialog_id: int, entity, dialog_title: str, folder: Path, items: list[dict]) -> list[int]:
        """items: [{msg_id, name, size, kind?}]. Skips what is already queued/downloading."""
        active = {str(j.path) for j in self.jobs.values() if j.status in ("queued", "downloading")}
        new_ids = []
        for it in items:
            path = folder / it["name"]
            if str(path) in active:
                continue
            job = Job(next(self._ids), dialog_id, dialog_title, it["msg_id"], it["name"], path, it["size"], entity,
                      kind=it.get("kind", "video"))
            self.jobs[job.id] = job
            self._queue.put_nowait(job)
            new_ids.append(job.id)
        return new_ids

    def cancel(self, job_id: int) -> None:
        job = self.jobs.get(job_id)
        if not job or job.status in FINISHED:
            return
        if job.status == "queued":
            job.status = "canceled"  # the worker skips it when it comes off the queue
        else:
            self._cancel.add(job_id)  # the worker checks this between chunks

    def cancel_all(self) -> None:
        for job_id in list(self.jobs):
            self.cancel(job_id)

    def retry(self) -> int:
        """Requeue failed or canceled jobs."""
        n = 0
        for job in self.jobs.values():
            if job.status in ("error", "canceled"):
                job.status, job.error, job.speed = "queued", None, 0.0
                self._queue.put_nowait(job)
                n += 1
        return n

    def clear_finished(self) -> None:
        self.jobs = {k: j for k, j in self.jobs.items() if j.status not in ("done", "skipped", "canceled")}

    def snapshot(self) -> dict:
        jobs = [j.public() for j in self.jobs.values()]
        counts: dict[str, int] = {}
        for j in jobs:
            counts[j["status"]] = counts.get(j["status"], 0) + 1
        total = sum(j["size"] or 0 for j in jobs)
        done = sum(j["downloaded"] for j in jobs)
        return {
            "jobs": jobs,
            "summary": {"counts": counts, "total_bytes": total, "done_bytes": done,
                        "speed": sum(j["speed"] for j in jobs if j["status"] == "downloading")},
        }

    # ---------- worker ----------
    async def _worker(self) -> None:
        while True:
            job = await self._queue.get()
            try:
                if job.status == "queued":
                    await self._run(job)
                    self._record(job)  # only once per run: a repeated queue entry skips this block
            except _Canceled:
                job.status = "canceled"
            except Exception as exc:  # any final failure becomes an error status
                job.status, job.error = "error", f"{type(exc).__name__}: {exc}"
            finally:
                job.speed = 0.0
                self._cancel.discard(job.id)
                self._queue.task_done()

    def _record(self, job: Job) -> None:
        """Add a finished job to the download history."""
        if not self.store or job.status not in ("done", "skipped"):
            return
        try:
            self.store.record_download(job.dialog_id, job.msg_id, job.dialog_title, job.name,
                                       str(job.path), job.size, job.status, job.kind)
        except sqlite3.Error as exc:
            # The file itself is fine: say so without turning the job into an error
            job.error = f"não foi salvo no histórico ({type(exc).__name__})"

    async def _run(self, job: Job) -> None:
        final = job.path
        part = job.part_path
        final.parent.mkdir(parents=True, exist_ok=True)

        # Already downloaded with the right size? Skip.
        if final.exists() and (job.size is None or final.stat().st_size == job.size):
            job.status, job.downloaded = "skipped", final.stat().st_size
            return
        self._check_free(final)  # fail now rather than after downloading everything

        job.status = "downloading"
        attempt = 1  # counts real failures only, not the waits Telegram asks for
        while True:  # leaves only by finishing the download or by raising
            try:
                await self._download(job, part)
                break
            except (_Canceled, asyncio.CancelledError):
                raise
            except errors.FloodWaitError as e:
                # Telegram asked us to wait: wait and try again
                job.error = f"Telegram pediu espera de {e.seconds}s"
                await self._wait(job, e.seconds + 1)
            except Exception as e:
                if attempt == MAX_ATTEMPTS:
                    raise
                job.error = f"tentativa {attempt} falhou ({type(e).__name__}), tentando de novo"
                await self._wait(job, 2 ** attempt)  # growing backoff: 2, 4, 8 s
                attempt += 1

        if job.size is not None and part.stat().st_size != job.size:
            raise IOError(f"tamanho final {part.stat().st_size} ≠ esperado {job.size}")
        self._check_free(final)  # it may have appeared during the download
        os.replace(part, final)  # atomic rename
        job.status, job.error, job.downloaded = "done", None, final.stat().st_size

    @staticmethod
    def _check_free(final: Path) -> None:
        """os.replace overwrites silently: never let it destroy a finished file."""
        if final.exists():
            raise FileExistsError("já existe outro arquivo com este nome; renomeie-o ou mova-o e tente de novo")

    async def _wait(self, job: Job, seconds: int) -> None:
        """Sleep in 1 s steps so a cancel takes effect during long waits."""
        job.speed = 0.0
        for _ in range(seconds):
            if job.id in self._cancel:
                raise _Canceled
            await asyncio.sleep(1)
        if job.id in self._cancel:
            raise _Canceled

    async def _download(self, job: Job, part: Path) -> None:
        # Re-fetch the message on every attempt: Telegram's "file reference"
        # expires after a few hours, and a fresh message carries a valid one.
        if job.entity is None:  # job restored from disk
            job.entity = await tg.resolve_entity(job.dialog_id)
        msg = await tg.client.get_messages(job.entity, ids=job.msg_id)
        if msg is None or msg.document is None:
            raise LookupError("mensagem apagada ou sem vídeo")

        # Resume: keep the .part up to the last complete chunk
        offset = part.stat().st_size if part.exists() else 0
        offset -= offset % CHUNK

        with open(part, "r+b" if part.exists() else "wb") as fh:
            fh.truncate(offset)
            fh.seek(offset)
            job.downloaded = offset
            win_t, win_b = time.monotonic(), offset  # window used to compute speed

            async for chunk in tg.client.iter_download(
                msg.document, offset=offset, request_size=CHUNK, file_size=job.size
            ):
                if job.id in self._cancel:
                    raise _Canceled  # the .part stays so it can resume later
                fh.write(chunk)
                job.downloaded += len(chunk)
                now = time.monotonic()
                if now - win_t >= 1:
                    job.speed = (job.downloaded - win_b) / (now - win_t)
                    win_t, win_b = now, job.downloaded


manager = DownloadManager()
