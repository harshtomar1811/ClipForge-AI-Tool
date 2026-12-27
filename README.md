# ClipForge AI

Turns long videos into short vertical clips, on your own computer. Free, no
watermark, no subscription.

**Status: Task 3 of 10.** You can add videos, by upload or by YouTube link, and
play them. ClipForge writes down every word with its time and speaker, in English,
Hindi or Hinglish. You can correct the text and export it. Clips start with Task 4.

## Start

You need Windows 10 or 11. Open PowerShell in this folder.

```powershell
.\clipforge check    # lists missing programs and how to install them
.\clipforge setup    # installs packages, once
.\clipforge models   # downloads the speech models, once, about 10 GB
.\clipforge start    # starts everything and opens http://127.0.0.1:5173
```

`Ctrl+C` stops everything. If Windows asks `Terminate batch job (Y/N)?`, type `Y`.

| Command | What it does |
| --- | --- |
| `.\clipforge check` | Looks at the computer. Changes nothing. |
| `.\clipforge setup` | Installs packages. Run again after an update. |
| `.\clipforge start` | Starts Redis, updates the database, runs the app. |
| `.\clipforge models` | Downloads the speech models. `--list` shows what is installed. |
| `.\clipforge check-ai` | Tests the speech models on this computer and writes `reports\ai-check.md`. |
| `.\clipforge evaluate` | Compares speech models on the sentences you checked. Writes `reports\speech-models.md`. |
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
| `models` | The speech models. |
| `tmp` | Files that are still being written. |

Delete projects in the app, not in this folder. The app also removes their rows
from the database.

Use YouTube links only for videos you own or have permission to use. ClipForge
never signs in, and it only fetches a link that you paste.
`CLIPFORGE_YOUTUBE_LINKS_ENABLED=false` switches links off.

## Speech models

All models run on this computer. The internet is only used to download them, into
`C:\ClipForgeData\models`.

| Name | Used for | Download | Licence |
| --- | --- | --- | --- |
| `turbo` | English, and finding out the language | 1.6 GB | MIT |
| `hindi` | Hindi in Devanagari | 6.2 GB | Apache 2.0 |
| `hinglish` | Hinglish in Roman letters | 1.6 GB | Apache 2.0 |
| `speakers` | Telling speakers apart | under 0.1 GB | CC BY 4.0 |

The `speakers` model is free, but you must ask for access once:

1. Create a free account at https://huggingface.co and sign in.
2. Open https://huggingface.co/pyannote/speaker-diarization-community-1 and accept
   the conditions.
3. Create a key of the type **Read** at https://huggingface.co/settings/tokens.
4. Put it in `.env`, as `CLIPFORGE_HUGGINGFACE_TOKEN=hf_...`. Never share this key.
5. Run `.\clipforge models`.

Without it, everything still works, but all text belongs to one speaker.

`CLIPFORGE_AI_DEVICE=cpu` in `.env` switches the graphics card off. That is much
slower. When the graphics card runs out of memory, ClipForge does this by itself.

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
| `The speech model for this choice is not installed yet` | Run `.\clipforge models`. |
| The transcript used the processor, not the graphics card | Run `.\clipforge setup`, then read the line `Speech models` on the status page. |
| `The graphics card ran out of memory` in the notes of a transcript | Close games and other programs that use the graphics card. |
| `EPERM` or `EBUSY` during setup | OneDrive is holding a file. Pause syncing and run setup again. |

## Licence

Apache 2.0. See `LICENSE`.
