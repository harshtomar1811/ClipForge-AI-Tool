# ClipForge AI

Turns long videos into short vertical clips, on your own computer. Free, no
watermark, no subscription.

**Status: Task 8 of 10.** You can add videos, by upload or by YouTube link, and
play them. ClipForge writes down every word with its time and speaker, in English,
Hindi or Hinglish. It suggests the best moments, with a score, a reason and
headlines. For a clip you accept, it finds out who speaks and plans a vertical
frame that follows this person. In the editor you trim the clip, delete words from the
text to cut them out of the video, and choose captions and a headline. ClipForge then
makes a finished MP4 file without a watermark. You plan when a clip appears: Instagram
and TikTok are posted for you, and posts for YouTube are prepared for your own upload.

## Start

You need Windows 10 or 11. Open PowerShell in this folder.

```powershell
.\clipforge check    # lists missing programs and how to install them
.\clipforge setup    # installs packages, once
.\clipforge models   # downloads the AI models, once, about 14 GB
.\clipforge start    # starts everything and opens http://127.0.0.1:5173
```

The language model runs in Ollama, a free program. Install it before `models`:

```powershell
winget install --exact --id Ollama.Ollama
```

`Ctrl+C` stops everything. If Windows asks `Terminate batch job (Y/N)?`, type `Y`.

