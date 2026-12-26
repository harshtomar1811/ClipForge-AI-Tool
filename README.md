# ClipForge AI

Turns long videos into short vertical clips, on your own computer. Free, no
watermark, no subscription.

**Status: Task 2 of 10.** You can add videos, by upload or by YouTube link, and
play them. ClipForge prepares them for the later steps. Transcripts start with
Task 3, clips with Task 4.

## Start

You need Windows 10 or 11. Open PowerShell in this folder.

```powershell
.\clipforge check    # lists missing programs and how to install them
.\clipforge setup    # installs packages, once
.\clipforge start    # starts everything and opens http://127.0.0.1:5173
```

`Ctrl+C` stops everything. If Windows asks `Terminate batch job (Y/N)?`, type `Y`.

| Command | What it does |
| --- | --- |
| `.\clipforge check` | Looks at the computer. Changes nothing. |
| `.\clipforge setup` | Installs packages. Run again after an update. |
| `.\clipforge start` | Starts Redis, updates the database, runs the app. |
| `.\clipforge test` | Runs every check and test. |
| `.\clipforge types` | Updates the TypeScript types after an API change. |
| `.\clipforge update-links` | Gets the newest yt-dlp when YouTube links stop working. |
| `.\clipforge run TOOL` | Runs a backend tool, for example `.\clipforge run alembic history`. |

Use these commands instead of calling `uv` directly. They keep the Python
environment in the data folder, outside OneDrive.

## Where things are

```text
backend/    Python: API, workers, database
frontend/   React: the page in the browser
scripts/    the commands above
```

Videos, database, logs and the Python environment are in `C:\ClipForgeData`.
Change this with `CLIPFORGE_DATA_DIR` in `.env`.

The API describes itself at http://127.0.0.1:8000/docs while the app runs.

## Your videos

| Folder in `C:\ClipForgeData` | What it holds |
| --- | --- |
| `projects\ID\source` | Your original video. It is never changed. |
| `projects\ID\work` | Files made from it: sound, preview, picture. They can be made again. |
| `tmp` | Files that are still being written. |

Delete projects in the app, not in this folder. The app also removes their rows
from the database.

Use YouTube links only for videos you own or have permission to use. ClipForge
never signs in, and it only fetches a link that you paste.
`CLIPFORGE_YOUTUBE_LINKS_ENABLED=false` switches links off.

## If something goes wrong

The status page names the broken part and what to do about it. Every process also
writes a log in `C:\ClipForgeData\logs`, one JSON object per line.

| Message | What to do |
| --- | --- |
| `Port 8000 is used by another program` | Close that program, or set `CLIPFORGE_API_PORT` in `.env`. |
| `Docker Desktop did not start in time` | Open Docker Desktop, wait until it is running, then start again. |
| `Redis is not running` on the status page | Start Docker Desktop. The workers reconnect on their own. |
| `ClipForge needs new packages` | Run `.\clipforge setup`. |
| `The download failed. YouTube changes often` | Stop ClipForge, run `.\clipforge update-links`, start again. |
| `YouTube wants a sign-in for this video` | Upload the file instead. ClipForge never signs in. |
| `EPERM` or `EBUSY` during setup | OneDrive is holding a file. Pause syncing and run setup again. |

## Licence

Apache 2.0. See `LICENSE`.
