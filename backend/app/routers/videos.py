"""Paginated list of the videos and documents in a group/channel."""
from fastapi import APIRouter, Depends, HTTPException
from telethon import types, utils

from .. import telegram_client as tg
from ..deps import require_auth
from ..config import settings
from ..services import library, media, naming
from ..services.downloader import manager
from ..services.folders import peek_folder

router = APIRouter(prefix="/api", tags=["videos"], dependencies=[Depends(require_auth)])

async def resolve_entity(dialog_id: int):
    """Route-friendly version: turns "not found" into HTTP 404."""
    try:
        return await tg.resolve_entity(dialog_id)
    except LookupError as e:
        raise HTTPException(404, str(e))


def original_file_name(msg) -> str | None:
    """File name at upload time (not every video has one)."""
    doc = msg.document
    if not doc:
        return None
    for attr in doc.attributes:
        if isinstance(attr, types.DocumentAttributeFilename):
            return attr.file_name
    return None


def video_dict(msg, kind: str = "video") -> dict:
    """What the list and the downloader need from a message (video or document)."""
    f = msg.file  # Telethon shortcut with size, duration, mime_type etc.
    return {
        "msg_id": msg.id,
        "kind": kind,
        # A video sent as a generic file (.mkv/.avi): listed and numbered as a document
        "video_file": kind == "document" and media.is_video_file(msg),
        "date": msg.date.isoformat(),
        "file_name": original_file_name(msg),
        "caption": msg.message or "",
        "size": f.size,
        "duration": f.duration if kind == "video" else None,  # seconds; documents have none
        "width": f.width,
        "height": f.height,
        "mime": f.mime_type,
        # Videos sent together as an "album" share the same grouped_id
        "grouped_id": msg.grouped_id,
    }


@router.get("/dialogs/{dialog_id}/videos")
async def list_videos(
    dialog_id: int, offset_id: int = 0, limit: int = 100, order: str = "asc", strategy: str = "auto",
    kind: str = "video",
) -> dict:
    """Videos and/or documents in the chat.

    kind=video | document | all (see services/media.py)
    order=asc  -> oldest first (usually the lesson order)
    order=desc -> newest first
    Pagination: pass the previous response's next_offset as offset_id.
    strategy: naming rule (auto | caption | file), see services/naming.py

    Only the page is read, never the whole chat: totals come from Telegram's
    counts. The order prefixes ("003", "003.1") are therefore not computed
    here: the frontend previews them from the loaded rows, and the enqueue
    route computes the exact ones.
    """
    if strategy not in naming.STRATEGIES:
        raise HTTPException(400, f"strategy deve ser um de {naming.STRATEGIES}")
    if kind not in media.KINDS:
        raise HTTPException(400, f"kind deve ser um de {media.KINDS}")
    limit = max(1, min(limit, 200))
    entity = await resolve_entity(dialog_id)

    messages, next_offset = await media.page(tg.client, entity, kind, order == "asc", offset_id, limit)
    counts = await media.counts(tg.client, entity)

    items = [video_dict(m, k) for m, k in messages]
    for item in items:
        item["name"] = naming.base_name(item, strategy)

    # downloaded: in the history (wherever the file is now) or found in the chat's folder
    title = utils.get_display_name(entity) or str(dialog_id)
    folder = settings.download_dir / peek_folder(manager.store, dialog_id, title)
    library.mark_downloaded(manager.store, dialog_id, title, folder, items)

    return {
        "total": counts["video"] + counts["document"] if kind == "all" else counts[kind],
        # The preview numbers videos 001.. with as many digits as this count needs
        "video_total": counts["video"],
        # Whole chat, chosen kind only, as far as known: the disk is only checked for loaded pages
        "downloaded_count": manager.store.downloaded_count(dialog_id, kind),
        "items": items,
        "next_offset": next_offset,
    }
