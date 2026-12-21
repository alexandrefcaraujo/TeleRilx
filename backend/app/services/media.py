"""Videos and documents of a chat, merged in message order.

Telegram has no single filter for "videos and documents", so two filtered
searches are walked side by side and merged by message id. That never reads
the chat's text messages.

The kind comes from the filter that found the message:
  video     found by the video filter (sent as a video, the "Media" tab). The
            "Vídeos" list only walks this filter, so it stays as fast as it
            always was and video numbers never depend on documents.
  document  found by the document filter (the "Files" tab): PDF, ZIP, RAR,
            audio... and also videos sent as generic files (.mkv/.avi without
            the video attribute), which is_video_file() tells apart for the UI.
Stickers, voice messages, round videos, GIFs and messages without a file are
left out.
"""
from telethon import types

from . import naming

VIDEO_FILTER = types.InputMessagesFilterVideo()
DOC_FILTER = types.InputMessagesFilterDocument()
KINDS = ("video", "document", "all")


def has_file(msg) -> bool:
    return msg.file is not None and msg.document is not None


def classify_document(msg) -> str | None:
    """'document' for a message found by the document filter, None to leave it out."""
    if not has_file(msg):
        return None
    if msg.sticker or msg.voice or msg.video_note or msg.gif:
        return None
    return "document"


def is_video_file(msg) -> bool:
    """A document that is really a video (by mime type or extension)."""
    f = msg.file
    if f is None:
        return False
    return (f.mime_type or "").startswith("video/") or naming.split_ext(f.name or "")[1] in naming.VIDEO_EXTS


def _walk(client, entity, flt, reverse: bool, offset_id: int):
    # wait_time=0: without a limit Telethon would sleep 1 s between every block of
    # 100 messages (minutes on a big channel). A FLOOD_WAIT from Telegram is still
    # honored: Telethon sleeps through waits of up to 60 s by itself.
    return client.iter_messages(entity, reverse=reverse, offset_id=offset_id, filter=flt, wait_time=0)


async def iter_media(client, entity, kind: str, reverse: bool = True, offset_id: int = 0):
    """Yield (message, kind) of the chosen kind, oldest first if reverse else newest first."""
    streams = []  # (async iterator, kind it yields)
    if kind in ("video", "all"):
        streams.append((_walk(client, entity, VIDEO_FILTER, reverse, offset_id), "video"))
    if kind in ("document", "all"):
        streams.append((_walk(client, entity, DOC_FILTER, reverse, offset_id), "document"))

    heads = [await anext(s, None) for s, _ in streams]
    seen = set()  # a message matching both filters comes out once, as a video
    pick = min if reverse else max
    while any(h is not None for h in heads):
        # Ties go to the first stream (videos), since min/max keep the first best
        i = pick((i for i, h in enumerate(heads) if h is not None), key=lambda i: heads[i].id)
        msg, source = heads[i], streams[i][1]
        heads[i] = await anext(streams[i][0], None)
        if msg.id in seen:
            continue
        seen.add(msg.id)
        k = ("video" if has_file(msg) else None) if source == "video" else classify_document(msg)
        if k:
            yield msg, k


async def page(client, entity, kind: str, reverse: bool, offset_id: int, limit: int):
    """One page: (list of (message, kind), next offset_id or None at the end)."""
    out = []
    async for item in iter_media(client, entity, kind, reverse, offset_id):
        out.append(item)
        if len(out) == limit:
            return out, item[0].id
    return out, None


async def counts(client, entity) -> dict[str, int]:
    """How many videos and documents the chat has: one cheap request per filter.

    Telegram's own counts, so they also include the few files this module
    leaves out (stickers or GIFs sent as files, for example).
    """
    out = {}
    for kind, flt in (("video", VIDEO_FILTER), ("document", DOC_FILTER)):
        # limit=0 fetches no message, only the total
        out[kind] = (await client.get_messages(entity, limit=0, filter=flt)).total
    return out
