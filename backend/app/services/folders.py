"""Which download folder belongs to each chat.

Two chats may have the same title. Sharing a folder would make their files
collide, so each folder name belongs to a single chat: the first one to
download gets "Title", the next ones "Title (2)", "Title (3)"...

The owners are saved in the database (folders table), so a chat keeps its
folder after a restart.
"""
from . import naming
from .store import Store


def _pick(owners: dict[str, int], dialog_id: int, title: str) -> str:
    """First folder name that is free or already belongs to this chat."""
    base = naming.sanitize(title) or f"chat_{dialog_id}"
    name, n = base, 2
    # Lowercase keys: "Curso" and "curso" are the same folder on Windows
    while owners.get(name.lower(), dialog_id) != dialog_id:
        name = f"{base} ({n})"
        n += 1
    return name


def folder_for(store: Store, dialog_id: int, title: str) -> str:
    """Folder name of this chat, reserving it on first use."""
    owners = store.folder_owners()
    name = _pick(owners, dialog_id, title)
    if name.lower() not in owners:
        store.claim_folder(name.lower(), dialog_id)
    return name


def peek_folder(store: Store, dialog_id: int, title: str) -> str:
    """The folder folder_for would give, without reserving it (for read-only uses)."""
    return _pick(store.folder_owners(), dialog_id, title)
