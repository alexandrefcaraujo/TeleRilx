"""Fake credentials so tests do not depend on .env (no test uses the network)."""
import os
import tempfile

os.environ.setdefault("API_ID", "1")
os.environ.setdefault("API_HASH", "teste")
# Session and downloads in a temp folder, so real files are never touched
_tmp = tempfile.mkdtemp(prefix="telerilx-test-")
os.environ.setdefault("SESSION_NAME", "teste")
os.environ.setdefault("DOWNLOAD_DIR", os.path.join(_tmp, "downloads"))
