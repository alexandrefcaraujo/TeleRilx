"""Naming rule tests. Run from backend/:  pytest -q"""
import pytest

from app.services.naming import (base_name, dedupe, from_file_name, mime_ext, order_prefixes, sanitize,
                                 split_ext, with_prefix)


def v(caption="", file_name=None, mime="video/mp4", msg_id=7):
    return {"caption": caption, "file_name": file_name, "mime": mime, "msg_id": msg_id}


# Real cases from a course channel (screenshot, 2026-12-19)
@pytest.mark.parametrize("caption, file_name, expected", [
    ("#P01 01 - Welcome - 1.mp4",
     r"input\Some_Course_2025\01_Welcome\01_Welcome.mp4",
     "01 - Welcome - 1.mp4"),
    ("#P04 05 - Grammar Hacks (Part I) - 1.mp4",
     r"input\Some_Course_2025\05_Grammar_Hacks_Part.mp4",
     "05 - Grammar Hacks (Part I) - 1.mp4"),
    ("#P10 10 - Comprehension Practice - 4.mp4",
     r"input\Some_Course_2025\10_Comprehension_Practice\10.mp4",
     "10 - Comprehension Practice - 4.mp4"),
])
def test_caption_wins_over_uploader_path(caption, file_name, expected):
    assert base_name(v(caption, file_name)) == expected


def test_strategy_file_strips_path_and_underscores():
    video = v("#P01 01 - Welcome - 1.mp4", r"input\Curso\01_Welcome\01_Welcome.mp4")
    assert base_name(video, "file") == "01 Welcome.mp4"


def test_falls_back_to_file_when_caption_empty():
    assert base_name(v("", "Aula 03 - Joins.mkv", mime="video/x-matroska")) == "Aula 03 - Joins.mkv"


def test_caption_only_hashtags_falls_back_to_file():
    assert base_name(v("#aula #sql", "joins.mp4")) == "joins.mp4"


def test_falls_back_to_msg_id():
    assert base_name(v("", None, msg_id=99)) == "video_99.mp4"


def test_multiline_caption_uses_first_line_and_mime_ext():
    video = v("Aula 2: SELECT básico\nMaterial: https://x.y", None, mime="video/webm")
    assert base_name(video) == "Aula 2 SELECT básico.webm"


def test_sanitize_windows():
    assert sanitize('a<b>c:d"e/f\\g|h?i*j. ') == "a b c d e f g h i j"
    assert sanitize("CON") == "_CON"
    assert len(sanitize("x" * 400)) == 150


def test_split_ext_ignores_non_video():
    assert split_ext("Aula 1.5") == ("Aula 1.5", "")
    assert split_ext("Aula.MKV") == ("Aula", ".mkv")


def test_from_file_name_both_separators():
    assert from_file_name("a/b\\c.mp4") == "c.mp4"


def test_prefix_width_follows_video_count():
    many = [(i, "video") for i in range(1, 281)]
    assert order_prefixes(many)[7] == "007"
    assert order_prefixes(many[:9])[7] == "07"
    assert with_prefix("x.mp4", "007") == "007 - x.mp4"


def test_documents_take_the_previous_video_number():
    items = [(1, "document"), (2, "video"), (3, "document"), (4, "document"), (5, "video"), (6, "video"),
             (7, "document")]
    assert order_prefixes(items) == {1: "00.1", 2: "01", 3: "01.1", 4: "01.2", 5: "02", 6: "03", 7: "03.1"}


def test_video_numbers_do_not_depend_on_documents():
    videos = [(2, "video"), (5, "video")]
    mixed = [(1, "document"), (2, "video"), (3, "document"), (5, "video")]
    assert {k: order_prefixes(mixed)[k] for k in (2, 5)} == order_prefixes(videos)


# ---------- documents ----------
def doc(caption="", file_name=None, mime="application/pdf", msg_id=7):
    return {**v(caption, file_name, mime, msg_id), "kind": "document"}


@pytest.mark.parametrize("mime, ext", [
    ("application/pdf", ".pdf"),
    ("application/zip", ".zip"),
    ("application/x-rar-compressed", ".rar"),
    ("application/vnd.rar", ".rar"),
    ("application/x-7z-compressed", ".7z"),
    ("application/vnd.openxmlformats-officedocument.presentationml.presentation", ".pptx"),
    ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"),
    ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
    ("audio/mpeg", ".mp3"),
    ("text/plain", ".txt"),
    ("video/x-matroska", ".mkv"),
])
def test_mime_ext(mime, ext):
    assert mime_ext(mime) == ext


