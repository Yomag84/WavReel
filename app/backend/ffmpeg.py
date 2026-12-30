"""Locating ffmpeg/ffprobe, reading media details, and process helpers."""
import json
import os
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

from encoders import HARDWARE

VIDEO_EXTENSIONS = {
    '.mp4', '.mkv', '.avi', '.mov', '.flv', '.wmv', '.webm', '.m4v', '.mpg',
    '.mpeg', '.ts', '.mts', '.m2ts', '.3gp', '.vob', '.ogv', '.f4v', '.asf',
}
AUDIO_EXTENSIONS = {
    '.mp3', '.m4a', '.aac', '.wav', '.flac', '.ogg', '.oga', '.opus', '.wma', '.aiff',
    '.aif', '.alac', '.ac3', '.eac3', '.amr', '.ape', '.mka', '.m4b', '.mp2', '.caf', '.wv', '.dts',
}

NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
EXE = '.exe' if sys.platform == 'win32' else ''

if sys.platform == 'darwin':
    # apps opened from Finder don't get the shell's PATH, so Homebrew's Node.js, Deno and FFmpeg would be missed
    os.environ['PATH'] = os.pathsep.join([os.environ.get('PATH', ''), '/opt/homebrew/bin', '/usr/local/bin'])


def _bin_dir():
    """Directory containing ffmpeg/ffprobe: bundled in the app, next to the app, or on PATH."""
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, 'ffmpeg')
    local = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'ffmpeg')
    if os.path.isfile(os.path.join(local, 'ffmpeg' + EXE)):
        return os.path.abspath(local)
    found = shutil.which('ffmpeg')
    return os.path.dirname(found) if found else ''


BIN_DIR = _bin_dir()
FFMPEG = os.path.join(BIN_DIR, 'ffmpeg' + EXE) if BIN_DIR else 'ffmpeg'
FFPROBE = os.path.join(BIN_DIR, 'ffprobe' + EXE) if BIN_DIR else 'ffprobe'


def probe(path):
    """Return (audio codec or None, duration seconds or 0)."""
    cmd = [FFPROBE, '-v', 'error', '-select_streams', 'a:0',
           '-show_entries', 'stream=codec_name:format=duration', '-of', 'json', path]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60,
                             creationflags=NO_WINDOW).stdout
        data = json.loads(out or '{}')
    except (subprocess.SubprocessError, ValueError, OSError):
        return None, 0
    streams = data.get('streams') or []
    codec = streams[0].get('codec_name') if streams else None
    try:
        duration = float(data.get('format', {}).get('duration', 0))
    except (TypeError, ValueError):
        duration = 0
    return codec, duration


def probe_audio(path):
    """Details needed to make a video from a track: codec, duration, tags, embedded artwork."""
    cmd = [FFPROBE, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', path]
    try:
        out = subprocess.run(cmd, capture_output=True, encoding='utf-8', errors='replace', timeout=60,
                             creationflags=NO_WINDOW).stdout
        data = json.loads(out or '{}')
    except (subprocess.SubprocessError, ValueError, OSError):
        data = {}
    streams = data.get('streams') or []
    audio = next((s for s in streams if s.get('codec_type') == 'audio'), None)
    fmt = data.get('format') or {}
    try:
        duration = float(fmt.get('duration') or 0)
    except ValueError:
        duration = 0
    tags = {}
    for source in ((audio or {}).get('tags'), fmt.get('tags')):   # Ogg/Opus keep tags on the stream
        tags.update({k.lower(): v for k, v in (source or {}).items()})
    # MP3/AAC without an index only report an estimate, so count the packets instead
    if audio and (not duration or os.path.splitext(path)[1].lower() in ('.mp3', '.aac')):
        duration = _measure(path) or duration
    art = next((s['index'] for s in streams
                if s.get('codec_type') == 'video' and s.get('disposition', {}).get('attached_pic')), None)
    return {'codec': audio.get('codec_name') if audio else None, 'duration': duration,
            'tags': tags, 'art': art}


def _measure(path):
    cmd = [FFMPEG, '-v', 'error', '-nostdin', '-i', path, '-map', '0:a:0', '-c', 'copy',
           '-f', 'null', '-progress', 'pipe:1', '-nostats', '-']
    try:
        out = subprocess.run(cmd, capture_output=True, encoding='utf-8', errors='replace', timeout=600,
                             creationflags=NO_WINDOW).stdout
    except (subprocess.SubprocessError, OSError):
        return 0
    times = [ln[12:] for ln in out.splitlines() if ln.startswith('out_time_us=')]
    return int(times[-1]) / 1e6 if times and times[-1].isdigit() else 0


_hardware = None
_hardware_lock = threading.Lock()


def hardware_encoders():
    """GPU encoders that really work here, found by encoding a few frames: {'nvidia': ['h264'], ...}"""
    global _hardware

    def works(pair):
        cmd = [FFMPEG, '-v', 'error', '-nostdin', '-f', 'lavfi', '-i', 'color=s=1280x720:d=0.2',
               '-pix_fmt', 'yuv420p', '-c:v', f'{pair[1]}_{HARDWARE[pair[0]]}',
               # constant quality needs Apple silicon; Intel Macs fail here and use the processor
               *(['-q:v', '60'] if pair[0] == 'apple' else []), '-f', 'null', '-']
        try:
            return subprocess.run(cmd, capture_output=True, timeout=20, creationflags=NO_WINDOW).returncode == 0
        except (subprocess.SubprocessError, OSError):
            return False

    with _hardware_lock:
        if _hardware is None:
            pairs = [(vendor, codec) for vendor in HARDWARE for codec in ('h264', 'hevc')]
            found = {}
            with ThreadPoolExecutor(3) as pool:
                for (vendor, codec), ok in zip(pairs, pool.map(works, pairs)):
                    if ok:
                        found.setdefault(vendor, []).append(codec)
            _hardware = found
        return _hardware


def kill_tree(proc):
    """Kill ffmpeg and any children (e.g. when ffmpeg on PATH is a launcher shim)."""
    if sys.platform == 'win32':
        subprocess.run(['taskkill', '/F', '/T', '/PID', str(proc.pid)],
                       capture_output=True, creationflags=NO_WINDOW)
    try:
        proc.kill()
    except OSError:
        pass


def silent_remove(path):
    try:
        os.remove(path)
    except OSError:
        pass
