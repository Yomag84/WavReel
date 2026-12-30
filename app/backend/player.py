"""The built-in player: media details, subtitles, and a private local server the window plays from.

The window plays common files directly. Anything else (MKV, AVI, WMV, a second audio track...) is
converted while it plays: the page gets an HLS playlist covering the whole file, and FFmpeg makes
each four-second piece when it is needed, so seeking works everywhere straight away.
"""
import atexit
import ctypes
import functools
import json
import math
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import ffmpeg
import render
from engine import scan_folder

EXTENSIONS = ffmpeg.VIDEO_EXTENSIONS | ffmpeg.AUDIO_EXTENSIONS
PIECE = 4               # seconds in each converted piece
AHEAD, RESUME = 30, 15  # pause converting this many pieces ahead, and carry on when down to this many
# What Edge (WebView2) plays by itself: file type -> sound formats. Pictures are checked in _plays_directly.
DIRECT_AUDIO = {'.mp3': {'mp3'}, '.m4a': {'aac'}, '.m4b': {'aac'}, '.aac': {'aac'}, '.flac': {'flac'},
                '.wav': {'pcm_s16le', 'pcm_s24le', 'pcm_f32le', 'pcm_u8'},
                '.ogg': {'vorbis', 'opus'}, '.oga': {'vorbis', 'opus'}, '.opus': {'opus'}}
DIRECT_VIDEO = {'.mp4': {'aac', 'mp3', 'opus', 'flac'}, '.m4v': {'aac', 'mp3'}, '.mov': {'aac', 'mp3'},
                '.webm': {'vorbis', 'opus'}}
# never from the registry, where other programs can change them
TYPES = {'.mp3': 'audio/mpeg', '.m4a': 'audio/mp4', '.m4b': 'audio/mp4', '.aac': 'audio/aac', '.flac': 'audio/flac',
         '.wav': 'audio/wav', '.ogg': 'audio/ogg', '.oga': 'audio/ogg', '.opus': 'audio/ogg',
         '.mp4': 'video/mp4', '.m4v': 'video/mp4', '.mov': 'video/mp4', '.webm': 'video/webm',
         '.ts': 'video/mp2t', '.m3u8': 'application/vnd.apple.mpegurl'}
GPU_ENCODERS = {        # forced key frames must be complete restarts, or seeking to them shows garbage
    'nvidia': ['-c:v', 'h264_nvenc', '-preset', 'p3', '-rc', 'vbr', '-cq', '23', '-b:v', '0', '-forced-idr', '1'],
    'intel': ['-c:v', 'h264_qsv', '-preset', 'veryfast', '-global_quality', '23', '-forced_idr', '1'],
    'amd': ['-c:v', 'h264_amf', '-quality', 'speed', '-rc', 'cqp', '-qp_i', '21', '-qp_p', '23', '-forced_idr', '1'],
}
IMAGE_SUBTITLES = {'hdmv_pgs_subtitle', 'dvd_subtitle', 'dvb_subtitle', 'xsub'}


# ---- reading files --------------------------------------------------------

def _run(cmd, timeout=60, **options):
    return subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=ffmpeg.NO_WINDOW, **options)


def _hold(proc, paused):
    """Freeze or continue a running process."""
    if sys.platform == 'win32':
        ntdll = ctypes.windll.ntdll
        (ntdll.NtSuspendProcess if paused else ntdll.NtResumeProcess)(ctypes.c_void_p(int(proc._handle)))
    else:
        os.kill(proc.pid, signal.SIGSTOP if paused else signal.SIGCONT)


def _delete(folder):
    """Windows can't delete files that are still being sent, so try for a few seconds."""
    def work():
        for _ in range(12):
            shutil.rmtree(folder, ignore_errors=True)
            if not os.path.exists(folder):
                return
            time.sleep(0.25)
    threading.Thread(target=work).start()       # not a daemon: closing the app waits for it


