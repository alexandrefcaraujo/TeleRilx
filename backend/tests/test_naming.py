"""Naming rule tests. Run from backend/:  pytest -q"""
import pytest

from app.services.naming import base_name, dedupe, from_file_name, sanitize, split_ext, with_prefix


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


def test_prefix_width_follows_total():
    assert with_prefix("x.mp4", 7, 280) == "007 - x.mp4"
    assert with_prefix("x.mp4", 7, 9) == "07 - x.mp4"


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
