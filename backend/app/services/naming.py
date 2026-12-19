"""Rules that build each video's final file name.

Strategies:
  auto    -> caption; if empty, original file name; if none, video_<id>
  caption -> caption only (falls back to video_<id>)
  file    -> original file name only (falls back to video_<id>)

The order prefix ("001 - ") and duplicate names are handled elsewhere,
because they depend on the whole list, not on a single video.
"""
import re
import unicodedata

VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".wmv", ".flv", ".ts", ".3gp"}
MIME_EXT = {
    "video/mp4": ".mp4", "video/x-matroska": ".mkv", "video/webm": ".webm",
    "video/quicktime": ".mov", "video/x-msvideo": ".avi", "video/mp2t": ".ts",
}
STRATEGIES = ("auto", "caption", "file")
MAX_STEM = 150  # characters without the extension (Windows allows ~255 per name)

_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')  # forbidden on Windows
_HASHTAG = re.compile(r"#\w+")  # "#P01", "#lesson" etc.
# Punctuation allowed in names; everything else (symbols, emoji) is removed
_SAFE_PUNCT = set(" -.,()[]'&+!_")
_PUNCT_MAP = str.maketrans({"–": "-", "—": "-", "‐": "-", "‑": "-", "’": "'", "‘": "'", "´": "'", "`": "'"})
# Uploader credits: "By @x", "por @x", "via @x", "créditos: @x" or just "@x"
_CREDIT = re.compile(r"(?:\b(?:by|por|via|cr[eé]ditos?:?)\s*)?@\w+", re.IGNORECASE)
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def split_ext(name: str) -> tuple[str, str]:
    """Split off the extension only if it is a video one ("Lesson 1.5" keeps ".5")."""
    m = re.search(r"(\.[A-Za-z0-9]{2,4})$", name)
    if m and m.group(1).lower() in VIDEO_EXTS:
        return name[: m.start()], m.group(1).lower()
    return name, ""


def _keep_char(ch: str) -> bool:
    """Keep letters (accented too), digits, combining marks and safe punctuation.

    Everything else goes: emoji, symbols (🔥 ★ ✅ ©), arrows, invisible characters.
    """
    if ch in _SAFE_PUNCT:
        return True
    cat = unicodedata.category(ch)
    # Variation selectors (FE0F etc.) and enclosing marks (the ⃣ in 1️⃣)
    # are Unicode marks, but they only exist to render emoji: drop them too.
    if cat == "Me" or "\ufe00" <= ch <= "\ufe0f" or "\U000e0100" <= ch <= "\U000e01ef":
        return False
    return cat[0] in "LN" or cat in ("Mn", "Mc")


def clean_text(text: str) -> str:
    """Remove emoji, symbols and uploader credits."""
    # Drop symbols (So/Sk/Sm...) first, otherwise NFKC turns ™ into "TM"
    s = "".join(" " if unicodedata.category(ch)[0] == "S" and ch not in _SAFE_PUNCT else ch for ch in text)
    # NFKC maps "styled" letters to plain ones: 𝐀𝐮𝐥𝐚 / Ａｕｌａ -> Aula
    s = unicodedata.normalize("NFKC", s)
    s = s.translate(_PUNCT_MAP)  # dashes and curly quotes -> plain versions
    s = _CREDIT.sub(" ", s)  # "By @channel", "por @someone", "@channel"
    s = "".join(ch if _keep_char(ch) else " " for ch in s)
    s = re.sub(r"\(\s*\)|\[\s*\]", " ", s)  # brackets left empty
    return s


def sanitize(stem: str) -> str:
    """Make the name valid on Windows/Linux while keeping it readable."""
    s = clean_text(stem)
    s = _INVALID.sub(" ", s)
    s = s.replace("_", " ")
    s = re.sub(r"\s+", " ", s).strip()
    # Stray separators: "Lesson 01 - - x" -> "Lesson 01 - x"; "x -" -> "x"
    s = re.sub(r"(\s*-\s*){2,}", " - ", s)
    s = re.sub(r"^[\s\-.,]+|[\s\-.,]+$", "", s)  # Windows rejects trailing spaces/dots
    if s.upper() in _RESERVED:
        s = f"_{s}"
    return s[:MAX_STEM].rstrip(" .-")


def from_caption(caption: str) -> str:
    """First non-empty caption line, without hashtags."""
    for line in (caption or "").splitlines():
        line = _HASHTAG.sub("", line).strip()
        if line:
            return line
    return ""


def from_file_name(file_name: str | None) -> str:
    """Original name without the path that came with it (e.g. input\\Course\\01.mp4)."""
    if not file_name:
        return ""
    return re.split(r"[\\/]", file_name)[-1].strip()


def base_name(video: dict, strategy: str = "auto") -> str:
    """Final name without the order prefix, extension included.

    video: dict with caption, file_name, mime and msg_id (as in videos.video_dict).
    """
    caption = from_caption(video.get("caption", ""))
    original = from_file_name(video.get("file_name"))

    if strategy == "caption":
        candidates = [caption]
    elif strategy == "file":
        candidates = [original]
    else:
        candidates = [caption, original]

    raw = next((c for c in candidates if sanitize(split_ext(c)[0])), "")
    stem, ext = split_ext(raw)
    stem = sanitize(stem) or f"video_{video['msg_id']}"

    # Extension: from the chosen text > original name > mime type > .mp4
    ext = ext or split_ext(original)[1] or MIME_EXT.get(video.get("mime") or "", ".mp4")
    return stem + ext


def with_prefix(name: str, index: int, total: int) -> str:
    """'001 - Name.mp4'. Number width follows the total (280 -> 3 digits)."""
    width = max(2, len(str(total)))
    return f"{index:0{width}d} - {name}"


def dedupe(name: str, used: set[str]) -> str:
    """If the name is already used in the batch: 'Name (2).mp4', 'Name (3).mp4'..."""
    stem, ext = split_ext(name)
    candidate, n = name, 2
    while candidate.lower() in used:
        candidate = f"{stem} ({n}){ext}"
        n += 1
    used.add(candidate.lower())
    return candidate