def _fraction(text):
    try:
        a, _, b = str(text).partition('/')
        return float(a) / float(b or 1)
    except (ValueError, ZeroDivisionError):
        return 0.0


def _track_name(stream, number):
    tags = {k.lower(): v for k, v in (stream.get('tags') or {}).items()}
    language = tags.get('language', '')
    name = ' · '.join(p for p in (tags.get('title'), '' if language == 'und' else language.upper()) if p)
    return name or f'Track {number}'


def describe(path):
    """Everything the player shows or needs to know about a file."""
    out = _run([ffmpeg.FFPROBE, '-v', 'error', '-show_streams', '-show_format', '-show_chapters', '-of', 'json', path])
    data = json.loads(out.stdout.decode('utf-8', 'replace') or '{}')
    streams, fmt = data.get('streams') or [], data.get('format') or {}
    video = next((s for s in streams if s.get('codec_type') == 'video'
                  and not s.get('disposition', {}).get('attached_pic')), None)
    if video and os.path.splitext(path)[1].lower() in ffmpeg.AUDIO_EXTENSIONS:
        video = None        # cover art that isn't marked as such
    audio = [s for s in streams if s.get('codec_type') == 'audio']
    if not video and not audio:
        raise ValueError("This file has no picture or sound that can be played")
    try:
        duration = float(fmt.get('duration') or 0)
    except ValueError:
        duration = 0.0
    if not duration and audio:
        duration = ffmpeg._measure(path)
    tags = {}
    for source in ((audio[0].get('tags') if audio else None), fmt.get('tags')):
        tags.update({k.lower(): v for k, v in (source or {}).items()})

    chapters = []
    for i, c in enumerate(data.get('chapters') or []):
        title = (c.get('tags') or {}).get('title') or f'Chapter {i + 1}'
        chapters.append({'start': float(c.get('start_time') or 0), 'title': title})
    subtitles = []
    for i, s in enumerate(s for s in streams if s.get('codec_type') == 'subtitle'):
        if s.get('codec_name') not in IMAGE_SUBTITLES:
            subtitles.append({'id': f'track:{i}', 'label': _track_name(s, i + 1)})
    beside = render.find_subtitles(path)
    if beside:
        subtitles.insert(0, {'id': f'file:{beside}', 'label': os.path.basename(beside)})

    info = {
        'path': path, 'name': os.path.basename(path), 'duration': duration, 'video': bool(video),
        'title': tags.get('title') or '', 'artist': tags.get('artist') or '', 'album': tags.get('album') or '',
        'art': next((s['index'] for s in streams if s.get('disposition', {}).get('attached_pic')), None),
        'fps': 0, 'chapters': chapters, 'subtitles': subtitles,
        'audio': [{'id': i, 'label': _track_name(s, i + 1), 'codec': s.get('codec_name') or '',
                   'channels': s.get('channels') or 0} for i, s in enumerate(audio)],
    }
    details = [('Container', os.path.splitext(path)[1][1:].upper())]
    if video:
        info['fps'] = _fraction(video.get('avg_frame_rate')) or _fraction(video.get('r_frame_rate'))
        details += [('Video', (video.get('codec_name') or '').upper()),
                    ('Size', f'{video.get("width")} × {video.get("height")}'),
                    ('Frame rate', f'{info["fps"]:.3f}'.rstrip('0').rstrip('.') + ' fps' if info['fps'] else '')]
    if audio:
        a = audio[0]
        rate = float(a.get('sample_rate') or 0) / 1000
        details += [('Audio', (a.get('codec_name') or '').upper()), ('Sample rate', f'{rate:g} kHz' if rate else ''),
                    ('Channels', a.get('channel_layout') or str(a.get('channels') or ''))]
    if fmt.get('bit_rate'):
        details.append(('Bit rate', f'{int(fmt["bit_rate"]) // 1000:,} kbps'))
    info['details'] = [[k, v] for k, v in details if v]
    info['bytes'] = os.path.getsize(path)
    info['direct'] = _plays_directly(path, video, audio)
    return info


