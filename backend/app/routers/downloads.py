"""Download queue routes."""
import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from telethon import utils

from .. import telegram_client as tg
from ..config import settings
from ..deps import require_auth
from ..services import naming
from ..services.downloader import manager
from ..services.folders import folder_for
from .videos import VIDEO_FILTER, resolve_entity, video_dict

router = APIRouter(prefix="/api/downloads", tags=["downloads"], dependencies=[Depends(require_auth)])


class EnqueueIn(BaseModel):
    dialog_id: int
    strategy: str = "auto"
    prefix: bool = True
    msg_ids: list[int] | None = None  # None = every video in the chat
    redownload: bool = False  # True = also queue videos already in the download history


@router.post("")
async def enqueue(body: EnqueueIn) -> dict:
    if body.strategy not in naming.STRATEGIES:
        raise HTTPException(400, f"strategy deve ser um de {naming.STRATEGIES}")
    entity = await resolve_entity(body.dialog_id)
    title = utils.get_display_name(entity) or str(body.dialog_id)

    # Walk ALL videos oldest-first: the 001 prefix and duplicate-name handling
    # depend on the position in the full list, same as the preview.
    # Same skip as the video list (messages without a file), so the numbering matches it
    videos = [video_dict(m) async for m in tg.client.iter_messages(entity, reverse=True, filter=VIDEO_FILTER)
              if m.file]
    wanted = set(body.msg_ids) if body.msg_ids is not None else None
    # The history knows what was downloaded even if the file was renamed or moved
    history = set() if body.redownload else manager.store.downloaded_ids(body.dialog_id)

    used: set[str] = set()
    items = []
    already = 0
    for index, v in enumerate(videos, start=1):
        name = naming.base_name(v, body.strategy)
        if body.prefix:
            name = naming.with_prefix(name, index, len(videos))
        name = naming.dedupe(name, used)  # runs for every video so numbering matches the preview
        if wanted is not None and v["msg_id"] not in wanted:
            continue
        if v["msg_id"] in history:
            already += 1
        else:
            items.append({"msg_id": v["msg_id"], "name": name, "size": v["size"]})

    folder = settings.download_dir / folder_for(manager.store, body.dialog_id, title)
    ids = manager.add(body.dialog_id, entity, title, folder, items)
    return {"queued": len(ids), "ignored": len(items) - len(ids), "already_downloaded": already,
            "folder": str(folder)}


@router.get("")
async def status() -> dict:
    return manager.snapshot()


@router.get("/events")
async def events(request: Request) -> StreamingResponse:
    """Server-Sent Events: push the queue state every second."""
    async def stream():
        while not await request.is_disconnected():
            yield f"data: {json.dumps(manager.snapshot())}\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache"})


@router.post("/{job_id}/cancel")
async def cancel(job_id: int) -> dict:
    manager.cancel(job_id)
    return {"ok": True}


@router.post("/cancel-all")
async def cancel_all() -> dict:
    manager.cancel_all()
    return {"ok": True}


@router.post("/retry")
async def retry() -> dict:
    return {"requeued": manager.retry()}


@router.post("/clear")
async def clear() -> dict:
    manager.clear_finished()
    return {"ok": True}
