"""Paginated list of the videos in a group/channel."""
from fastapi import APIRouter, Depends, HTTPException
from telethon import types, utils

from .. import telegram_client as tg
from ..deps import require_auth
from ..config import settings
from ..services import library, naming
from ..services.downloader import manager
from ..services.folders import peek_folder

router = APIRouter(prefix="/api", tags=["videos"], dependencies=[Depends(require_auth)])

VIDEO_FILTER = types.InputMessagesFilterVideo()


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


def video_dict(msg) -> dict:
    f = msg.file  # Telethon shortcut with size, duration, mime_type etc.
    return {
        "msg_id": msg.id,
        "date": msg.date.isoformat(),
        "file_name": original_file_name(msg),
        "caption": msg.message or "",
        "size": f.size,
        "duration": f.duration,  # seconds (may be None)
        "width": f.width,
        "height": f.height,
        "mime": f.mime_type,
        # Videos sent together as an "album" share the same grouped_id
        "grouped_id": msg.grouped_id,
    }


@router.get("/dialogs/{dialog_id}/videos")
async def list_videos(
    dialog_id: int, offset_id: int = 0, limit: int = 100, order: str = "asc", strategy: str = "auto"
) -> dict:
    """Videos in the chat.

    order=asc  -> oldest first (usually the lesson order)
    order=desc -> newest first
    Pagination: pass the previous response's next_offset as offset_id.
    strategy: naming rule (auto | caption | file), see services/naming.py
    """
    if strategy not in naming.STRATEGIES:
        raise HTTPException(400, f"strategy deve ser um de {naming.STRATEGIES}")
    limit = max(1, min(limit, 200))
    entity = await resolve_entity(dialog_id)
    reverse = order == "asc"

    messages = [
        m async for m in tg.client.iter_messages(
            entity, limit=limit, offset_id=offset_id, reverse=reverse, filter=VIDEO_FILTER
        )
    ]
    # The video filter can return messages without a file (media Telegram no
    # longer serves): skip them instead of failing the whole page.
    items = [video_dict(m) for m in messages if m.file]
    # Suggested final name (no order prefix; that depends on the full list)
    for item in items:
        item["name"] = naming.base_name(item, strategy)

    # downloaded: in the history (wherever the file is now) or found in the chat's folder
    title = utils.get_display_name(entity) or str(dialog_id)
    folder = settings.download_dir / peek_folder(manager.store, dialog_id, title)
    library.mark_downloaded(manager.store, dialog_id, title, folder, items)

    # Total videos in the chat: asking for 0 messages returns just the count
    total = None
    if offset_id == 0:
        total = (await tg.client.get_messages(entity, limit=0, filter=VIDEO_FILTER)).total

    return {
        "total": total,
        # Whole chat, as far as known: the disk is only checked for loaded pages
        "downloaded_count": len(manager.store.downloaded_ids(dialog_id)),
        "items": items,
        # Fewer messages than the limit means we reached the end (count the
        # skipped ones too, or a page with one of them would look like the last)
        "next_offset": messages[-1].id if len(messages) == limit else None,
    }
