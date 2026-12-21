"""Fake Telegram messages and client for the media/list tests (no network)."""
from datetime import datetime, timezone
from types import SimpleNamespace

from telethon import types

from app.services import media


def msg(msg_id, kind="video", name=None, mime=None, size=10, caption="", **flags):
    """A message as media.classify and videos.video_dict see it.

    kind: video (sent as video) | doc (sent as file) | none (no file).
    flags: sticker, voice, video_note, gif = True for those special types.
    """
    has_file = kind != "none"
    mime = mime or ("video/mp4" if kind == "video" else "application/pdf")
    file = SimpleNamespace(name=name, mime_type=mime, size=size, duration=60 if kind == "video" else None,
                           width=None, height=None) if has_file else None
    m = SimpleNamespace(
        id=msg_id, date=datetime(2026, 1, 1, tzinfo=timezone.utc), message=caption, grouped_id=None,
        file=file,
        # videos.original_file_name reads the name from this attribute, like Telethon does
        document=SimpleNamespace(attributes=[types.DocumentAttributeFilename(name)] if name else [])
        if has_file else None,
        video=has_file and kind == "video", sticker=False, voice=False, video_note=False, gif=False,
    )
    for k, v in flags.items():
        setattr(m, k, v)
    return m


class FakeClient:
    """iter_messages answers the video and document filters from one message list.

    The video filter returns messages sent as video; the document filter
    returns the rest that have a file, like Telegram's "Files" tab.
    """

    def __init__(self, messages):
        self.messages = messages
        self.calls = []

    def _pool(self, filter):
        if filter is media.VIDEO_FILTER:
            return [m for m in self.messages if m.video]
        return [m for m in self.messages if m.file and not m.video]

    async def get_messages(self, entity, limit=None, filter=None, **kwargs):
        """Only the limit=0 form media.counts uses: no messages, just .total."""
        assert limit == 0
        self.calls.append("count:" + type(filter).__name__)
        return SimpleNamespace(total=len(self._pool(filter)))

    async def iter_messages(self, entity, reverse=False, offset_id=0, filter=None, **kwargs):
        self.calls.append(type(filter).__name__)
        pool = self._pool(filter)
        pool = sorted(pool, key=lambda m: m.id, reverse=not reverse)
        if offset_id:  # exclusive, in the walking direction
            pool = [m for m in pool if (m.id > offset_id if reverse else m.id < offset_id)]
        for m in pool:
            yield m
