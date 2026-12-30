<p align="center"><img src="app/assets/logo.svg" width="96" alt="WavReel logo"></p>
<h1 align="center">WavReel</h1>
<p align="center">Turn video into audio, audio into video, and links into files. A desktop app for Windows, Mac and Linux.</p>

## Download

| Your computer | Download |
| --- | --- |
| Windows | [WavReel.exe](https://github.com/Yomag84/WavReel/releases/latest/download/WavReel.exe) |
| Mac with Apple silicon (M1 or newer) | [WavReel-mac-apple-silicon.dmg](https://github.com/Yomag84/WavReel/releases/download/v1.1.0-mac/WavReel-mac-apple-silicon.dmg) |
| Mac with Intel | [WavReel-mac-intel.dmg](https://github.com/Yomag84/WavReel/releases/download/v1.1.0-mac/WavReel-mac-intel.dmg) |
| Linux (Ubuntu 24.04 or newer, Intel or AMD) | [WavReel-linux-x86_64.deb](https://github.com/Yomag84/WavReel/releases/download/v1.1.0-linux/WavReel-linux-x86_64.deb) |

The Mac and Linux versions are still being published. If a link says "Not Found", that file isn't up yet; see [all releases](https://github.com/Yomag84/WavReel/releases).

## What it does

**Video to audio.** MP3, M4A, WAV, FLAC, Opus, OGG or the original track, for single files or whole folders. Audio that is already in the chosen format is copied without re-encoding.

**Audio to video.** Cover art, an image, a slideshow, a looping video, a gradient or a solid colour, with:
- bars, spectrum, waveform, spectrogram or stereo-scope visualizers
- titles filled in from each file's tags, lyrics and subtitles (`.lrc`, `.srt`, `.vtt`, `.ass`), a progress bar, elapsed time and a logo
- presets for YouTube, Shorts/Reels/TikTok and square or portrait posts, up to 4K
- MP4, MKV, MOV or WebM; NVIDIA, Intel or AMD encoding when available
- trimming, fades, volume and loudness levelling, with a live preview

**Download.** Paste links from YouTube, TikTok, Instagram, Facebook, X, Vimeo, Reddit and [many other sites](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Choose the quality (360p to 4K), audio only, subtitles and playlists. Only download videos you have the right to save, and follow each site's terms.

**Player.** Plays almost any video or audio file, including ones from the other pages:
- playlist with shuffle, repeat and automatic next; drop files or folders to add them
- frame previews, waveforms and chapters on the position bar; frame stepping; loop any section (A-B)
- 0.25× to 4× speed, volume, audio tracks, subtitles and lyrics with size and delay
- fit, fill, rotate, mirror and colour adjustments, full screen, and saving a frame as a picture
- keyboard shortcuts for everything, listed under Info

Formats the player can't open directly, such as MKV and AVI, are converted while they play; the file isn't changed.

## Install

**Windows.** Open `WavReel.exe`. There is nothing to install. Windows may warn that the publisher is unknown, because the app isn't code-signed.

**Mac.** Needs macOS 12 or newer. Open the disk image and drag WavReel to Applications. macOS blocks it the first time, because the app isn't signed with an Apple developer certificate: open it once, then go to System Settings > Privacy & Security and click **Open Anyway**. Apple menu > About This Mac shows which kind of Mac you have.

**Linux.** In the folder you saved the package to, run `sudo apt install ./WavReel-linux-x86_64.deb`, then open WavReel from your apps. Linux Mint 22 and Debian 12 or newer should also work.

Each version has its own source, kept separate: Windows here on `main`, [Mac](https://github.com/Yomag84/WavReel/tree/mac) and [Linux](https://github.com/Yomag84/WavReel/tree/linux).

## Build it (Windows)

You need Windows, Python 3.12+, Node.js 20+ and a shared build of [FFmpeg 7 or newer](https://www.gyan.dev/ffmpeg/builds/).

1. Copy `ffmpeg.exe`, `ffprobe.exe` and their DLLs into `app\ffmpeg\`.
2. Run the build:

```powershell
cd app
.\build.ps1          # one portable file: dist\WavReel.exe
.\build.ps1 -Folder  # a folder that starts faster: dist\WavReel\
```

To add a folder build to your Start menu and desktop, run `.\install.ps1`. `.\install.ps1 -Uninstall` removes it.

Video sites change often. If downloads stop working, build again to pick up the latest yt-dlp. Some YouTube formats also need Node.js or Deno installed on the computer running the app.

## Run from source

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
| `player.py` | Player: file details, subtitles, and converting while playing |
| `render.py` | Builds the picture for audio to video |
| `encoders.py`, `ffmpeg.py` | Encoder settings; finding and running FFmpeg |

The interface is in `app/ui` (React). `Video2Audio.py` is the original command-line version.

Built on [FFmpeg](https://ffmpeg.org) and [yt-dlp](https://github.com/yt-dlp/yt-dlp).

## Licence

The source code is under the [MIT licence](LICENSE). The packaged `WavReel.exe` includes FFmpeg and other GPL software, so that file as a whole is shared under the GPL, version 3. See [third-party licences](app/licenses/THIRD-PARTY.md).
