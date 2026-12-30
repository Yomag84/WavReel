#!/bin/bash
# Builds the React UI and packages everything as dist/WavReel-linux-x86_64.deb, for Debian, Ubuntu and relatives.
#   ./build.sh            needs python3 with venv, Node.js 20+, curl, xz and dpkg-deb; not root
#   ./build.sh --check    also tests the packaged app; needs its dependencies installed, and a window opens briefly
set -euo pipefail
cd "$(dirname "$0")"

check=''
case "${1:-}" in '') ;; --check) check=1 ;; *) echo "Unknown option: $1" >&2; exit 1 ;; esac
[ "$(uname -sm)" = 'Linux x86_64' ] || { echo 'build.sh runs on 64-bit Intel/AMD Linux.' >&2; exit 1; }
version=${WAVREEL_VERSION:-1.0.0}

if [ ! -x ffmpeg/ffmpeg ] || [ ! -x ffmpeg/ffprobe ]; then
    echo '== Downloading FFmpeg =='
    mkdir -p ffmpeg
    name=ffmpeg-n9.1-latest-linux64-gpl-9.1
    from=https://github.com/BtbN/FFmpeg-Builds/releases/download/latest
    curl -fL --retry 3 -sS -o "ffmpeg/$name.tar.xz" "$from/$name.tar.xz"
    curl -fL --retry 3 -sS "$from/checksums.sha256" | grep " $name.tar.xz\$" | (cd ffmpeg && sha256sum --check --quiet)
    tar -xJf "ffmpeg/$name.tar.xz" -C ffmpeg --strip-components=2 "$name/bin/ffmpeg" "$name/bin/ffprobe"
    rm "ffmpeg/$name.tar.xz"
fi

echo '== Building UI =='
(cd ui && { [ -d node_modules ] || npm ci; } && npm run build)

echo '== Collecting Python packages =='
[ -x .tools/bin/python ] || python3 -m venv .tools
.tools/bin/python -m pip install --quiet --disable-pip-version-check --upgrade pip packaging
root=build/deb app=build/deb/usr/lib/wavreel
rm -rf build
mkdir -p $app/ui $app/assets $root/DEBIAN $root/usr/bin $root/usr/share/{applications,doc/wavreel} \
    $root/usr/share/icons/hicolor/{256x256,scalable}/apps
# Only packages that work with every Python 3 from 3.11 on, so that one .deb fits several distributions.
# Brotli isn't one of those; it comes from the distribution.
.tools/bin/python packages.py > build/packages.txt
# proxy_tools is only published as source, so make its (pure Python) wheel first
.tools/bin/python -m pip wheel --quiet --disable-pip-version-check --no-deps -w build/wheels \
    "$(grep -i '^proxy.tools==' build/packages.txt)"
.tools/bin/python -m pip install --quiet --disable-pip-version-check --no-deps --no-compile --target $app/vendor --find-links build/wheels \
    --only-binary :all: --implementation cp --python-version 3.11 --abi abi3 --abi none \
    --platform manylinux2014_x86_64 --platform manylinux_2_17_x86_64 --platform any -r build/packages.txt
rm -rf $app/vendor/bin

echo '== Packaging =='
mkdir $app/backend $app/ffmpeg
cp backend/*.py $app/backend/
cp -r ui/dist $app/ui/dist
cp ffmpeg/ffmpeg ffmpeg/ffprobe $app/ffmpeg/
cp assets/icon.png $app/assets/
cp assets/icon.png $root/usr/share/icons/hicolor/256x256/apps/wavreel.png
cp assets/logo.svg $root/usr/share/icons/hicolor/scalable/apps/wavreel.svg
cp licenses/* $root/usr/share/doc/wavreel/
cp ../LICENSE $root/usr/share/doc/wavreel/copyright
cp linux/wavreel.desktop $root/usr/share/applications/
install -m 755 linux/wavreel $root/usr/bin/wavreel
install -m 755 linux/postinst linux/prerm $root/DEBIAN/
sed "s/@VERSION@/$version/; s/@SIZE@/$(du -sk $root/usr | cut -f1)/" linux/control > $root/DEBIAN/control
chmod -R u=rwX,go=rX $root
mkdir -p dist
deb=dist/WavReel-linux-x86_64.deb
dpkg-deb --root-owner-group -Zxz --build $root $deb

if [ -n "$check" ]; then
    echo '== Testing the packaged app =='
    rm -rf build/check
    dpkg-deb -x $deb build/check
    /usr/bin/python3 -s -E build/check/usr/lib/wavreel/backend/main.py --self-check
fi
echo "Done: $PWD/$deb"
