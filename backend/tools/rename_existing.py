"""Apply the current naming rule to files and folders ALREADY downloaded.

That way they match the new names and the app skips them instead of
downloading again.

Usage (from backend/):
    python -m tools.rename_existing              # dry run
    python -m tools.rename_existing --apply      # actually rename
    python -m tools.rename_existing E:/Videos --apply   # another folder
"""
import argparse
import os
import re
import sys
from pathlib import Path

# Lets it run as a script without .env (it never talks to Telegram)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.naming import VIDEO_EXTS, sanitize, split_ext  # noqa: E402


# ".part", or ".<chat id>_<message id>.part" as written by the downloader
_PART = re.compile(r"(?:\.-?\d+_\d+)?\.part$")


def new_name(path: Path) -> str:
    if path.is_dir():
        return sanitize(path.name) or path.name
    name = path.name
    m = _PART.search(name)
    part = m.group() if m else ""  # kept as is, so the download can still resume
    name = name.removesuffix(part)
    stem, ext = split_ext(name)
    if not ext:  # not a known video/document type: leave it alone
        return path.name
    return sanitize(stem) + ext + part


def main() -> None:
    # Windows consoles sometimes cannot print emoji; use "?" instead of crashing
    sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", nargs="?", help="padrão: DOWNLOAD_DIR do .env ou ./downloads")
    ap.add_argument("--apply", action="store_true", help="renomeia de verdade")
    args = ap.parse_args()

    root = Path(args.folder or os.environ.get("DOWNLOAD_DIR") or _download_dir_from_env())
    if not root.is_dir():
        sys.exit(f"Pasta não encontrada: {root}")

    changes = skipped = 0
    # Bottom-up: rename files before the folders that contain them
    for dirpath, dirnames, filenames in os.walk(root, topdown=False):
        for entry in [*filenames, *dirnames]:
            src = Path(dirpath) / entry
            dst = src.with_name(new_name(src))
            if dst == src:
                continue
            if dst.exists():
                print(f"[pulado, já existe] {src.name}  ->  {dst.name}")
                skipped += 1
                continue
            print(f"{src.relative_to(root)}  ->  {dst.name}")
            if args.apply:
                src.rename(dst)
            changes += 1

    verb = "renomeados" if args.apply else "seriam renomeados (rode com --apply)"
    print(f"\n{changes} {verb}, {skipped} pulados.")


def _download_dir_from_env() -> str:
    """Read DOWNLOAD_DIR from the root .env without requiring API_ID."""
    env = Path(__file__).resolve().parents[2] / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("DOWNLOAD_DIR="):
                return line.split("=", 1)[1].strip().strip('"')
    return str(Path(__file__).resolve().parents[2] / "downloads")


if __name__ == "__main__":
    main()
