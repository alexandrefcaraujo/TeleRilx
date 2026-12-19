"""Tests the download queue against a fake Telegram client (no network)."""
import asyncio
from types import SimpleNamespace

from app import telegram_client as tg
from app.services import downloader
from app.services.downloader import CHUNK, DownloadManager

SIZE = CHUNK * 5 + 1234  # 5 full chunks + a partial one


def payload(n):
    return bytes((i * 7) % 251 for i in range(n))


DATA = payload(SIZE)
_real_sleep = asyncio.sleep


class FakeClient:
    """Mimics get_messages and iter_download; records the requested offsets."""

    def __init__(self, fail_times=0, delay=0.0):
        self.offsets, self.fail_times, self.delay = [], fail_times, delay

    async def get_messages(self, entity, ids):
        return SimpleNamespace(document=object())

    async def iter_download(self, doc, offset, request_size, file_size):
        self.offsets.append(offset)
        if self.fail_times:
            self.fail_times -= 1
            raise ConnectionError("rede caiu")
        for start in range(offset, file_size, request_size):
            await _real_sleep(self.delay)  # real sleep: asyncio.sleep is patched in the tests
            yield DATA[start:start + request_size]


def run(manager, jobs_items, tmp_path, fake, monkeypatch, until=None):
    monkeypatch.setattr(tg, "client", fake)
    monkeypatch.setattr(downloader.asyncio, "sleep", _fast_sleep)

    async def main():
        manager.start(2)
        ids = manager.add(-100, object(), "Canal", tmp_path, jobs_items)
        if until:
            await until(manager, ids)
        await manager._queue.join()
        await manager.stop()
        return ids

    return asyncio.run(main())


async def _fast_sleep(sec):  # do not really wait between retries
    await _real_sleep(0)


def test_full_download(tmp_path, monkeypatch):
    m = DownloadManager()
    ids = run(m, [{"msg_id": 1, "name": "a.mp4", "size": SIZE}], tmp_path, FakeClient(), monkeypatch)
    job = m.jobs[ids[0]]
    assert job.status == "done"
    assert (tmp_path / "a.mp4").read_bytes() == DATA
    assert not (tmp_path / "a.mp4.part").exists()


def test_skip_existing(tmp_path, monkeypatch):
    (tmp_path / "a.mp4").write_bytes(DATA)
    m = DownloadManager()
    fake = FakeClient()
    ids = run(m, [{"msg_id": 1, "name": "a.mp4", "size": SIZE}], tmp_path, fake, monkeypatch)
    assert m.jobs[ids[0]].status == "skipped"
    assert fake.offsets == []  # never touched Telegram


def test_resume_part_aligned(tmp_path, monkeypatch):
    # .part with 2.5 chunks: must roll back to 2 chunks and continue from there
    (tmp_path / "a.mp4.part").write_bytes(DATA[: CHUNK * 2 + 1000])
    m = DownloadManager()
    fake = FakeClient()
    run(m, [{"msg_id": 1, "name": "a.mp4", "size": SIZE}], tmp_path, fake, monkeypatch)
    assert fake.offsets == [CHUNK * 2]
    assert (tmp_path / "a.mp4").read_bytes() == DATA


def test_retry_after_error(tmp_path, monkeypatch):
    m = DownloadManager()
    fake = FakeClient(fail_times=2)
    ids = run(m, [{"msg_id": 1, "name": "a.mp4", "size": SIZE}], tmp_path, fake, monkeypatch)
    assert m.jobs[ids[0]].status == "done"
    assert len(fake.offsets) == 3


def test_gives_up_after_max_attempts(tmp_path, monkeypatch):
    m = DownloadManager()
    ids = run(m, [{"msg_id": 1, "name": "a.mp4", "size": SIZE}], tmp_path, FakeClient(fail_times=99), monkeypatch)
    assert m.jobs[ids[0]].status == "error"


def test_cancel_keeps_part(tmp_path, monkeypatch):
    async def cancel_soon(manager, ids):
        while manager.jobs[ids[0]].downloaded < CHUNK * 2:
            await _real_sleep(0.001)
        manager.cancel(ids[0])

    m = DownloadManager()
    ids = run(m, [{"msg_id": 1, "name": "a.mp4", "size": SIZE}], tmp_path, FakeClient(delay=0.002),
              monkeypatch, until=cancel_soon)
    assert m.jobs[ids[0]].status == "canceled"
    assert (tmp_path / "a.mp4.part").exists()
    assert not (tmp_path / "a.mp4").exists()


def test_duplicate_enqueue_ignored(tmp_path, monkeypatch):
    m = DownloadManager()
    item = {"msg_id": 1, "name": "a.mp4", "size": SIZE}

    async def add_again(manager, ids):
        assert manager.add(-100, object(), "Canal", tmp_path, [item]) == []

    run(m, [item], tmp_path, FakeClient(delay=0.001), monkeypatch, until=add_again)


def test_queue_persists_and_restores(tmp_path, monkeypatch):
    """Stop the server midway; the next process reads queue.json and finishes."""
    monkeypatch.setattr(downloader.asyncio, "sleep", _fast_sleep)
    queue_file = tmp_path / "queue.json"
    items = [{"msg_id": i, "name": f"{i}.mp4", "size": SIZE} for i in (1, 2, 3)]

    async def first_run():
        monkeypatch.setattr(tg, "client", FakeClient(delay=0.003))
        m = DownloadManager()
        m.start(1, queue_file)
        m.restore()  # nothing saved yet
        m.add(-100, object(), "Canal", tmp_path, items)
        while m.jobs[1].downloaded < CHUNK * 2:  # stop in the middle of the first one
            await _real_sleep(0.001)
        await m.stop()

    asyncio.run(first_run())
    saved = __import__("json").loads(queue_file.read_text(encoding="utf-8"))
    assert [it["msg_id"] for it in saved] == [1, 2, 3]
    assert (tmp_path / "1.mp4.part").exists()

    async def second_run():
        fake = FakeClient()
        monkeypatch.setattr(tg, "client", fake)

        async def fake_resolve(dialog_id):  # restored job has no entity
            assert dialog_id == -100
            return object()
        monkeypatch.setattr(tg, "resolve_entity", fake_resolve)

        m = DownloadManager()
        m.start(2, queue_file)
        assert m.restore() == 3
        await m._queue.join()
        await m.stop()
        return m, fake

    m, fake = asyncio.run(second_run())
    assert all(j.status == "done" for j in m.jobs.values())
    assert CHUNK * 2 in fake.offsets  # the 1st one resumed from its .part
    assert queue_file.read_text(encoding="utf-8").strip() == "[]"
    for i in (1, 2, 3):
        assert (tmp_path / f"{i}.mp4").read_bytes() == DATA
