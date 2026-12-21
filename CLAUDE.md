# TeleRilx — notes for Claude Code

Local web app (FastAPI + Telethon) that logs into the owner's own Telegram account and
downloads videos from groups/channels with clean, ordered file names.
Repo: https://github.com/alexandrefcaraujo/TeleRilx (public, MIT). Current version: 1.0.0.

## Working with Alexandre

- Talk to him in **Brazilian Portuguese**. Code, comments, commit messages and docs stay in **English**.
- He prefers direct, candid feedback over hedging. Point out problems plainly.
- Add brief comments explaining the logic of any non-trivial block.
- Work in small steps; show what changed and why. Ask before large refactors.
- He runs Windows + WSL (Ubuntu). The project lives at `~/TeleRilx` inside WSL.

## Security rules (non-negotiable)

- **Never read, print, copy or commit** `.env`, `data/` (Telegram `.session` files and
  `telerilx.db`) or `downloads/`. The session file grants full access to his Telegram account.
  `.claude/settings.json` denies reads of these paths; do not try to work around it.
- Need a config value? Ask him, or read `.env.example` / `backend/app/config.py`.
- Never type or ask for his Telegram login code or 2FA password. He enters them in the web UI.
- The server must only listen on `127.0.0.1`.
- Before every commit run `git status` and confirm no `.env`, `data/`, `downloads/`,
  `*.part` or `*:Zone.Identifier` files are staged.
- Screenshots for the README must not show channel names, @handles or his phone number.
- Never use `git push --force` without asking first (prefer `--force-with-lease`).

## Commands

```bash
# setup (once)
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt

# run the app (from backend/)
cd backend && uvicorn app.main:app --host 127.0.0.1 --port 8000 --timeout-graceful-shutdown 3 --reload
# UI: http://127.0.0.1:8000   API docs: http://127.0.0.1:8000/docs

# tests (from backend/) — use fake credentials via tests/conftest.py, no network
cd backend && pytest -q

# rename already-downloaded files to the current naming rule
cd backend && python -m tools.rename_existing           # dry run
cd backend && python -m tools.rename_existing --apply
```

CI: `.github/workflows/tests.yml` runs `pytest -q` on every push (Python 3.12).
`gh` is installed and authenticated; pushing workflow files needs the `workflow` scope
(`gh auth refresh -h github.com -s workflow`).

## Architecture

```
backend/app/
  main.py              FastAPI app; lifespan connects Telethon, opens the Store, starts/stops
                       the download manager, restores the saved queue if already logged in;
                       serves frontend/
  config.py            pydantic-settings from .env (API_ID, API_HASH, SESSION_NAME,
                       DOWNLOAD_DIR, MAX_PARALLEL); db_path = data/telerilx.db
  telegram_client.py   single TelegramClient (one per process!) + connect/disconnect +
                       resolve_entity(peer_id) -> LookupError if not found
  deps.py              require_auth dependency (503 if disconnected, 401 if not logged in)
  routers/
    status.py          GET /api/health, /api/status
    auth.py            POST /api/auth/send-code, /sign-in, /password, /logout; GET /me
                       (calls manager.restore() after a successful login)
    dialogs.py         GET /api/dialogs (groups/channels only, 5-min cache, ?q ?folder ?refresh),
                       GET /api/folders (Telegram folders with explicit chat lists)
    videos.py          GET /api/dialogs/{id}/videos (kind=video|document|all via media.py,
                       paginated, order=asc default, strategy=auto|caption|file). Reads ONLY
                       the page: total/video_total come from Telegram counts (media.counts),
                       downloaded_count from store.downloaded_count(kind); no prefix (the
                       frontend previews it). Returns name + kind + video_file + downloaded
                       per item; records files found on disk, so this GET writes to the db
    downloads.py       POST /api/downloads (enqueue, kind=video|document|all; walks the FULL
                       oldest-first list — videos only for kind=video, both filters when
                       documents need their 003.1 numbers — computes order_prefixes + dedupe;
                       jobs carry kind; unless redownload=true, skips videos that are
                       downloaded per library.mark_downloaded or whose exact final name is
                       on disk with the same size, and records those as skipped),
                       GET /api/downloads, GET /events (SSE every 1 s),
                       POST /{id}/cancel, /cancel-all, /retry, /clear
  services/
    naming.py          base_name(), sanitize(), clean_text(), order_prefixes(), with_prefix(),
                       dedupe(), split_ext(), mime_ext()
    media.py           iter_media(): merges InputMessagesFilterVideo + InputMessagesFilterDocument
                       by message id (wait_time=0). kind comes from the filter: video filter ->
                       "video", document filter -> "document" (incl. .mkv sent as a file,
                       is_video_file() flags it); stickers/voice/round/GIF dropped. page(),
                       counts() (limit=0, one request per filter). Never read a whole chat
                       in the list route: big chats have tens of thousands of documents.
    store.py           Store: SQLite (stdlib sqlite3, no ORM) at data/telerilx.db. Tables
                       downloads (history, PK dialog_id+msg_id), queue, folders. Schema
                       version in PRAGMA user_version; migrations in Store._migrate, one
                       transaction each. v1 imports the old queue.json/folders.json and
                       renames them to *.migrated. v2 adds kind (video|document, default
                       video) to downloads and queue.
    folders.py         folder_for(): one folder per chat, "Title (2)" when titles collide;
                       peek_folder(): same answer without reserving it (read-only uses)
    library.py         mark_downloaded(): history first, then the chat's folder on disk: a
                       file whose name matches base_name() under ANY strategy, with or without
                       the "NNN - " prefix, AND the exact size. Disk finds -> history "skipped"
    downloader.py      DownloadManager: asyncio.Queue + N workers, .part files, resume,
                       retries, FLOOD_WAIT, cancel, queue persistence and history via Store
backend/tools/rename_existing.py
backend/tests/         conftest.py (fake env), fakes.py (fake messages + client for the video and
                       document filters), test_naming.py, test_downloader.py (fake client),
                       test_store.py, test_folders.py (+ enqueue), test_videos.py, test_media.py,
                       test_library.py, test_rename_existing.py; every database test uses a
                       temp file
frontend/              index.html, app.js, style.css — plain JS, no build step. UI text is
                       Portuguese on purpose (it is his personal tool).
```