def _plays_directly(path, video, audio):
    ext = os.path.splitext(path)[1].lower()
    codec = audio[0].get('codec_name') if audio else None
    if not video:
        return codec in DIRECT_AUDIO.get(ext, ())
    kind, pixels = video.get('codec_name'), video.get('pix_fmt')
    if ext == '.webm':
        picture = kind in ('vp8', 'vp9', 'av1')
    else:       # HEVC needs help from the graphics card; the page notices when there is no picture
        picture = kind == 'h264' and pixels in ('yuv420p', 'yuvj420p') or kind in ('hevc', 'av1')
    return picture and codec in (None, *DIRECT_VIDEO.get(ext, ())) and ext in DIRECT_VIDEO


def _parse_vtt(text):
    def seconds(stamp):
        total = 0.0
        for part in stamp.replace(',', '.').split(':'):
            total = total * 60 + float(part)
        return total
    cues = []
    for block in re.split(r'\n\s*\n', text.replace('\r\n', '\n')):
        lines = block.strip().split('\n')
        at = next((i for i, line in enumerate(lines) if '-->' in line), None)
        if at is None:
            continue
        times = re.match(r'\s*([\d:.,]+)\s*-->\s*([\d:.,]+)', lines[at])
        words = re.sub(r'<[^>]*>|\{\\[^}]*\}', '', '\n'.join(lines[at + 1:])).strip()
        for code, char in (('&lt;', '<'), ('&gt;', '>'), ('&nbsp;', ' '), ('&lrm;', ''), ('&rlm;', ''), ('&amp;', '&')):
            words = words.replace(code, char)
        if times and words:
            cues.append([seconds(times[1]), seconds(times[2]), words])
    return sorted(cues, key=lambda c: c[0])


def subtitles(path, choice):
    """Cues of an embedded track ('track:0') or a subtitle file ('file:/...') as [start, end, text]."""
    kind, _, value = choice.partition(':')
    with tempfile.TemporaryDirectory(prefix='player_') as work:
        if kind == 'file':
            name = render._prepare_subtitles(value, work)       # sorts out text encodings and .lrc lyrics
            source, track = (os.path.join(work, name), 0) if name else (None, 0)
        else:
            source, track = path, int(value)
        if not source:
            return []
        run = _run([ffmpeg.FFMPEG, '-v', 'error', '-nostdin', '-i', source, '-map', f'0:s:{track}',
                    '-f', 'webvtt', 'pipe:1'], timeout=300)
    if run.returncode:
        raise ValueError('These subtitles could not be read')
    return _parse_vtt(run.stdout.decode('utf-8', 'replace'))


# ---- converting while playing ---------------------------------------------

