"""Groups and channels (no private chats) and the user's Telegram folders."""
import time

from fastapi import APIRouter, Depends
from telethon import functions, types, utils

from .. import telegram_client as tg
from ..deps import require_auth

router = APIRouter(prefix="/api", tags=["dialogs"], dependencies=[Depends(require_auth)])

# Simple in-memory cache: fetching dialogs takes a few seconds and they
# rarely change. ?refresh=true forces a new fetch.
_CACHE_TTL = 300  # seconds
_cache: dict = {"at": 0.0, "dialogs": None, "folders": None}


def _kind(entity) -> str:
    """Turn the Telegram entity type into something readable."""
    if isinstance(entity, types.Channel):
        if entity.broadcast:
            return "canal"
        return "fórum" if getattr(entity, "forum", False) else "supergrupo"
    return "grupo"  # types.Chat = legacy basic group


def _text(value) -> str:
    """Folder titles became TextWithEntities in newer API layers."""
    return getattr(value, "text", value) or ""


async def _load_dialogs() -> list[dict]:
    result = []
    # iter_dialogs includes archived chats; the archived field tells them apart
    async for d in tg.client.iter_dialogs():
        if not (d.is_group or d.is_channel):
            continue  # skip private chats and bots
        e = d.entity
        result.append({
            "id": d.id,  # signed "peer id", e.g. -100123..., used by the other routes
            "title": d.title or "(sem nome)",
            "kind": _kind(e),
            "username": getattr(e, "username", None),
            "members": getattr(e, "participants_count", None),
            "unread": d.unread_count,
            "archived": d.archived,
        })
    return result


async def _load_folders() -> list[dict]:
    """User folders with the explicit chat list of each one.

    Rule-only folders ("all channels", "unread") have no fixed list;
    they come back with rule_based=True and an empty chat_ids.
    """
    res = await tg.client(functions.messages.GetDialogFiltersRequest())
    # Depending on the Telethon version this is a list or an object with .filters
    filters = getattr(res, "filters", res)
    folders = []
    for f in filters:
        if not isinstance(f, (types.DialogFilter, getattr(types, "DialogFilterChatlist", types.DialogFilter))):
            continue  # DialogFilterDefault = "All chats"
        ids = [utils.get_peer_id(p) for p in (f.include_peers or []) + (f.pinned_peers or [])]
        rule_based = any(getattr(f, flag, False) for flag in ("groups", "broadcasts", "non_contacts", "contacts", "bots"))
        folders.append({"id": f.id, "title": _text(f.title), "chat_ids": ids, "rule_based": rule_based})
    return folders


async def _get(refresh: bool) -> dict:
    if refresh or _cache["dialogs"] is None or time.time() - _cache["at"] > _CACHE_TTL:
        _cache["dialogs"] = await _load_dialogs()
        _cache["folders"] = await _load_folders()
        _cache["at"] = time.time()
    return _cache


@router.get("/dialogs")
async def list_dialogs(q: str = "", folder: int | None = None, refresh: bool = False) -> dict:
    """List groups/channels. Filters: q (text in title/@) and folder (folder id)."""
    data = await _get(refresh)
    items = data["dialogs"]

    if folder is not None:
        f = next((f for f in data["folders"] if f["id"] == folder), None)
        allowed = set(f["chat_ids"]) if f else set()
        items = [d for d in items if d["id"] in allowed]

    if q:
        ql = q.lower()
        items = [d for d in items if ql in d["title"].lower() or ql in (d["username"] or "").lower()]

    return {"count": len(items), "items": items}


@router.get("/folders")
async def list_folders(refresh: bool = False) -> list[dict]:
    data = await _get(refresh)
    # The frontend only needs the count, not the id list
    return [{"id": f["id"], "title": f["title"], "count": len(f["chat_ids"]), "rule_based": f["rule_based"]}
            for f in data["folders"]]
