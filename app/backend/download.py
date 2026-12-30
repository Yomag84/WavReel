"""Link -> file: social media and web video downloads, using yt-dlp."""
import copy
import glob
import os
import re
import shutil
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from engine import Engine, Job
from ffmpeg import BIN_DIR

HEIGHTS = {'2160', '1440', '1080', '720', '480', '360'}
AUDIO_FORMATS = {       # id -> source streams to prefer, so most downloads need no re-encoding
    'original': 'ba/b', 'mp3': 'ba[acodec^=mp3]/ba/b', 'm4a': 'ba[ext=m4a]/ba[acodec^=mp4a]/ba/b',
    'opus': 'ba[acodec=opus]/ba/b', 'flac': 'ba/b', 'wav': 'ba/b',
}
AUDIO_EXTENSIONS = ('mp3', 'm4a', 'opus', 'ogg', 'aac', 'flac', 'wav', 'webm', 'mka')
THUMBNAIL_OK = {'mp3', 'm4a', 'opus', 'flac', 'mp4', 'mkv'}
INFO_MAX_AGE = 20 * 60  # media links expire, so older lookups are repeated

DEFAULTS = {
    'kind': 'video', 'quality': '1080', 'container': 'mp4', 'compat': True, 'fps60': True,
    'audioFormat': 'mp3', 'audioBitrate': '192', 'playlistLimit': 50,
    'subtitles': 'off', 'subtitleLangs': 'en', 'autoCaptions': False,
    'thumbnail': True, 'metadata': True, 'addUploader': False, 'speedLimit': 0,
    'signIn': 'none', 'cookieFile': '',
}


class _Quiet:
    """yt-dlp logger that remembers the last error instead of printing."""

    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): pass


def parse_links(text):
    """Every distinct http(s) link in pasted text, in order."""
    links = re.findall(r'https?://[^\s<>"\']+', text or '')
    return list(dict.fromkeys(link.rstrip('.,;)') for link in links))


def clean_error(error):
    text = re.sub(r'\x1b\[[\d;]*m', '', str(error))
    text = re.sub(r'^ERROR:\s*', '', text).split('; please report this issue')[0]
    text = re.sub(r'^\[[^\]]+\]\s*(\S+:\s)?', '', text).strip().splitlines()
    return text[0] if text else 'Download failed'


def _base_options(o):
    opts = {
        'quiet': True, 'no_warnings': True, 'noprogress': True, 'logger': _Quiet(), 'color': 'never',
        'ffmpeg_location': BIN_DIR or None, 'socket_timeout': 20, 'retries': 5, 'fragment_retries': 5,
        # YouTube needs a JavaScript engine for some formats; any of these is used when installed
        'js_runtimes': {'deno': {}, 'node': {}, 'bun': {}},
    }
    if o['signIn'] == 'firefox':
        opts['cookiesfrombrowser'] = ('firefox',)
    elif o['signIn'] == 'file' and o['cookieFile']:
        opts['cookiefile'] = o['cookieFile']
    return opts


def format_options(o):
    """yt-dlp options that pick the streams and turn them into the requested file."""
    post = []
    if o['kind'] == 'audio':
        fmt = o['audioFormat'] if o['audioFormat'] in AUDIO_FORMATS else 'mp3'
        opts = {'format': AUDIO_FORMATS[fmt]}
        post.append({'key': 'FFmpegExtractAudio', 'preferredcodec': 'best' if fmt == 'original' else fmt,
                     'preferredquality': str(o['audioBitrate'])})
        ext = None if fmt == 'original' else fmt
    else:
        ext = o['container'] if o['container'] in ('mp4', 'mkv') else 'mp4'
        sort = []
        if o['quality'] == 'smallest':
            sort += ['+size', '+br', '+res']
        else:
            # "res" is the shorter side, so upright videos get the quality their name promises
            sort.append(f'res:{o["quality"]}' if o['quality'] in HEIGHTS else 'res')
            sort.append('fps' if o['fps60'] else 'fps:30')
            if o['compat']:
                sort += ['vcodec:h264', 'acodec:aac']
        opts = {'format': 'bv/bv*' if o['kind'] == 'mute' else 'bv*+ba/b', 'format_sort': sort,
                'merge_output_format': ext}
        post.append({'key': 'FFmpegVideoRemuxer', 'preferedformat': ext})

    if o['kind'] == 'video' and o['subtitles'] != 'off':
        langs = [s for s in re.split(r'[\s,]+', o['subtitleLangs']) if s] or ['en']
        opts.update(writesubtitles=True, writeautomaticsub=bool(o['autoCaptions']), subtitleslangs=langs)
        post.append({'key': 'FFmpegSubtitlesConvertor', 'format': 'srt', 'when': 'before_dl'})
        if o['subtitles'] == 'embed':
            post.append({'key': 'FFmpegEmbedSubtitle', 'already_have_subtitle': False})
    if o['metadata']:
        post.append({'key': 'FFmpegMetadata', 'add_metadata': True, 'add_chapters': True})
    if o['thumbnail'] and ext in THUMBNAIL_OK:
        opts['writethumbnail'] = True
        post.append({'key': 'FFmpegThumbnailsConvertor', 'format': 'jpg', 'when': 'before_dl'})
        post.append({'key': 'EmbedThumbnail', 'already_have_thumbnail': False})
    opts['postprocessors'] = post
    return opts, ext


