# -*- mode: python ; coding: utf-8 -*-
# Build with build.sh (builds the React UI first), or: pyinstaller WavReel.spec
import os

from PyInstaller.utils.hooks import collect_data_files

ffmpeg_dir = os.environ.get('WAVREEL_FFMPEG') or 'ffmpeg'
ffmpeg_files = [(f'{ffmpeg_dir}/{name}', 'ffmpeg') for name in ('ffmpeg', 'ffprobe')]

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

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='WavReel',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,      # GUI app: no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/icon.icns',
)

coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='WavReel')

version = os.environ.get('WAVREEL_VERSION') or '1.1.0'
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
