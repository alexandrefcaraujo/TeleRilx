"""Tests the naming part of tools/rename_existing.py."""
from pathlib import Path

import pytest

from tools.rename_existing import new_name


@pytest.mark.parametrize("old, new", [
    ("Aula_01 ★.mp4", "Aula 01.mp4"),
    ("Aula_01.mp4.part", "Aula 01.mp4.part"),
    # the chat/message ids must survive, or the download could not resume
    ("Aula_01.mp4.-100123_45.part", "Aula 01.mp4.-100123_45.part"),
    ("notes_1.txt", "notes 1.txt"),  # documents are cleaned too
    ("Apostila_★.pdf.-100_9.part", "Apostila.pdf.-100_9.part"),
    ("setup.cfg", "setup.cfg"),  # unknown type: left alone
])
def test_new_name(old, new):
    assert new_name(Path(old)) == new
