"""Rules that build each file's final name (videos and documents).

Strategies:
  auto    -> caption; if empty, original file name; if none, video_<id> / documento_<id>
  caption -> caption only (falls back to the id name)
  file    -> original file name only (falls back to the id name)

The order prefix ("001 - ", "001.1 - ") and duplicate names are handled
elsewhere, because they depend on the whole list, not on a single file.
"""
import mimetypes
import re
import unicodedata

VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".wmv", ".flv", ".ts", ".3gp"}
MIME_EXT = {
    "video/mp4": ".mp4", "video/x-matroska": ".mkv", "video/webm": ".webm",
    "video/quicktime": ".mov", "video/x-msvideo": ".avi", "video/mp2t": ".ts",
}
DOC_EXTS = {
    ".pdf", ".zip", ".rar", ".7z", ".tar", ".gz", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".odt", ".ods", ".odp", ".txt", ".csv", ".rtf", ".epub", ".mobi", ".djvu", ".mp3", ".m4a", ".wav",
    ".ogg", ".flac", ".jpg", ".jpeg", ".png", ".psd", ".ai", ".svg", ".json", ".xml", ".html", ".py",
    ".ipynb", ".sql", ".apk", ".exe", ".iso",
}
KNOWN_EXTS = VIDEO_EXTS | DOC_EXTS
# Mime types that the mimetypes module gets wrong or does not know
MIME_EXT.update({
    "application/pdf": ".pdf", "application/zip": ".zip", "application/x-zip-compressed": ".zip",
    "application/vnd.rar": ".rar", "application/x-rar-compressed": ".rar", "application/x-rar": ".rar",
    "application/x-7z-compressed": ".7z", "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.ms-excel": ".xls",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.ms-powerpoint": ".ppt",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/epub+zip": ".epub", "text/plain": ".txt", "audio/mpeg": ".mp3",
})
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


def split_ext(name: str, any_ext: bool = False) -> tuple[str, str]:
    """Split off a known extension ("Lesson 1.5" keeps ".5").

    any_ext=True accepts any short extension with a letter in it (".dwg", ".7z",
    ".torrent"): used for original file names, where a final dot almost always
    is one, and for final names, which always end in one.
    """
    m = re.search(r"(\.[A-Za-z0-9]{1,8})$", name)
    if m:
        ext = m.group(1).lower()
        if ext in KNOWN_EXTS or (any_ext and re.search(r"[a-z]", ext)):
            return name[: m.start()], ext
    return name, ""


def mime_ext(mime: str | None) -> str | None:
    """Extension for a mime type: application/pdf -> .pdf (None if unknown)."""
    if not mime:
        return None
    return MIME_EXT.get(mime) or mimetypes.guess_extension(mime)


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

    video: dict with caption, file_name, mime, msg_id and kind (video | document),
    as in videos.video_dict. A missing kind means video.
    """
    caption = from_caption(video.get("caption", ""))
    original = from_file_name(video.get("file_name"))
    is_doc = video.get("kind") == "document"

    def split(text: str) -> tuple[str, str]:
        # Any extension only on a document's original name; videos keep the
        # old rule, so names of files downloaded before stay the same
        return split_ext(text, any_ext=is_doc and bool(original) and text == original)

    if strategy == "caption":
        candidates = [caption]
    elif strategy == "file":
        candidates = [original]
    else:
        candidates = [caption, original]

    raw = next((c for c in candidates if sanitize(split(c)[0])), "")
    stem, ext = split(raw)
    stem = sanitize(stem) or f"{'documento' if is_doc else 'video'}_{video['msg_id']}"

    # Extension: chosen text > original name > mime type > .mp4 (video) / .bin (document)
    mime = video.get("mime")
    ext = ext or split(original)[1] or (mime_ext(mime) or ".bin" if is_doc else MIME_EXT.get(mime or "", ".mp4"))
    return stem + ext


def order_prefixes(items: list[tuple[int, str]]) -> dict[int, str]:
    """Order prefix of every file, from (msg_id, kind) pairs in chronological order.

    Videos are numbered 001, 002...; each document takes the number of the video
    before it plus a counter: 003.1, 003.2 (000.1 before the first video). So
    videos keep the same numbers whether documents are downloaded or not, and
    the material sits right after its lesson. Width follows the number of videos
    (280 -> 3 digits, minimum 2).
    """
    width = max(2, len(str(sum(kind == "video" for _, kind in items))))
    prefixes, video, doc = {}, 0, 0
    for msg_id, kind in items:
        if kind == "video":
            video, doc = video + 1, 0
            prefixes[msg_id] = f"{video:0{width}d}"
        else:
            doc += 1
            prefixes[msg_id] = f"{video:0{width}d}.{doc}"
    return prefixes


def with_prefix(name: str, prefix: str) -> str:
    """'001 - Name.mp4' / '001.1 - Name.pdf'."""
    return f"{prefix} - {name}"


def dedupe(name: str, used: set[str]) -> str:
    """If the name is already used in the batch: 'Name (2).mp4', 'Name (3).mp4'...

    Final names always end in an extension, so any one counts ('x (2).torrent').
    """
    stem, ext = split_ext(name, any_ext=True)
    candidate, n = name, 2
    while candidate.lower() in used:
        candidate = f"{stem} ({n}){ext}"
        n += 1
    used.add(candidate.lower())
    return candidate
