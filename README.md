# ClipForge AI

Turns long videos into short vertical clips, on your own computer. Free, no
watermark, no subscription.

**Status: Task 1 of 10.** The foundation runs: API, database, job queue, two
workers and a status page. Video features start with Task 2.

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

## If something goes wrong

The status page names the broken part and what to do about it. Every process also
writes a log in `C:\ClipForgeData\logs`, one JSON object per line.

| Message | What to do |
| --- | --- |
| `Port 8000 is used by another program` | Close that program, or set `CLIPFORGE_API_PORT` in `.env`. |
| `Docker Desktop did not start in time` | Open Docker Desktop, wait until it is running, then start again. |
| `Redis is not running` on the status page | Start Docker Desktop. The workers reconnect on their own. |
| `EPERM` or `EBUSY` during setup | OneDrive is holding a file. Pause syncing and run setup again. |

## Licence

Apache 2.0. See `LICENSE`.
