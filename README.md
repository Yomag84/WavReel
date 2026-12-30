<p align="center"><img src="app/assets/logo.svg" width="96" alt="WavReel logo"></p>
<h1 align="center">WavReel</h1>
<p align="center">Turn video into audio, audio into video, and links into files. A desktop app for Mac.</p>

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
- MP4, MKV, MOV or WebM; hardware encoding on Apple silicon
- trimming, fades, volume and loudness levelling, with a live preview

**Download.** Paste links from YouTube, TikTok, Instagram, Facebook, X, Vimeo, Reddit and [many other sites](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Choose the quality (360p to 4K), audio only, subtitles and playlists. Only download videos you have the right to save, and follow each site's terms.

**Player.** Plays almost any video or audio file, including ones from the other pages:
- playlist with shuffle, repeat and automatic next; drop files or folders to add them
- frame previews, waveforms and chapters on the position bar; frame stepping; loop any section (A-B)
- 0.25× to 4× speed, volume, audio tracks, subtitles and lyrics with size and delay
- fit, fill, rotate, mirror and colour adjustments, full screen, and saving a frame as a picture
- keyboard shortcuts for everything, listed under Info

Formats macOS can't play itself, such as MKV and AVI, are converted while they play; the file isn't changed.

## Install

This is the Mac source. [Windows](https://github.com/Yomag84/WavReel/tree/main) and [Linux](https://github.com/Yomag84/WavReel/tree/linux) have their own; the three are kept separate and never merged.

There is one disk image for each kind of Mac (Apple menu > About This Mac shows which you have):

- `WavReel-mac-apple-silicon.dmg` for M1 and newer
- `WavReel-mac-intel.dmg` for Intel

Both need macOS 12 or newer. Open the image and drag WavReel to Applications. The app isn't signed with an Apple developer certificate, so macOS blocks it the first time: open it once, then go to System Settings > Privacy & Security and click **Open Anyway**.

## Build it

You need Python 3.12+ and Node.js 20+. FFmpeg is downloaded for you, unless you put your own `ffmpeg` and `ffprobe` in `app/ffmpeg/`.

```bash
cd app
./build.sh               # for this kind of Mac
./build.sh all --check   # Apple silicon and Intel, testing each one (needs an Apple silicon Mac)
```

The disk images are saved in `app/dist/`. Apple silicon Macs build the Intel version through Rosetta.

GitHub builds and tests both kinds after every push to `mac` that changes the app: open the latest run of **macOS build** under Actions and download them from its Artifacts. Pushing a tag such as `v1.1.0-mac` also publishes them as a release.

## Keeping downloads working

Video sites change often. If downloads stop working, build again to pick up the latest yt-dlp. Some YouTube formats also need Node.js or Deno installed on the computer running the app.

## Run from source

```bash
cd app
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
(cd ui && npm install && npm run build)
.venv/bin/python backend/main.py
```

Tests: `.venv/bin/python -m unittest discover tests`

## How it is organised

| File in `app/backend` | Role |
| --- | --- |
| `main.py` | Window, and the functions the interface can call |
| `engine.py` | Job queue shared by all three pages |
| `extract.py`, `compose.py`, `download.py` | Video to audio, audio to video, and downloads |
| `player.py` | Player: file details, subtitles, and converting while playing |
| `render.py` | Builds the picture for audio to video |
| `encoders.py`, `ffmpeg.py` | Encoder settings; finding and running FFmpeg |
| `selfcheck.py` | `--self-check`, which tests a finished build |

The interface is in `app/ui` (React).

Built on [FFmpeg](https://ffmpeg.org) and [yt-dlp](https://github.com/yt-dlp/yt-dlp).

## Licence

The source code is under the [MIT licence](LICENSE). The packaged `WavReel.app` includes FFmpeg and other GPL software, so that file as a whole is shared under the GPL, version 3. See [third-party licences](app/licenses/THIRD-PARTY.md).
