# -*- mode: python ; coding: utf-8 -*-
# Build with build.ps1 or build.sh (builds the React UI first), or: pyinstaller WavReel.spec
import glob
import os
import sys

from PyInstaller.utils.hooks import collect_data_files

MAC = sys.platform == 'darwin'
ffmpeg_dir = os.environ.get('WAVREEL_FFMPEG') or 'ffmpeg'
ffmpeg_names = ['ffmpeg', 'ffprobe'] if MAC else ['*.exe', '*.dll']
ffmpeg_files = [(f, 'ffmpeg') for n in ffmpeg_names for f in glob.glob(f'{ffmpeg_dir}/{n}')]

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
# macOS     -> WavReel.app, which is always a folder.
onedir = MAC or os.environ.get('WAVREEL_ONEDIR') == '1'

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
    icon='assets/icon.icns' if MAC else 'assets/icon.ico',
)

if onedir:
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='WavReel')

if MAC:
    version = os.environ.get('WAVREEL_VERSION') or '1.0.0'
    why = 'WavReel reads the media you add and saves the converted files.'
    app = BUNDLE(
        coll,
        name='WavReel.app',
        icon='assets/icon.icns',
        bundle_identifier='io.github.yomag84.wavreel',
        version=version,
        info_plist={
            'CFBundleVersion': version,
            'LSMinimumSystemVersion': '12.0',
            'LSApplicationCategoryType': 'public.app-category.video',
            'NSHighResolutionCapable': True,
            'NSAppTransportSecurity': {'NSAllowsLocalNetworking': True},    # the interface is served from 127.0.0.1
            'NSDesktopFolderUsageDescription': why,
            'NSDocumentsFolderUsageDescription': why,
            'NSDownloadsFolderUsageDescription': why,
            'NSRemovableVolumesUsageDescription': why,
            'NSNetworkVolumesUsageDescription': why,
        },
    )
