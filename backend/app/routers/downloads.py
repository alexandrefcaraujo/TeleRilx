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
from ..services import library, media, naming
from ..services.downloader import manager
from ..services.folders import folder_for
from .videos import resolve_entity, video_dict

router = APIRouter(prefix="/api/downloads", tags=["downloads"], dependencies=[Depends(require_auth)])


class EnqueueIn(BaseModel):
    dialog_id: int
    strategy: str = "auto"
    prefix: bool = True
    msg_ids: list[int] | None = None  # None = every video in the chat
    redownload: bool = False  # True = also queue videos already in the download history
    kind: str = "video"  # video | document | all (see services/media.py)


@router.post("")
async def enqueue(body: EnqueueIn) -> dict:
    if body.strategy not in naming.STRATEGIES:
        raise HTTPException(400, f"strategy deve ser um de {naming.STRATEGIES}")
    if body.kind not in media.KINDS:
        raise HTTPException(400, f"kind deve ser um de {media.KINDS}")
    entity = await resolve_entity(body.dialog_id)
    title = utils.get_display_name(entity) or str(body.dialog_id)

    # Walk the whole chat oldest-first: the prefixes depend on every earlier file
    # and duplicate names on the whole list of the chosen kind, same as the preview.
    # Document numbers (003.1) need the videos too; video numbers need only videos.
    walk = "all" if body.prefix and body.kind != "video" else body.kind
    everything = [(m, k) async for m, k in media.iter_media(tg.client, entity, walk)]
    prefixes = naming.order_prefixes([(m.id, k) for m, k in everything])
    videos = [video_dict(m, k) for m, k in everything if body.kind in ("all", k)]
    wanted = set(body.msg_ids) if body.msg_ids is not None else None
    folder = settings.download_dir / folder_for(manager.store, body.dialog_id, title)
    if not body.redownload:
        # Already downloaded = in the history (even if renamed or moved) or found on disk.
        # mark_downloaded also records the ones found on disk.
        library.mark_downloaded(manager.store, body.dialog_id, title, folder,
                                [v for v in videos if wanted is None or v["msg_id"] in wanted])

    used: set[str] = set()
    items = []
    already = 0
    found = []  # exact final name already on disk: recorded as skipped, never queued
    for v in videos:
        name = naming.base_name(v, body.strategy)
        if body.prefix:
            name = naming.with_prefix(name, prefixes[v["msg_id"]])
        name = naming.dedupe(name, used)  # runs for every video so numbering matches the preview
        if wanted is not None and v["msg_id"] not in wanted:
            continue
        if v.get("downloaded"):
            already += 1
        elif not body.redownload and _same_size(folder / name, v["size"]):
            # Catches what the fuzzy search cannot, e.g. a deduped "Name (2).mp4"
            found.append((body.dialog_id, v["msg_id"], title, name, str(folder / name), v["size"], "skipped",
                          v["kind"]))
            already += 1
        else:
            items.append({"msg_id": v["msg_id"], "name": name, "size": v["size"], "kind": v["kind"]})

    if found:
        manager.store.record_downloads(found)
    ids = manager.add(body.dialog_id, entity, title, folder, items)
    return {"queued": len(ids), "ignored": len(items) - len(ids), "already_downloaded": already,
            "folder": str(folder)}


def _same_size(path, size: int | None) -> bool:
    try:
        return size is not None and path.stat().st_size == size
    except OSError:
        return False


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
