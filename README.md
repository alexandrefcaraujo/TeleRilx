# TeleRilx

[![tests](https://github.com/alexandrefcaraujo/TeleRilx/actions/workflows/tests.yml/badge.svg)](https://github.com/alexandrefcaraujo/TeleRilx/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

A local web app that connects to **your own Telegram account** and downloads the videos
from your groups and channels **with clean, ordered file names**.

[Versão em português](README.pt-BR.md)

![TeleRilx](docs/screenshot.png)

## Why

Course-style channels often post dozens of videos whose files are named `10.mp4`, carry the
uploader's full Windows path, or are full of emoji and "By @channel" credits. Downloading them
by hand loses the order and the names. TeleRilx reads each video's caption and metadata, builds
a predictable name such as `004 - 05 - Grammar Hacks (Part I) - 1.mp4`, and downloads everything
in the background.

## Features

- **Login with your account** (phone → code → 2FA) through the official MTProto API ([Telethon](https://github.com/LonamiWebs/Telethon)). The session stays on your machine.
- **Browse groups and channels**, with search and filtering by your Telegram folders.
- **Video list per chat**: original name, caption, duration, size, date, paginated, oldest first.
- **Documents and support material**: a type selector shows *Vídeos*, *Documentos* (PDF, ZIP, RAR, PPTX, DOCX, XLSX…) or both. Each document is numbered after the video before it (`003 - Aula 3.mp4`, `003.1 - Slides.pdf`; `000.1` before the first video), so material lands next to its lesson and video numbers never change. Videos sent as generic files (`.mkv`/`.avi` without the video attribute) are listed as documents, marked *vídeo (arquivo)*. The extension comes from the original name or the mime type. Opening a chat reads only the visible page; the exact numbers are computed when you download.
- **Naming rules** with a live preview: caption → original file name → `video_<id>`, `001 -` order prefix, duplicate handling.
- **Filename cleanup**: strips emoji (including ZWJ sequences, flags and keycaps), symbols and uploader credits, maps styled Unicode letters (𝐀𝐮𝐥𝐚) to plain text, and enforces Windows-safe names. Accents are kept.
- **Background download queue**: parallel workers, live progress over Server-Sent Events, retries with backoff, Telegram `FLOOD_WAIT` handling.
- **Resumable**: files are written as `.part` and renamed only when complete; interrupted downloads continue from the last chunk, finished files are skipped and never overwritten.
- **One folder per chat**: chats with the same title get separate folders (`Title`, `Title (2)`).
- **Download history**: finished videos are recorded by chat and message id in a local SQLite database, so the app knows what you already have even after you rename or move the file to another folder or drive. Videos downloaded before the history existed are recognized on disk (same name under any naming rule, with or without the `001 -` prefix, and the exact same size) and added to it.
- **Downloaded videos at a glance**: a ✓ on each downloaded video, updated live when a queued download finishes; a "só não baixados" filter; "120 de 280 baixados" in the summary. "Baixar todos" skips downloaded videos without queueing them (unless you tick *baixar de novo*).
- **Persistent queue**: pending jobs survive a server restart.
- **Tested**: 133 pytest tests, including a fake Telegram client for the downloader. CI runs them on every push.

## Architecture

```
Browser (frontend/)  ──HTTP/SSE──▶  FastAPI (backend/app)  ──MTProto──▶  Telegram
                                        │
                                        ├── data/        session + telerilx.db (history, queue) — never committed
                                        └── downloads/<channel>/<files>
```

| Layer | Stack |
|---|---|
| Backend | Python 3.11+, FastAPI, Telethon, pydantic-settings |
| Frontend | Plain HTML/CSS/JavaScript (no build step) |
| Tests | pytest, GitHub Actions |

```
TeleRilx/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app, serves the frontend
│   │   ├── config.py            # settings from .env
│   │   ├── telegram_client.py   # single Telethon client
│   │   ├── deps.py              # require_auth dependency
│   │   ├── routers/             # status, auth, dialogs, videos, downloads
│   │   └── services/
│   │       ├── naming.py        # naming + filename cleanup rules
│   │       ├── store.py         # SQLite: history, queue, folder owners
│   │       ├── library.py       # already downloaded? history, then disk
│   │       ├── folders.py       # one folder per chat
│   │       └── downloader.py    # queue, resume, retries
│   ├── tools/rename_existing.py # apply the current naming rule to downloaded files
│   └── tests/
├── frontend/                    # index.html, app.js, style.css
├── docs/ROADMAP.md
├── .env.example
└── requirements.txt
```

## Getting started

1. Create an app at <https://my.telegram.org> → *API development tools* (any name, platform "Desktop") and copy `API_ID` and `API_HASH`.
2. From the project root:

   **Windows (PowerShell)**
   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   copy .env.example .env   # then edit .env
   cd backend
   uvicorn app.main:app --host 127.0.0.1 --port 8000 --timeout-graceful-shutdown 3
   ```

   **Linux / macOS / WSL**
   ```bash
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env     # then edit .env
   cd backend && uvicorn app.main:app --host 127.0.0.1 --port 8000 --timeout-graceful-shutdown 3
   ```
3. Open <http://127.0.0.1:8000> and log in. The login code arrives in your Telegram app.
   Interactive API docs: <http://127.0.0.1:8000/docs>

### Configuration (`.env`)

| Variable | Default | Description |
|---|---|---|
| `API_ID`, `API_HASH` | — | Your Telegram API credentials (required) |
| `SESSION_NAME` | `minha_conta` | Session file name inside `data/` |
| `DOWNLOAD_DIR` | `./downloads` | Where videos are saved |
| `MAX_PARALLEL` | `2` | Simultaneous downloads (2–3 is ideal) |

### Tests

```bash
cd backend
pytest -q
```

### Renaming files downloaded with an older rule

```bash
cd backend
python -m tools.rename_existing           # dry run
python -m tools.rename_existing --apply   # rename
```

## Security

- The server listens on `127.0.0.1` only. Do not expose it to a network.
- `data/*.session` grants **full access to your Telegram account**. It is git-ignored; never share it.
- Never give your login code to anyone.

## Disclaimer

TeleRilx is a personal tool for downloading media **you already have access to** in your own
Telegram account. You are solely responsible for how you use it: respect
[Telegram's Terms of Service](https://telegram.org/tos), copyright and the rights of content
owners. Downloading or redistributing copyrighted material without permission may be illegal
in your country. This project is not affiliated with or endorsed by Telegram.

## License

[MIT](LICENSE)