class Stream:
    """One file being converted for playback. piece(n) returns the path of a piece, making it if needed."""

    def __init__(self, path, info, track, encoder):
        self.path, self.info, self.track, self.encoder = path, info, track, encoder
        self.count = max(1, math.ceil((info['duration'] - 0.1) / PIECE))
        self.dir = tempfile.mkdtemp(prefix='player_')
        self.lock = threading.Lock()
        self.proc, self.first, self.wanted, self.made, self.paused = None, 0, 0, 0, False
        self.closed = False
        threading.Thread(target=self._pace, daemon=True).start()

    def playlist(self):
        length = max(self.info['duration'], 0.1)
        lines = ['#EXTM3U', '#EXT-X-VERSION:3', f'#EXT-X-TARGETDURATION:{PIECE + 1}', '#EXT-X-MEDIA-SEQUENCE:0',
                 '#EXT-X-PLAYLIST-TYPE:VOD']
        for n in range(self.count):
            last = n == self.count - 1
            lines += [f'#EXTINF:{max(0.1, length - n * PIECE) if last else PIECE:.3f},', f'{n}.ts']
        return '\n'.join([*lines, '#EXT-X-ENDLIST', ''])

    def _file(self, n):
        return os.path.join(self.dir, f'{n}.ts')

    def _command(self, n):
        start = n * PIECE
        cmd = [ffmpeg.FFMPEG, '-v', 'error', '-nostdin', '-y', *(['-ss', str(start)] if start else []), '-i', self.path]
        if self.info['video']:
            cmd += ['-map', '0:V:0', '-vf', "bwdif=deint=interlaced,scale='if(gt(iw,ih),-2,min(1080,iw))':"
                    "'if(gt(iw,ih),min(1080,ih),-2)',scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p",
                    '-force_key_frames', f'expr:gte(t,n_forced*{PIECE})']
            if self.encoder:
                cmd += [*GPU_ENCODERS[self.encoder], '-g', '600']
            else:
                cmd += ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21', '-g', '600', '-sc_threshold', '0']
        if self.info['audio']:
            cmd += ['-map', f'0:a:{self.track}', '-c:a', 'aac', '-b:a', '192k', '-ac', '2', '-ar', '48000']
        return cmd + ['-sn', '-dn', '-map_chapters', '-1', '-max_muxing_queue_size', '2048',
                      '-output_ts_offset', str(start), '-f', 'hls', '-hls_time', str(PIECE), '-hls_list_size', '0',
                      '-hls_flags', 'temp_file', '-start_number', str(n),
                      '-hls_segment_filename', os.path.join(self.dir, '%d.ts'), os.path.join(self.dir, 'made.m3u8')]

    def _advance(self):
        while os.path.exists(self._file(self.made)):
            self.made += 1

    def _stop(self):
        if self.proc:
            ffmpeg.kill_tree(self.proc)
            self.proc.wait()
            self.proc = None

    def _signal(self, paused):
        if self.proc and self.proc.poll() is None and paused != self.paused:
            _hold(self.proc, paused)
            self.paused = paused

    def _pace(self):
        """Don't convert a whole film (and fill the disk) when only the start is watched."""
        while not self.closed:
            with self.lock:
                self._advance()
                lead = self.made - self.wanted
                if lead > AHEAD or lead < RESUME:
                    self._signal(lead > AHEAD)
            time.sleep(0.3)

    def piece(self, n):
        if not 0 <= n < self.count:
            return None
        with self.lock:
            if self.closed:
                return None
            self.wanted = n
            if not os.path.exists(self._file(n)):
                self._advance()
                working = self.proc and self.proc.poll() is None and self.first <= n <= self.made + 3
                if not working:
                    self._stop()
                    self.first = self.made = n
                    self.paused = False
                    self.errors = open(os.path.join(self.dir, 'errors.txt'), 'w')
                    self.proc = subprocess.Popen(self._command(n), stdout=subprocess.DEVNULL, stderr=self.errors,
                                                 creationflags=ffmpeg.NO_WINDOW)
                    self.errors.close()
                self._signal(False)
            proc, first = self.proc, self.first
        deadline = time.time() + 60
        while time.time() < deadline and not self.closed:
            ended = proc is None or proc.poll() is not None
            if os.path.exists(self._file(n)):
                return self._file(n)
            if ended and self.encoder and proc and proc.returncode and self.proc is proc:
                self.encoder = ''               # the graphics card refused this video: use the processor
                return self.piece(n)
            if ended or self.first != first:    # failed, or the viewer has jumped somewhere else
                return None
            time.sleep(0.03)
        return None

    def close(self):
        with self.lock:
            self.closed = True
            self._stop()
        _delete(self.dir)


# ---- the local server -----------------------------------------------------

