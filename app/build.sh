#!/bin/bash
# Builds the React UI and packages everything for macOS with PyInstaller.
# The result runs on the kind of Mac it is built on:
#   Apple silicon -> dist/WavReel-mac-apple-silicon.dmg
#   Intel         -> dist/WavReel-mac-intel.dmg
set -euo pipefail
cd "$(dirname "$0")"

[ "$(uname -s)" = Darwin ] || { echo 'build.sh runs on macOS; use build.ps1 on Windows.' >&2; exit 1; }
case "$(uname -m)" in
    arm64)  arch=arm64; label=apple-silicon ;;
    x86_64) arch=amd64; label=intel ;;
    *) echo "Unsupported Mac: $(uname -m)" >&2; exit 1 ;;
esac

if [ ! -x ffmpeg/ffmpeg ] || [ ! -x ffmpeg/ffprobe ]; then
    echo '== Downloading FFmpeg =='
    mkdir -p ffmpeg
    for tool in ffmpeg ffprobe; do
        curl -fL --retry 3 -sS -o "ffmpeg/$tool.zip" \
            "https://ffmpeg.martin-riedl.de/redirect/latest/macos/$arch/release/$tool.zip"
        unzip -oq "ffmpeg/$tool.zip" "$tool" -d ffmpeg
        rm "ffmpeg/$tool.zip"
        chmod +x "ffmpeg/$tool"
    done
fi
ffmpeg/ffmpeg -version | head -1

echo '== Preparing Python environment =='
py=.venv/bin/python
[ -x $py ] || python3 -m venv .venv
# --upgrade keeps yt-dlp current: sites change often and old versions stop working
$py -m pip install --quiet --upgrade -r requirements.txt

echo '== Generating icon =='
$py assets/make_icon.py
cp assets/icon.png ui/public/favicon.png
cp assets/logo.svg ui/public/logo.svg

echo '== Building UI =='
(cd ui && { [ -d node_modules ] || npm install; } && npm run build)

echo '== Packaging app =='
$py -m PyInstaller --noconfirm --clean WavReel.spec
codesign --verify --deep --strict dist/WavReel.app

echo '== Creating disk image =='
dmg="dist/WavReel-mac-$label.dmg"
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
ditto dist/WavReel.app "$stage/WavReel.app"
ln -s /Applications "$stage/Applications"
for try in 1 2 3; do        # hdiutil sometimes reports "Resource busy"
    hdiutil create -volname WavReel -srcfolder "$stage" -ov -format UDZO "$dmg" && break
    [ $try -lt 3 ] || exit 1
    sleep 5
done

echo "Done: $PWD/$dmg"
