#!/bin/bash
# Builds the React UI and packages everything for macOS with PyInstaller.
#   ./build.sh                  for this kind of Mac
#   ./build.sh apple-silicon    dist/WavReel-mac-apple-silicon.dmg
#   ./build.sh intel            dist/WavReel-mac-intel.dmg (also works on Apple silicon, through Rosetta)
#   ./build.sh all              both; needs Apple silicon
# Add --check to test each finished app; a window opens briefly.
set -euo pipefail
cd "$(dirname "$0")"

[ "$(uname -s)" = Darwin ] || { echo 'build.sh runs on macOS; use build.ps1 on Windows.' >&2; exit 1; }
# sysctl, because uname reports x86_64 in a Terminal that itself runs through Rosetta
if [ "$(sysctl -n hw.optional.arm64 2>/dev/null || true)" = 1 ]; then native=apple-silicon; else native=intel; fi

targets='' check=''
for arg in "$@"; do
    case "$arg" in
        apple-silicon|intel) targets="$targets $arg" ;;
        all) targets='apple-silicon intel' ;;
        --check) check=1 ;;
        *) echo "Unknown option: $arg" >&2; exit 1 ;;
    esac
done
targets=${targets:-$native}

for label in $targets; do
    if [ "$label" = apple-silicon ] && [ $native = intel ]; then
        echo 'The Apple silicon version can only be built on an Apple silicon Mac.' >&2; exit 1
    elif [ "$label" != $native ] && ! arch -x86_64 /usr/bin/true 2>/dev/null; then
        echo 'Building for Intel here needs Rosetta. Install it, then try again:' >&2
        echo '  softwareupdate --install-rosetta --agree-to-license' >&2; exit 1
    fi
done

# Python comes from uv rather than from this Mac: Homebrew's only runs on the macOS version it was
# installed on, and only on one kind of Mac.
export UV_PYTHON_INSTALL_DIR="$PWD/.python"
uv=$(command -v uv || true)
if [ -z "$uv" ]; then
    [ -x .tools/bin/uv ] || { python3 -m venv .tools && .tools/bin/python -m pip install --quiet uv; }
    uv=.tools/bin/uv
fi

ui_built=''
build() {
    label=$1
    case $label in
        apple-silicon) machine=arm64;  python=aarch64; download=arm64 ;;
        intel)         machine=x86_64; python=x86_64;  download=amd64 ;;
    esac
    echo "==== WavReel for $label ===="

    ff=ffmpeg
    [ $label = $native ] || ff=ffmpeg/$label
    if [ ! -x $ff/ffmpeg ] || [ ! -x $ff/ffprobe ]; then
        echo '== Downloading FFmpeg =='
        mkdir -p $ff
        for tool in ffmpeg ffprobe; do
            curl -fL --retry 3 -sS -o "$ff/$tool.zip" \
                "https://ffmpeg.martin-riedl.de/redirect/latest/macos/$download/release/$tool.zip"
            unzip -oq "$ff/$tool.zip" "$tool" -d $ff
            rm "$ff/$tool.zip"
            chmod +x "$ff/$tool"
        done
    fi
    lipo $ff/ffmpeg -verify_arch $machine || { echo "$ff/ffmpeg is not for $label" >&2; exit 1; }

    echo '== Preparing Python environment =='
    venv=.venv-$label
    [ -x $venv/bin/python ] ||
        "$uv" venv --quiet --seed --managed-python --python "cpython-3.13-macos-$python-none" $venv
    # --upgrade keeps yt-dlp current: sites change often and old versions stop working
    $venv/bin/python -m pip install --quiet --disable-pip-version-check --upgrade -r requirements.txt

    if [ -z "$ui_built" ]; then
        echo '== Generating icon =='
        $venv/bin/python assets/make_icon.py
        cp assets/icon.png ui/public/favicon.png
        cp assets/logo.svg ui/public/logo.svg

        echo '== Building UI =='
        (cd ui && { [ -d node_modules ] || npm install; } && npm run build)
        ui_built=1
    fi

    echo '== Packaging app =='
    WAVREEL_FFMPEG=$ff $venv/bin/python -m PyInstaller --noconfirm --clean --log-level WARN \
        --distpath "dist/$label" --workpath "build/$label" WavReel.spec
    app=dist/$label/WavReel.app
    codesign --verify --deep --strict "$app"
    lipo "$app/Contents/MacOS/WavReel" -verify_arch $machine
    # the newest macOS that any bundled program or library asks for
    needs=$(find "$app" -type f \( -perm +111 -o -name '*.dylib' -o -name '*.so' \) -print0 |
        xargs -0 -n1 otool -arch $machine -l 2>/dev/null |
        awk '/LC_VERSION_MIN_MACOSX/ {old=1} $1 == "minos" {print $2} old && $1 == "version" {print $2; old=0}' |
        sort -V | tail -1 || true)

    if [ -n "$check" ]; then
        echo '== Testing the finished app =='
        "$app/Contents/MacOS/WavReel" --self-check
    fi

    echo '== Creating disk image =='
    dmg="dist/WavReel-mac-$label.dmg"
    stage=$(mktemp -d)
    ditto "$app" "$stage/WavReel.app"
    ln -s /Applications "$stage/Applications"
    for try in 1 2 3; do        # hdiutil sometimes reports "Resource busy"
        hdiutil create -volname WavReel -srcfolder "$stage" -ov -format UDZO "$dmg" && break
        [ $try -lt 3 ] || exit 1
        sleep 5
    done
    rm -rf "$stage"
    summary="${summary:-}
Done: $PWD/$dmg (needs macOS ${needs:-unknown} or newer)"
}

for target in $targets; do build "$target"; done
echo "$summary"
