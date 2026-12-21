"""Is each video already downloaded? History first, then the disk.

1. The download history (SQLite) knows every video finished since it exists,
   wherever the file is now.
2. Videos downloaded before the history existed are found on disk, in the
   chat's folder: a file whose name matches the video's name under ANY naming
   strategy, with or without the "001 - " prefix, AND whose size is exactly the
   video's size. What is found goes into the history as "skipped" (the status
   the downloader already uses for "the file was there"), so the disk is only
   searched once per video.

Not recognized: names that got a " (2)" suffix and files renamed or moved by hand
before the history existed.
"""
import os
import re
from pathlib import Path

from . import naming
from .store import Store

_PREFIX = re.compile(r"^\d+(?:\.\d+)? - ")  # the order prefix added by naming.with_prefix


def disk_index(folder: Path) -> dict[str, dict[int, str]]:
    """Files in the folder: lowercase name -> {size: actual file name}.

    Each file is indexed under its name and under its name without the order
    prefix, since the prefix depends on positions the video list does not know.
    """
    index: dict[str, dict[int, str]] = {}
    try:
        entries = list(os.scandir(folder))
    except OSError:  # folder missing or unreadable: nothing on disk
        return index
    for e in entries:
        try:
            if not e.is_file():
                continue
            size = e.stat().st_size
        except OSError:
            continue
        for key in {e.name.lower(), _PREFIX.sub("", e.name, count=1).lower()}:
            index.setdefault(key, {})[size] = e.name
    return index


def find_on_disk(index: dict[str, dict[int, str]], video: dict) -> str | None:
    """File name in the folder that holds this video, or None."""
    if video.get("size") is None:
        return None  # without the size a match cannot be trusted
    for strategy in naming.STRATEGIES:
        hit = index.get(naming.base_name(video, strategy).lower(), {}).get(video["size"])
        if hit:
            return hit
    return None


def mark_downloaded(store: Store, dialog_id: int, dialog_title: str, folder: Path | None,
                    videos: list[dict]) -> None:
    """Set video["downloaded"] on each video; record the ones found on disk."""
    history = store.downloaded_ids(dialog_id)
    index = None  # read the folder only if some video is missing from the history
    found = []
    for v in videos:
        if v["msg_id"] in history:
            v["downloaded"] = True
            continue
        if index is None:
            index = disk_index(folder) if folder else {}
        name = find_on_disk(index, v)
        v["downloaded"] = name is not None
        if name:
            found.append((dialog_id, v["msg_id"], dialog_title, name, str(folder / name), v["size"], "skipped",
                          v.get("kind", "video")))
    if found:
        store.record_downloads(found)
