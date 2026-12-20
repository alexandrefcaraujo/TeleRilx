"""Which download folder belongs to each chat.

Two chats may have the same title. Sharing a folder would make their files
collide, so each folder name belongs to a single chat: the first one to
download gets "Title", the next ones "Title (2)", "Title (3)"...

The owners are saved to data/folders.json, so a chat keeps its folder after a restart.
"""
import json
import os
from pathlib import Path

from ..config import settings
from . import naming


class FolderRegistry:
    def __init__(self, file: Path) -> None:
        self.file = file
        self._owners: dict[str, int] | None = None  # lowercase folder name -> chat id

    def _load(self) -> dict[str, int]:
        try:
            data = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}  # missing or corrupted: start over instead of breaking the app
        return data if isinstance(data, dict) else {}

    def _save(self) -> None:
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._owners, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.file)  # atomic swap: never leaves a half-written JSON

    def folder_for(self, dialog_id: int, title: str) -> str:
        """Folder name of this chat, reserving it on first use."""
        if self._owners is None:
            self._owners = self._load()
        base = naming.sanitize(title) or f"chat_{dialog_id}"
        name, n = base, 2
        # Lowercase keys: "Curso" and "curso" are the same folder on Windows
        while self._owners.get(name.lower(), dialog_id) != dialog_id:
            name = f"{base} ({n})"
            n += 1
        if name.lower() not in self._owners:
            self._owners[name.lower()] = dialog_id
            self._save()
        return name


registry = FolderRegistry(settings.session_path.parent / "folders.json")