def test_mime_ext_unknown():
    assert mime_ext(None) is None
    assert mime_ext("application/x-nothing-like-this") is None


@pytest.mark.parametrize("d, expected", [
    (doc("Apostila da aula 3 📚 - By @canal"), "Apostila da aula 3.pdf"),          # caption + mime
    (doc("", "Slides_Aula_01.PPTX", "application/octet-stream"), "Slides Aula 01.pptx"),  # original ext
    (doc("", r"C:\curso\Projeto Final.dwg", "application/octet-stream"), "Projeto Final.dwg"),  # any ext
    (doc("Material #extra", "lista.zip", "application/zip"), "Material.zip"),        # caption, ext from file
    (doc("", None, "application/x-rar-compressed", msg_id=12), "documento_12.rar"),
    (doc("", None, "application/x-unknown", msg_id=12), "documento_12.bin"),
    (doc("Versão 1.5", None, "application/pdf"), "Versão 1.5.pdf"),              # "1.5" is not an ext
])
def test_document_names(d, expected):
    assert base_name(d) == expected


def test_video_names_unchanged_by_document_rules():
    # A video's original name keeps the old rule: only known extensions split off
    assert base_name(v("", "aula.final", mime="video/mp4")) == "aula.final.mp4"
    assert base_name(v("Aula 1", None, mime="video/x-flv")) == "Aula 1.mp4"


def test_split_ext_documents():
    assert split_ext("Apostila.PDF") == ("Apostila", ".pdf")
    assert split_ext("Projeto.dwg") == ("Projeto.dwg", "")
    assert split_ext("Projeto.dwg", any_ext=True) == ("Projeto", ".dwg")
    assert split_ext("Aula 1.5", any_ext=True) == ("Aula 1.5", "")


def test_dedupe_keeps_document_extension():
    used = set()
    dedupe("Apostila.pdf", used)
    assert dedupe("Apostila.pdf", used) == "Apostila (2).pdf"


def test_dedupe_keeps_unknown_extension():
    used = set()
    dedupe("Curso.torrent", used)
    assert dedupe("Curso.torrent", used) == "Curso (2).torrent"


def test_dedupe_case_insensitive():
    used = set()
    assert dedupe("10.mp4", used) == "10.mp4"
    assert dedupe("10.MP4", used) == "10 (2).mp4"
    assert dedupe("10.mp4", used) == "10 (3).mp4"


# ---------- emoji, symbol and credit cleanup ----------
@pytest.mark.parametrize("raw, expected", [
    # real cases (screenshot, 2026-12-19)
    ("Aula 01 - Sociologia do Consumo no Brasil - By @SomeChannel 🔥", "Aula 01 - Sociologia do Consumo no Brasil"),
    ("Aula 02 - Vícios Sociais - By @SomeChannel 💧", "Aula 02 - Vícios Sociais"),
    # composite emoji: ZWJ sequence, flag, keycap 1️⃣, skin tone
    ("👨‍💻 Python 🇧🇷 1️⃣ Básico 👍🏽", "Python 1 Básico"),
    # styled and full-width letters
    ("𝐀𝐮𝐥𝐚 𝟎𝟏 – 𝐒𝐐𝐋", "Aula 01 - SQL"),
    ("Ａｕｌａ　０２", "Aula 02"),
    # stray symbols and other credit formats
    ("★ Módulo 3 ✅ (por @canal) ©", "Módulo 3"),
    ("Aula 4 | via @fulano | créditos: @beltrano", "Aula 4"),
    ("[🎬] Intro — parte 1 ™", "Intro - parte 1"),
    # what must stay intact
    ("Ação, Coração & Pão (Parte II) + extra!", "Ação, Coração & Pão (Parte II) + extra!"),
    ("C++ e C#: aula 5", "C++ e C aula 5"),
])
def test_sanitize_removes_emoji_symbols_credits(raw, expected):
    assert sanitize(raw) == expected


def test_sanitize_is_idempotent():
    s = sanitize("001 - Aula 01 - x - By @SomeChannel 🔥")
    assert sanitize(s) == s == "001 - Aula 01 - x"


def test_only_emoji_caption_falls_back():
    assert base_name(v("🔥🔥🔥", "aula.mp4")) == "aula.mp4"


def test_result_is_windows_safe_ascii_or_letters():
    import unicodedata
    out = sanitize("🚀 Deploy ⚙️ Docker 🐳 → Prod ✔ « fim » §1 ¶ ✓")
    assert all(ch in " -.,()[]'&+!" or unicodedata.category(ch)[0] in "LN" for ch in out), out
