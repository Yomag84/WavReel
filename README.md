<p align="center"><img src="app/assets/logo.svg" width="96" alt="WavReel logo"></p>
<h1 align="center">WavReel</h1>
<p align="center">Turn video into audio, audio into video, and links into files. A desktop app for Linux.</p>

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
- MP4, MKV, MOV or WebM; hardware encoding on NVIDIA graphics cards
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

This is the Linux source. [Windows](https://github.com/Yomag84/WavReel/tree/main) and [Mac](https://github.com/Yomag84/WavReel/tree/mac) have their own; the three are kept separate and never merged.

`WavReel-linux-x86_64.deb` is tested on Ubuntu 24.04 and 26.04, on 64-bit Intel and AMD computers. Systems based on those, such as Linux Mint 22, and Debian 12 or newer should also work. In the folder you saved it to:

```bash
sudo apt install ./WavReel-linux-x86_64.deb
```

Then open WavReel from your apps, or run `wavreel`. To remove it: `sudo apt remove wavreel`.

## Build it

On one of the systems above, you need Python 3 with venv, Node.js 20+, curl and xz. FFmpeg is downloaded for you, unless you put your own `ffmpeg` and `ffprobe` in `app/ffmpeg/`.

```bash
cd app
./build.sh
```

The package is saved in `app/dist/`. After installing it, `wavreel --self-check` tests that everything works.

## Keeping downloads working

Video sites change often. If downloads stop working, build again to pick up the latest yt-dlp. Some YouTube formats also need Node.js or Deno installed on the computer running the app.

## Run from source

Install the package once, which brings in the system libraries, then:

```bash
cd app
(cd ui && npm install && npm run build)
PYTHONPATH=/usr/lib/wavreel/vendor python3 backend/main.py
```

Tests: `PYTHONPATH=/usr/lib/wavreel/vendor python3 -m unittest discover tests`

## How it is organised

| File in `app/backend` | Role |
| --- | --- |
| `main.py` | Window, and the functions the interface can call |
| `engine.py` | Job queue shared by all three pages |
| `extract.py`, `compose.py`, `download.py` | Video to audio, audio to video, and downloads |
| `player.py` | Player: file details, subtitles, and converting while playing |
| `render.py` | Builds the picture for audio to video |
| `encoders.py`, `ffmpeg.py` | Encoder settings; finding and running FFmpeg |
| `selfcheck.py` | `--self-check`, which tests an installed app |

The interface is in `app/ui` (React).

Built on [FFmpeg](https://ffmpeg.org) and [yt-dlp](https://github.com/yt-dlp/yt-dlp).

## Licence

The source code is under the [MIT licence](LICENSE). The `.deb` package includes FFmpeg and other GPL software, so that package as a whole is shared under the GPL, version 3. See [third-party licences](app/licenses/THIRD-PARTY.md).