class DownloadJob(Job):
    __slots__ = ('title', 'detail', 'info', 'info_at')

    def __init__(self, job_id, url, title=''):
        super().__init__(job_id, url, None, 0)
        self.title, self.detail = title or url, url
        self.info, self.info_at = None, 0.0

    def to_dict(self):
        return {**super().to_dict(), 'name': self.title, 'folder': self.detail}


def describe(info):
    """'YouTube · Channel · 3:25 · up to 1080p'"""
    parts = [info.get('extractor_key') or '', info.get('uploader') or info.get('channel') or '']
    if info.get('duration'):
        m, s = divmod(int(info['duration']), 60)
        h, m = divmod(m, 60)
        parts.append(f'{h}:{m:02}:{s:02}' if h else f'{m}:{s:02}')
    sizes = [min(f['width'], f['height']) if f.get('width') else f['height']
             for f in info.get('formats') or [] if f.get('height') and f.get('vcodec') != 'none']
    if sizes:
        parts.append(f'up to {max(sizes)}p')
    return ' · '.join(p for p in parts if p)


class DownloadEngine(Engine):
    def __init__(self):
        super().__init__()
        self._lookups = ThreadPoolExecutor(max_workers=4)

    def add_paths(self, paths, recursive=True):
        return 0        # files dropped on the download page have no meaning

    # ---- adding links -----------------------------------------------------

    def add_links(self, text, options=None, playlist=False):
        """Queue every link in the text, then look up titles in the background. Returns the number added."""
        o = {**DEFAULTS, **(options or {})}
        added = []
        with self.lock:
            known = {j.src for j in self.jobs.values()}
            for url in parse_links(text):
                if url not in known:
                    added.append(self._new_job(url))
        for job in added:
            self._lookups.submit(self._look_up, job, o, playlist)
        return len(added)

    def _new_job(self, url, title=''):
        job = DownloadJob(self.next_id, url, title)
        self.next_id += 1
        self.jobs[job.id] = job
        self._touch(job)
        return job

    def _extract(self, url, o, playlist):
        """Unprocessed details of a link: one video, or a playlist whose entries aren't opened yet."""
        import yt_dlp           # slow to import, so only when a link is first used
        with yt_dlp.YoutubeDL({**_base_options(o), 'noplaylist': not playlist}) as ydl:
            info = ydl.extract_info(url, download=False, process=False)
            hops = 0
            while info and info.get('_type') in ('url', 'url_transparent') and hops < 5:
                info, hops = ydl.extract_info(info['url'], download=False, process=False), hops + 1
            if info and info.get('_type') in ('playlist', 'multi_video'):
                limit = max(1, int(o['playlistLimit'] or 50)) if playlist else 20
                entries = []
                for entry in info.get('entries') or []:
                    if entry:
                        entries.append(entry)
                    if len(entries) >= limit:
                        break
                info = {**info, 'entries': entries}
            return info

    def _look_up(self, job, o, playlist):
        try:
            info = self._extract(job.src, o, playlist)
        except Exception as e:      # shown now, and retried when the download starts
            if job.status == 'queued':
                self._set(job, detail=clean_error(e))
            return
        if not info:
            return
        entries = info.get('entries')
        if entries is None:
            with self.lock:
                if job.status == 'queued':
                    self._set(job, title=info.get('title') or job.src, detail=describe(info),
                              info=info, info_at=time.time())
            return
        with self.lock:             # replace the playlist with one job per video
            if job.id not in self.jobs or job.status != 'queued':
                return
            known = {j.src for j in self.jobs.values() if j is not job}
            links = [(e.get('webpage_url') or e.get('url'), e) for e in entries]
            links = [(u, e) for u, e in links if u and u.startswith('http') and u not in known]
            if len({u for u, _ in links}) < len(entries) and not known:
                # a single post holding several clips: they share one link, so download them together
                self._set(job, title=info.get('title') or job.src, detail=f'{len(entries)} videos in this post')
                return
            for url, e in links:
                new = self._new_job(url, e.get('title') or '')
                new.detail = ' · '.join(filter(None, [info.get('title'), describe(e)])) or url
            del self.jobs[job.id]
            self.epoch += 1

    # ---- downloading ------------------------------------------------------

    def process(self, job, opts, claimed, claim_lock):
        import yt_dlp
        from yt_dlp.utils import DownloadCancelled, sanitize_filename

        o = {**DEFAULTS, **(opts.get('download') or {})}
        out_dir = (opts.get('outputDir') or '').strip()
        t0 = time.time()
        self._set(job, status='running', progress=0.0, message='Getting video details…', mode='')
        work = None
        try:
            if not out_dir:
                raise ValueError('Choose a folder to save to first')
            info = job.info if time.time() - job.info_at < INFO_MAX_AGE else None
            if info is None:
                info = self._extract(job.src, o, False)
            if not info:
                raise ValueError('No video found at this link')
            self._set(job, title=info.get('title') or job.title)
            if info.get('entries') is None:
                self._set(job, detail=describe(info) or job.detail)
            if self.cancel_event.is_set():
                raise DownloadCancelled()

            chosen, ext = format_options(o)
            stem = info.get('title') or info.get('id') or 'video'
            if o['addUploader'] and info.get('uploader'):
                stem = f'{info["uploader"]} - {stem}'
            stem = sanitize_filename(' '.join(stem.split()))[:120].rstrip('. ') or 'video'
            dest = os.path.join(out_dir, f'{stem}.{ext or "mp3"}')
            if ext is None:         # keeping the original audio: the type isn't known until it arrives
                found = [f for f in glob.glob(glob.escape(os.path.join(out_dir, stem)) + '.*')
                         if os.path.splitext(f)[1][1:].lower() in AUDIO_EXTENSIONS]
                dest = found[0] if found else dest
            dest = self._claim(job, dest, opts, claimed, claim_lock)
            if not dest:
                return
            stem = os.path.splitext(os.path.basename(dest))[0]

            os.makedirs(out_dir, exist_ok=True)
            work = tempfile.mkdtemp(prefix='.wavreel-', dir=out_dir)    # same drive: finishing is a rename
            many = bool(info.get('entries')) and len(info['entries']) > 1
            name = stem.replace('%', '%%') + (' %(playlist_index)s' if many else '') + '.%(ext)s'
            ydl_opts = {
                **_base_options(o), **chosen, 'outtmpl': {'default': os.path.join(work, name).replace('\\', '/')},
                'concurrent_fragment_downloads': 8, 'http_chunk_size': 10 << 20, 'overwrites': True,
                'noplaylist': True, 'windowsfilenames': True, 'progress_hooks': [self._progress_hook(job, t0)],
                'postprocessor_hooks': [self._finish_hook(job)],
            }
            if float(o['speedLimit'] or 0) > 0:
                ydl_opts['ratelimit'] = float(o['speedLimit']) * 1024 * 1024
            # work under the literal folder even if it contains a % sign
            ydl_opts['outtmpl']['default'] = name
            ydl_opts['paths'] = {'home': work}
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.process_ie_result(copy.deepcopy(info), download=True)
            if self.cancel_event.is_set():
                raise DownloadCancelled()

            media = []
            for f in sorted(os.listdir(work)):
                kind = os.path.splitext(f)[1][1:].lower()
                if kind in ('jpg', 'webp', 'png', 'part', 'ytdl') or (kind == 'srt' and o['subtitles'] != 'file'):
                    continue
                target = os.path.join(out_dir, f)
                os.replace(os.path.join(work, f), target)
                if kind not in ('srt', 'vtt'):
                    media.append(target)
            if not media:
                raise ValueError('Nothing was downloaded')
            with self.lock:
                self.last_output_dir = out_dir
            self._set(job, status='done', progress=1.0, dest=media[0], elapsed=time.time() - t0,
                      size=sum(os.path.getsize(f) for f in media),
                      message='Downloaded' if len(media) == 1 else f'Downloaded {len(media)} files')
        except DownloadCancelled:
            self._set(job, status='cancelled', message='Cancelled', progress=0.0)
        except Exception as e:
            cancelled = self.cancel_event.is_set()
            self._set(job, status='cancelled' if cancelled else 'error', progress=0.0, info=None,
                      message='Cancelled' if cancelled else clean_error(e), elapsed=time.time() - t0)
        finally:
            if work:
                shutil.rmtree(work, ignore_errors=True)

    def _progress_hook(self, job, t0):
        from yt_dlp.utils import DownloadCancelled
        lock, state = threading.Lock(), {'files': {}, 'push': 0.0}

        def hook(d):
            if self.cancel_event.is_set():
                raise DownloadCancelled()
            total = d.get('total_bytes') or d.get('total_bytes_estimate') or 0
            done = d.get('downloaded_bytes') or 0
            now = time.time()
            with lock:
                state['files'][d.get('filename')] = (done, total)
                if now - state['push'] < 0.25:
                    return
                state['push'] = now
                files = list(state['files'].values())
            # picture and sound arrive one after the other; size the bar for everything requested
            wanted = (d.get('info_dict') or {}).get('requested_formats') or []
            expected = sum(f.get('filesize') or f.get('filesize_approx') or 0 for f in wanted)
            expected = max(expected, sum(t for _, t in files))
            fields = {'elapsed': now - t0}
            if expected:
                fields.update(size=int(expected), progress=min(0.97, sum(b for b, _ in files) / expected))
            speed = d.get('speed')
            fields['message'] = f'{speed / 1048576:.1f} MB/s' if speed else 'Downloading'
            self._set(job, **fields)
        return hook

    def _finish_hook(self, job):
        def hook(d):
            if d.get('status') == 'started':
                self._set(job, message='Finishing', progress=max(job.progress, 0.97))
        return hook