| Command | What it does |
| --- | --- |
| `.\clipforge check` | Looks at the computer. Changes nothing. |
| `.\clipforge setup` | Installs packages. Run again after an update. |
| `.\clipforge start` | Starts Redis, updates the database, runs the app. |
| `.\clipforge models` | Downloads the AI models. `--list` shows what is installed. |
| `.\clipforge check-ai` | Tests the speech models on this computer and writes `reports\ai-check.md`. |
| `.\clipforge evaluate` | Compares speech models on the sentences you checked. Writes `reports\speech-models.md`. |
| `.\clipforge check-clips` | Tests the language model on sample talks and writes `reports\clips-check.md`. |
| `.\clipforge evaluate-clips` | Compares the suggestions with the moments you marked. Writes `reports\clip-suggestions.md`. |
| `.\clipforge check-framing` | Tests the vertical frame on drawn people and writes `reports\framing-check.md`. |
| `.\clipforge evaluate-framing` | Measures the frames of your own clips. Writes `reports\clip-framing.md`. |
| `.\clipforge check-render` | Tests finished videos: size, sound, captions, both encoders and speed. Writes `reports\render-check.md`. `--quick` leaves out 4K. |
| `.\clipforge test` | Runs every check and test. |
| `.\clipforge test-browser` | Tests the pages in Chromium and Firefox, with a video of its own. |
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
config/     settings you may change, such as the weights of the score
```

Videos, database, logs and the Python environment are in `C:\ClipForgeData`.
Change this with `CLIPFORGE_DATA_DIR` in `.env`.

The API describes itself at http://127.0.0.1:8000/docs while the app runs.

## Your videos

| Folder in `C:\ClipForgeData` | What it holds |
| --- | --- |
| `projects\ID\source` | Your original video. It is never changed. |
| `projects\ID\work` | Files made from it: sound, preview, picture, camera cuts. They can be made again. |
| `projects\ID\work\clips` | What ClipForge saw in each clip, and its check video. |
| `projects\ID\exports` | Your finished clips. Only you delete them. |
| `models` | The speech and topic models. Ollama keeps the language model in its own folder. |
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

## Finding clips

Open a transcript and choose **Find clips**. ClipForge measures every possible
clip, and the language model reads the most promising ones. The page **Generated
clips** shows the result.

| Name | Used for | Download | Licence |
| --- | --- | --- | --- |
| `qwen3.5:4b` | Rating clips and writing headlines, in Ollama | 3 to 4 GB | Apache 2.0 |
| `topics` | Finding where the topic changes | 0.5 GB | MIT |

- The score says how well a clip answers eight questions. It does not predict views.
- `config/highlights.toml` holds the usual weight of each question. **What matters
  most** on the page changes them for one search, without asking the model again.
- Without Ollama, clips are chosen by measured signals only. The page says so.
- Everything stays on this computer. ClipForge only talks to a local Ollama and
  refuses its cloud models.

To measure the suggestions, mark the moments you would publish with the star in the
transcript, in three videos with at least 8 moments each. Do this before you look at
the suggestions. Then search for clips and run `.\clipforge evaluate-clips`.

## The vertical frame

Accept a clip on the page **Generated clips**, open the tab **Accepted** and choose
**Frame**. ClipForge looks at the clip in five steps: camera cuts, faces, the way of
each face, who speaks, and where the vertical window should be. **Vertical frame**
then opens the clip.

| Name | Used for | Size | Licence |
| --- | --- | --- | --- |
| YuNet | Finding faces | 0.2 MB | MIT |
| LR-ASD, trained on AVA | Finding out whose mouth fits the sound | 3.4 MB | MIT |

Both come with ClipForge, so there is nothing to download. Their sources and
checksums are in `backend/src/clipforge/engines/vision/weights/README.md`.

- **One person:** the window follows the one who speaks. It only moves when the face
  leaves its comfortable middle, and it never slides across a camera cut.
- **Split screen:** two people above each other, when it is not clear who speaks or
  when both do.
- **Whole picture:** slides and screen recordings stay complete, over a blurred copy.
- **Please check** marks parts where ClipForge was not sure. Your own choices stay
  when you frame the clip again.
- ClipForge does not recognise faces. It never compares them with names or with other
  videos. *Speaker A* comes from the voice, in the transcript.
- **Check video** draws everything ClipForge saw into the picture.

## The editor

Open the tab **Accepted** on the page **Generated clips** and choose **Edit** below a
framed clip. Everything is saved by itself, and **Undo** goes back 300 steps.

- **Text:** click a word to jump there. Select words and press `Delete`, and they
  disappear from the video. Double-click a word to correct it.
- **Timeline:** drag the two borders to trim. They snap to the gaps between words. Hold
  `Alt` to place them freely. Red pieces are cut out: click one, then **Put back**.
- **Captions** and **Style:** three styles, and your own. The word that is being spoken
  stands out. The headline stands at the top, for the first seconds or the whole clip.
- **Cuts:** long pauses become short ones, and "um" goes where nobody will hear the cut.
  Every piece has its own switch. Words such as "basically" are only suggested.
- **Crop:** who is in the picture, for each part of the clip.
- **Export:** 1080 x 1920 or 2160 x 3840. *Fast* uses the graphics card, *Best* the
  processor. The page says how much your video is enlarged. Enlarging cannot bring back
  detail that the original does not have.

The preview is drawn by the browser from a smaller copy of your video. The button with
the eye shows one **exact picture**, drawn by FFmpeg as in the finished clip. The even
loudness of -14 LUFS can only be heard in the finished file.

The keyboard button at the top lists all keys. On a window below 1024 pixels you can
look, choose and export, but not trim.

To export several clips, choose them on the page **Generated clips**. If one fails, the
others go on. Each export belongs to a version of your choices, and versions never
change. **Versions** in the tab **Export** brings an old one back.

| Font | Used in | Licence |
| --- | --- | --- |
| Poppins | Captions *Bold* | SIL Open Font License 1.1 |
| Mukta | Captions *Calm* | SIL Open Font License 1.1 |
| Baloo 2 | Captions *Spotlight* | SIL Open Font License 1.1 |

All three draw English, Hinglish and Hindi. They come with ClipForge, in
`backend/src/clipforge/engines/edit/fonts`.

## Publishing

Open **Scheduled posts**, or press **Post** beside a finished export. Write a text,
choose a time, look at everything once more, and approve it. Nothing is sent without
your approval, and a changed post needs a new one.

| Platform | How it works | What you need |
| --- | --- | --- |
| YouTube | ClipForge prepares file, title and text. You upload it and paste the link. | Nothing |
| Instagram | ClipForge posts a Reel. | A professional account that is connected to a Facebook Page, and a free app at Meta |
| TikTok | ClipForge posts a video. | A free app at TikTok. Until TikTok has checked it, only you can see the posts, and your account must be private while it posts |

Why YouTube is different: ClipForge can fetch videos from pasted YouTube links, and
YouTube does not allow such an app to upload through its interface as well.

- **Setting up:** the page **Connected accounts** says which lines are missing in `.env`,
  and which address to enter at Meta or TikTok. Never share the two secrets.
- **Your sign-in:** you sign in on the platform's own page. ClipForge gets a key (token)
  for your account. It is encrypted in the database, and the key that opens it lies in the
  Credential Manager of Windows. **Disconnect** gives the permission back.
- **The computer must be on** at the planned time, and ClipForge must be running. A post
  that is more than 15 minutes late is not sent. ClipForge asks you instead.
- **Never twice:** after a lost connection or a crash, ClipForge first asks the platform
  how far the post came. If there is no clear answer, it asks you to look, and does not
  send it again.
- Only post videos that belong to you, or that you have permission to post.

## Without a graphics card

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
| `Ollama is not running` | Open Ollama from the Start menu. Then search again. |
| `Ollama ... is older than 0.31.2` | Run `winget upgrade --exact --id Ollama.Ollama`. |
| `The language model qwen3.5:4b is not installed` | Run `.\clipforge models language`. |
| `Ollama did not use your graphics card` | Quit Ollama with the icon beside the clock, wait a moment, and open it again. |
| The wrong person is in the vertical picture | Choose the right one below the video. **Cut here** divides a part first. |
| `The graphics card cannot make videos now` in an export | The clip is fine, it was made on the processor. Update the NVIDIA driver to use the graphics card. |
| `No such filter: 'ass'` or `'zscale'` | Your FFmpeg is a small build. Run `winget install --exact --id Gyan.FFmpeg`. |
| A caption shows a wrong word | Double-click the word in the editor and correct it, then export again. |
| `No Instagram account was found` | It must be a professional account that is connected to a Facebook Page. Select this Page when you sign in. |
| `your TikTok account must be private while you post` | TikTok has not checked your app. In TikTok, choose Settings, Privacy, Private account. |
| `Instagram does not say if this post exists` | Open Instagram and look. Then press **Yes, it is there** or **No, it is not there**. |
| `Connect the account again` | The sign-in has ended. Open **Connected accounts** and connect it once more. |
| `This clip was changed in another tab` | The same clip is open twice. Choose which changes you want to keep. |
| `EPERM` or `EBUSY` during setup | OneDrive is holding a file. Pause syncing and run setup again. |

## Licence

Apache 2.0. See `LICENSE`.