class _Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    player = None       # set by Player

    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            self._answer()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True        # the player stopped reading, e.g. after a seek

    def _answer(self):
        path = self.path.split('?')[0].strip('/').split('/')
        if not secrets.compare_digest(path[0].encode(), self.player.token.encode()) or len(path) < 3:
            return self._send(404)
        kind, key, name = path[1], path[2], path[-1]
        if kind == 'file':
            source = self.player.files.get(key)
            return self._file(source) if source and os.path.isfile(source) else self._send(404)
        if kind == 'hls':
            stream = self.player.stream
            if not stream or os.path.basename(stream.dir) != key:
                return self._send(404)
            if name == 'index.m3u8':
                return self._send(200, stream.playlist().encode(), TYPES['.m3u8'])
            number = re.fullmatch(r'(\d+)\.ts', name)
            piece = stream.piece(int(number[1])) if number else None
            return self._file(piece) if piece else self._send(404)
        if kind in ('art', 'wave', 'frame'):
            source = self.player.files.get(key)
            data = source and self.player.picture(kind, source, name)
            return self._send(200, data, 'image/png' if kind == 'wave' else 'image/jpeg', 3600) if data else self._send(404)
        return self._send(404)

    def _head(self, status, length, mime, extra=()):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(length))
        self.send_header('Access-Control-Allow-Origin', '*')    # the page is served from another port
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()

    def _send(self, status, body=b'', mime='text/plain', age=0):
        self._head(status, len(body), mime, [('Cache-Control', f'max-age={age}' if age else 'no-store')])
        if self.command != 'HEAD':
            self.wfile.write(body)

    def _file(self, path):
        ext = os.path.splitext(path)[1].lower()
        mime = TYPES.get(ext) or 'application/octet-stream'
        with open(path, 'rb') as f:
            size = os.fstat(f.fileno()).st_size
            start, end, status = 0, size - 1, 200
            extra = [('Accept-Ranges', 'bytes'), ('Cache-Control', 'no-store')]
            wanted = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers.get('Range') or '')
            if wanted and (wanted[1] or wanted[2]):
                if wanted[1]:
                    start, end = int(wanted[1]), min(int(wanted[2] or size), size - 1)
                else:
                    start = max(0, size - int(wanted[2]))
                if start > end:
                    return self._head(416, 0, mime, [('Content-Range', f'bytes */{size}')])
                status = 206
                extra.append(('Content-Range', f'bytes {start}-{end}/{size}'))
            left = end - start + 1
            self._head(status, left, mime, extra)
            if self.command == 'HEAD':
                return
            f.seek(start)
            while left > 0:
                block = f.read(min(1 << 18, left))
                if not block:
                    self.close_connection = True
                    break
                self.wfile.write(block)
                left -= len(block)


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass        # connections dropped by the player are normal: it does so on every seek


