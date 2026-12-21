"""Tests merging videos and documents in message order, and classifying them."""
import asyncio

import pytest

from app.services import media
from tests.fakes import FakeClient, msg

CHAT = [
    msg(1, "doc", name="Cronograma.pdf"),           # material before the first lesson
    msg(2, "video", caption="Aula 1"),
    msg(3, "doc", name="Slides aula 1.pptx", mime="application/octet-stream"),
    msg(4, "doc", name="Exercicios.zip", mime="application/zip"),
    msg(5, "doc", name="Aula 2.mkv", mime="application/octet-stream"),  # video sent as a file
    msg(6, "doc", name="x.webp", mime="image/webp", sticker=True),
    msg(7, "none"),
    msg(8, "video", caption="Aula 3"),
]


def collect(kind, reverse=True, offset_id=0):
    async def run():
        return [(m.id, k) async for m, k in media.iter_media(FakeClient(CHAT), None, kind, reverse, offset_id)]
    return asyncio.run(run())


@pytest.mark.parametrize("message, expected", [
    (msg(1, "doc", name="a.pdf"), "document"),
    (msg(1, "doc", name="a.mkv", mime="application/octet-stream"), "document"),  # numbered as material
    (msg(1, "doc", name="aula.mp3", mime="audio/mpeg"), "document"),
    (msg(1, "doc", sticker=True), None),
    (msg(1, "doc", mime="audio/ogg", voice=True), None),
    (msg(1, "doc", mime="video/mp4", gif=True), None),
    (msg(1, "none"), None),
])
def test_classify_document(message, expected):
    assert media.classify_document(message) == expected


@pytest.mark.parametrize("message, expected", [
    (msg(1, "doc", name="a.mkv", mime="application/octet-stream"), True),
    (msg(1, "doc", name="a", mime="video/x-msvideo"), True),
    (msg(1, "doc", name="a.pdf"), False),
])
def test_is_video_file(message, expected):
    assert media.is_video_file(message) == expected


def test_all_kinds_in_message_order():
    assert collect("all") == [(1, "document"), (2, "video"), (3, "document"), (4, "document"),
                              (5, "document"), (8, "video")]


def test_newest_first():
    assert [i for i, _ in collect("all", reverse=False)] == [8, 5, 4, 3, 2, 1]


def test_videos_walk_only_the_video_filter():
    client = FakeClient(CHAT)

    async def run():
        return [(m.id, k) async for m, k in media.iter_media(client, None, "video")]
    assert asyncio.run(run()) == [(2, "video"), (8, "video")]
    assert client.calls == ["InputMessagesFilterVideo"]  # never reads the documents


def test_documents_only():
    assert collect("document") == [(1, "document"), (3, "document"), (4, "document"), (5, "document")]


def test_message_in_both_filters_comes_once():
    both = msg(2, "video")

    class Overlap(FakeClient):
        async def iter_messages(self, entity, filter=None, **kw):
            yield both  # both filters return the same message

    async def run():
        return [(m.id, k) async for m, k in media.iter_media(Overlap([]), None, "all")]
    assert asyncio.run(run()) == [(2, "video")]  # the video filter wins


def test_pages_cover_everything_once():
    async def run(reverse):
        client, seen, offset = FakeClient(CHAT), [], 0
        while True:
            items, offset = await media.page(client, None, "all", reverse, offset, 2)
            seen += [m.id for m, _ in items]
            if offset is None:
                return seen
    assert asyncio.run(run(True)) == [1, 2, 3, 4, 5, 8]
    assert asyncio.run(run(False)) == [8, 5, 4, 3, 2, 1]


def test_counts_read_no_messages():
    client = FakeClient(CHAT)
    # Telegram's raw counts: the sticker (6) is in the document filter too
    assert asyncio.run(media.counts(client, None)) == {"video": 2, "document": 5}
    assert all(c.startswith("count:") for c in client.calls)
