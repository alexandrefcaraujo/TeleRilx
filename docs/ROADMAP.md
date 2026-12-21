# Roadmap — TeleRilx

## Done (v1.0.0)

| Phase | Delivered |
|---|---|
| 0. Foundation | Project layout, `.env` settings, `/api/health`, `/api/status` |
| 1. Login | Phone → code → 2FA, session persisted in `data/` |
| 2. Groups | `GET /api/dialogs` and `GET /api/folders`, search and folder filter |
| 3. Videos | `GET /api/dialogs/{id}/videos`, paginated, oldest first, with total count |
| 4. Naming | `services/naming.py`: caption → file name → `video_<id>`, `001 -` prefix, dedupe, Windows-safe cleanup (emoji, symbols, credits, styled letters) |
| 5. Downloads | Background queue, SSE progress, `.part` resume, retries/backoff, `FLOOD_WAIT`, cancel/retry/clear, one folder per chat |
| 6. Polish (partial) | Persistent queue, `MAX_PARALLEL`, `tools/rename_existing.py`, CI |
| 7. History | SQLite at `data/telerilx.db` (schema versioned): download history by chat + message id, survives renames and moves; skipped on enqueue unless *redownload*; queue and folder owners moved from JSON files to the database |
| 8. Downloaded status | `downloaded` per video (history, then the chat's folder on disk; disk finds are recorded), ✓ in the list updated live over SSE, "só não baixados" filter, "X de Y baixados" summary, "Baixar todos" skips them before queueing |
| 9. Documents | Type selector (videos / documents / both) via `services/media.py`, which merges the video and document filters by message id; documents numbered after the previous video (`003.1`, `000.1`); videos sent as generic files listed as documents; extension from the original name or the mime type; list reads only the page (Telegram counts for totals), exact numbers at enqueue; schema v2 adds `kind` to the history and the queue |

## Naming rule

1. Caption first line (hashtags removed), if any.
2. Otherwise the original file name (`DocumentAttributeFilename`), without the uploader's path.
3. Otherwise `video_<message_id>` (`documento_<message_id>` for documents). Documents keep the original extension, or get one from the mime type (`application/pdf` → `.pdf`).
4. Optional order prefix by oldest-first position: `001 - Lesson name.mp4` (width follows the number of videos). Documents take the number of the video before them: `001.1 - Slides.pdf`, `000.1` before the first video.
5. Cleanup: remove `<>:"/\|?*`, emoji, symbols (★ ✅ ™ ©) and credits (`By @channel`, `via @x`); map styled letters (𝐀𝐮𝐥𝐚) to plain ones; keep accents; cap at 150 characters; avoid reserved Windows names (CON, NUL…).
6. Duplicates become `Name (2).mp4`.

## Ideas

- Filters by date range and size in the video list.
- File logging.
- Subfolders per forum topic.
- Optional React/Vite frontend.