class Player:
    def __init__(self):
        self.token = secrets.token_urlsafe(18)      # keeps other programs and web pages away from the files
        self.files, self.keys = {}, {}              # only files opened in the player are ever served
        self.stream, self.server = None, None
        self.lock = threading.Lock()
        self.pictures = functools.lru_cache(maxsize=400)(self._make_picture)
        atexit.register(self.stop)

    def _url(self, kind, path, name):
        with self.lock:
            if not self.server:
                handler = type('Handler', (_Handler,), {'player': self})
                self.server = _Server(('127.0.0.1', 0), handler)
                threading.Thread(target=self.server.serve_forever, daemon=True).start()
            if path not in self.keys:
                self.keys[path] = str(len(self.keys) + 1)
                self.files[self.keys[path]] = path
        return f'http://127.0.0.1:{self.server.server_port}/{self.token}/{kind}/{self.keys[path]}/{name}'

    def expand(self, paths, recursive=True):
        """Files and folders -> playlist entries."""
        found = []
        for p in paths or []:
            p = os.path.abspath(p)
            found += scan_folder(p, recursive, EXTENSIONS) if os.path.isdir(p) else [p] if os.path.isfile(p) else []
        return [{'path': p, 'name': os.path.basename(p), 'folder': os.path.dirname(p),
                 'video': os.path.splitext(p)[1].lower() in ffmpeg.VIDEO_EXTENSIONS} for p in dict.fromkeys(found)]

    def load(self, path, track=0, convert=False):
        """Get a file ready to play. Returns its details with a `url`, or {'error': text}."""
        try:
            self.stop()
            if not os.path.isfile(path):
                return {'error': 'File not found. It may have been moved or deleted.'}
            info = describe(path)
            info['converted'] = bool(convert or track or not info['direct'])
            if info['converted']:
                if not info['duration']:
                    return {'error': 'The length of this file could not be read, so it cannot be played'}
                gpus = ffmpeg.hardware_encoders() if info['video'] else {}
                encoder = next((gpu for gpu in GPU_ENCODERS if 'h264' in gpus.get(gpu, ())), '')
                stream = Stream(path, info, int(track or 0), encoder)
                with self.lock:
                    previous, self.stream = self.stream, stream
                if previous:
                    previous.close()
                base = self._url('file', path, 'x').rsplit('/', 3)[0]
                info['url'] = f'{base}/hls/{os.path.basename(stream.dir)}/index.m3u8'
            else:
                info['url'] = self._url('file', path, 'media' + os.path.splitext(path)[1].lower())
            if info['video']:
                info['frames'] = self._url('frame', path, '')
            else:
                info['wave'] = self._url('wave', path, 'wave.png')
                if info['art'] is not None or render.find_folder_art(path):
                    info['artwork'] = self._url('art', path, 'art.jpg')
            return info
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            return {'error': str(e) or 'This file could not be opened'}

    def stop(self):
        """Stop converting and delete the converted pieces."""
        with self.lock:
            stream, self.stream = self.stream, None
        if stream:
            stream.close()

    def picture(self, kind, path, name):
        try:
            return self.pictures(kind, path, name, os.path.getmtime(path)) or None
        except (OSError, ValueError, subprocess.SubprocessError):
            return None

    def _make_picture(self, kind, path, name, _changed):
        base = [ffmpeg.FFMPEG, '-v', 'error', '-nostdin']
        jpeg = ['-frames:v', '1', '-c:v', 'mjpeg', '-q:v', '4', '-f', 'image2pipe', 'pipe:1']
        if kind == 'wave':
            cmd = [*base, '-i', path, '-filter_complex', '[0:a:0]aformat=channel_layouts=mono,'
                   'showwavespic=s=1600x160:colors=white:scale=sqrt', '-frames:v', '1', '-c:v', 'png', '-f', 'image2pipe', 'pipe:1']
        elif kind == 'frame':
            cmd = [*base, '-ss', str(int(name)), '-i', path, '-map', '0:V:0', '-vf', 'scale=192:-2,format=yuvj420p', *jpeg]
        else:
            index = describe(path)['art']
            source = ['-i', path, '-map', f'0:{index}'] if index is not None else ['-i', render.find_folder_art(path)]
            cmd = [*base, *source, '-vf', "scale='min(900,iw)':-2,format=yuvj420p", *jpeg]
        return _run(cmd, timeout=180).stdout

    def snapshot(self, path, at, folder):
        """Save the picture at a moment as a full-size PNG. Returns its path."""
        os.makedirs(folder, exist_ok=True)
        at = max(0.0, float(at))
        stamp = f'{int(at) // 3600:02}.{int(at) // 60 % 60:02}.{int(at) % 60:02}'
        base = os.path.join(folder, f'{os.path.splitext(os.path.basename(path))[0]} {stamp}')
        dest, n = f'{base}.png', 1
        while os.path.exists(dest):
            dest, n = f'{base} ({n}).png', n + 1
        run = _run([ffmpeg.FFMPEG, '-v', 'error', '-nostdin', '-ss', f'{at:.3f}', '-i', path, '-map', '0:V:0',
                    '-frames:v', '1', dest])
        if run.returncode or not os.path.isfile(dest):
            raise ValueError('The picture could not be saved')
        return dest