### Naming rule (services/naming.py) — keep tests in sync

1. `auto`: first caption line (hashtags removed) → original file name without the
   uploader's path → `video_<msg_id>` (`documento_<msg_id>`). Also `caption` and `file`
   strategies. Documents keep any original extension (split_ext any_ext), else one from
   the mime type (mime_ext), else `.bin`. Video names must stay exactly as before.
2. Cleanup: strip symbols *before* NFKC (else ™ → "TM"); NFKC maps styled letters
   (𝐀𝐮𝐥𝐚 → Aula); remove emoji incl. ZWJ, flags, keycaps, variation selectors; remove
   uploader credits (`By/por/via/créditos @x`, bare `@x`); keep accents; allowed punctuation
   ` -.,()[]'&+!`; `_` → space; collapse separators; strip Windows-invalid chars; max 150 chars;
   avoid reserved names (CON, NUL…). `sanitize()` must stay idempotent.
3. Optional prefix (order_prefixes): videos `001 - ` by oldest-first position; width = digits
   of the number of videos (min 2). Documents take the previous video's number: `003.1`,
   `003.2`; `000.1` before the first video. Video numbers never depend on documents.
4. Duplicates → `Name (2).mp4` (case-insensitive, any extension).
5. The frontend previews prefix + dedupe from the loaded rows only (exact oldest-first; newest
   first counts down from video_total; none in "Documentos"); the backend is the source of truth.

### Downloader invariants (services/downloader.py)

- Chunk size 512 KB; resume offset is rounded **down** to a 512 KB multiple (Telegram requires
  aligned offsets and chunks that do not cross a 1 MB boundary).
- Re-fetch the message on every attempt (file references expire).
- Write to `<name>.<dialog_id>_<msg_id>.part`, verify size, then `os.replace` to the final
  name. The ids keep a video from resuming another one's `.part` when names collide.
- `FLOOD_WAIT` does not count as an attempt; waits are cancelable.
- Final file exists with the expected size → status `skipped`; with another size → `error`.
  A finished file is never overwritten.
- Cancel keeps the `.part` so a retry resumes.
- `save()` never writes before `restore()` ran (avoids wiping a saved queue).
- Only `done` and `skipped` jobs go to the history, once per run. A history write that
  fails sets `job.error` but never turns a finished job into an error.
- The Store is used from the event loop only (one connection, `isolation_level=None`,
  explicit `BEGIN IMMEDIATE` transactions via `_tx()`).
- Restored jobs have `entity=None` and resolve it lazily via `tg.resolve_entity`.

## Conventions

- Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`).
- Every behaviour change to naming or downloading comes with a test.
- Keep `pytest -q` green before committing.
- Update `README.md`, `README.pt-BR.md` and `docs/ROADMAP.md` when features change.

## Known limitations / next ideas

- Videos sent as generic files (`.mkv`/`.avi` without the video attribute) are listed and
  numbered as documents (`003.1`), not under "Vídeos".
- Name preview only considers rows already loaded in the table: document prefixes are not
  previewed in "Documentos" mode, nor newest-first when their lesson is not loaded.
- Totals are Telegram's counts: they may include a few files the list drops (stickers or
  GIFs sent as files).
- The download history only knows videos finished after it was added; files
  downloaded before carry no message id; they are recognized only by the disk check
  (not deduped "(2)" names in the video list, nor files renamed/moved by hand).
- "X de Y baixados" counts the history: disk finds enter it only for loaded pages or
  when "Baixar todos" runs, so it can be low until then.
- Ideas: date/size filters, file logging, subfolders per forum topic, optional React/Vite UI.
