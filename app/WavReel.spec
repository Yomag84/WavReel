# -*- mode: python ; coding: utf-8 -*-
# Build with build.ps1 (builds the React UI first), or: pyinstaller WavReel.spec
import glob
import os

from PyInstaller.utils.hooks import collect_data_files

ffmpeg_files = [(f, 'ffmpeg') for f in glob.glob('ffmpeg/*.exe') + glob.glob('ffmpeg/*.dll')]

a = Analysis(
    ['backend/main.py'],
    pathex=['backend'],
    binaries=ffmpeg_files,
    datas=[('ui/dist', 'ui'), ('licenses', 'licenses'), ('../LICENSE', 'licenses'), *collect_data_files('yt_dlp_ejs')],
    hiddenimports=['yt_dlp_ejs'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'PyQt5', 'PyQt6', 'PySide2', 'PySide6', 'cefpython3', 'gi'],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)

# WAVREEL_ONEDIR=1 -> a folder with the exe beside its files: much faster start-up, nothing to unpack.
# Default    -> one portable exe (unpacks ~180 MB to %TEMP% on every launch).
onedir = os.environ.get('WAVREEL_ONEDIR') == '1'

exe = EXE(
    pyz,
    a.scripts,
    *([] if onedir else [a.binaries, a.datas]),
    [],
    exclude_binaries=onedir,
    name='WavReel',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,          # UPX slows start-up and can corrupt the ffmpeg DLLs
    runtime_tmpdir=None,
    console=False,      # GUI app: no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/icon.ico',
)

if onedir:
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='WavReel')
