<p align="center"><img src="app/assets/logo.svg" width="96" alt="WavReel logo"></p>
<h1 align="center">WavReel</h1>
<p align="center">Turn video into audio, audio into video, and links into files. A desktop app for Windows and Mac.</p>

## What it does

**Video to audio.** MP3, M4A, WAV, FLAC, Opus, OGG or the original track, for single files or whole folders. Audio that is already in the chosen format is copied without re-encoding.

**Audio to video.** Cover art, an image, a slideshow, a looping video, a gradient or a solid colour, with:
- bars, spectrum, waveform, spectrogram or stereo-scope visualizers
- titles filled in from each file's tags, lyrics and subtitles (`.lrc`, `.srt`, `.vtt`, `.ass`), a progress bar, elapsed time and a logo
- presets for YouTube, Shorts/Reels/TikTok and square or portrait posts, up to 4K
- MP4, MKV, MOV or WebM; NVIDIA, Intel, AMD or Apple silicon encoding when available
- trimming, fades, volume and loudness levelling, with a live preview

**Download.** Paste links from YouTube, TikTok, Instagram, Facebook, X, Vimeo, Reddit and [many other sites](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Choose the quality (360p to 4K), audio only, subtitles and playlists. Only download videos you have the right to save, and follow each site's terms.

## Install on Windows

Download `WavReel.exe` from the [latest release](https://github.com/Yomag84/WavReel/releases/latest) and open it. There is nothing to install. Windows may warn that the publisher is unknown, because the app isn't code-signed.

## Install on a Mac

There is one disk image for each kind of Mac (Apple menu > About This Mac shows which you have):

- `WavReel-mac-apple-silicon.dmg` for M1 and newer
- `WavReel-mac-intel.dmg` for Intel

Both need macOS 12 or newer. Open the image and drag WavReel to Applications. The app isn't signed with an Apple developer certificate, so macOS blocks it the first time: open it once, then go to System Settings > Privacy & Security and click **Open Anyway**.

## Build it on Windows

You need Windows, Python 3.12+, Node.js 20+ and a shared build of [FFmpeg 7 or newer](https://www.gyan.dev/ffmpeg/builds/).

1. Copy `ffmpeg.exe`, `ffprobe.exe` and their DLLs into `app\ffmpeg\`.
2. Run the build:

```powershell
cd app
.\build.ps1          # one portable file: dist\WavReel.exe
.\build.ps1 -Folder  # a folder that starts faster: dist\WavReel\
```

To add a folder build to your Start menu and desktop, run `.\install.ps1`. `.\install.ps1 -Uninstall` removes it.

## Build it on a Mac

You need Python 3.12+ and Node.js 20+. FFmpeg is downloaded for you, unless you put your own `ffmpeg` and `ffprobe` in `app/ffmpeg/`.

```bash
cd app
./build.sh               # for this kind of Mac
./build.sh all --check   # Apple silicon and Intel, testing each one (needs an Apple silicon Mac)
```

The disk images are saved in `app/dist/`. Apple silicon Macs build the Intel version through Rosetta.

GitHub builds and tests both kinds after every push that changes the app: open the latest run of **macOS build** under Actions and download them from its Artifacts. Pushing a tag such as `v1.0.0` also publishes them as a release.

## Keeping downloads working

Video sites change often. If downloads stop working, build again to pick up the latest yt-dlp. Some YouTube formats also need Node.js or Deno installed on the computer running the app.

## Run from source

On Windows (on a Mac, use `.venv/bin/` in place of `.venv\Scripts\`, and `/` in paths):

```powershell
cd app
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
cd ui; npm install; npm run build; cd ..
.venv\Scripts\python backend\main.py
```

Tests: `.venv\Scripts\python -m unittest discover tests`

## How it is organised

| File in `app/backend` | Role |
| --- | --- |
| `main.py` | Window, and the functions the interface can call |
| `engine.py` | Job queue shared by all three pages |
| `extract.py`, `compose.py`, `download.py` | Video to audio, audio to video, and downloads |
| `render.py` | Builds the picture for audio to video |
| `encoders.py`, `ffmpeg.py` | Encoder settings; finding and running FFmpeg |
| `selfcheck.py` | `--self-check`, which tests a finished build |

The interface is in `app/ui` (React). `Video2Audio.py` is the original command-line version.

Built on [FFmpeg](https://ffmpeg.org) and [yt-dlp](https://github.com/yt-dlp/yt-dlp).

## Licence

The source code is under the [MIT licence](LICENSE). The packaged `WavReel.exe` includes FFmpeg and other GPL software, so that file as a whole is shared under the GPL, version 3. See [third-party licences](app/licenses/THIRD-PARTY.md).
