"""Video -> audio."""
import os
import time

from engine import TEMP_TAG, Engine, path_key
from ffmpeg import FFMPEG, VIDEO_EXTENSIONS, probe, silent_remove

# format id -> (extension, encoder, codec names that can be stream-copied, lossless)
FORMATS = {
    'mp3':  ('mp3',  'libmp3lame', {'mp3'}, False),
    'm4a':  ('m4a',  'aac',        {'aac'}, False),
    'opus': ('opus', 'libopus',    {'opus'}, False),
    'ogg':  ('ogg',  'libvorbis',  {'vorbis'}, False),
    'wav':  ('wav',  'pcm_s16le',  {'pcm_s16le'}, True),
    'flac': ('flac', 'flac',       {'flac'}, True),
}

# "original" mode: source codec -> extension it can be copied into without re-encoding
COPY_EXTENSIONS = {
    'aac': 'm4a', 'mp3': 'mp3', 'opus': 'opus', 'vorbis': 'ogg', 'flac': 'flac',
    'ac3': 'ac3', 'eac3': 'eac3', 'alac': 'm4a', 'pcm_s16le': 'wav', 'pcm_s24le': 'wav',
}


class ExtractEngine(Engine):
    extensions = VIDEO_EXTENSIONS

    def process(self, job, opts, claimed, claim_lock):
        if self.cancel_event.is_set():
            return
        self._set(job, status='running', progress=0.0, message='Analyzing…')
        t0 = time.time()

        codec, duration = probe(job.src)
        if codec is None:
            self._set(job, status='error', message='No audio track found', progress=0.0)
            return

        fmt = opts.get('format', 'mp3')
        smart = opts.get('smartCopy', True)
        if fmt == 'original':
            ext = COPY_EXTENSIONS.get(codec)
            copy = ext is not None
            if not copy:
                ext, encoder = 'mp3', 'libmp3lame'
        else:
            ext, encoder, copyable, lossless = FORMATS[fmt]
            copy = smart and codec in copyable

        dest = self._destination(job, ext, opts)
        dest = self._claim(job, dest, opts, claimed, claim_lock)
        if not dest:
            return

        os.makedirs(os.path.dirname(dest), exist_ok=True)
        tmp = f'{os.path.splitext(dest)[0]}{TEMP_TAG}.{ext}'

        cmd = [FFMPEG, '-hide_banner', '-nostdin', '-y', '-loglevel', 'error',
               '-progress', 'pipe:1', '-nostats', '-i', job.src,
               '-map', '0:a:0', '-vn', '-sn', '-dn', '-map_metadata', '0']
        if copy:
            cmd += ['-c:a', 'copy']
        else:
            cmd += ['-c:a', encoder]
            bitrate = str(opts.get('bitrate') or '192')
            if fmt in ('wav', 'flac'):
                pass
            elif bitrate == 'vbr' and encoder == 'libmp3lame':
                cmd += ['-q:a', '2']
            elif bitrate == 'vbr':
                cmd += ['-b:a', '192k']
            else:
                cmd += ['-b:a', f'{bitrate}k']
            if encoder == 'libopus':
                cmd += ['-ar', '48000']
        if ext == 'm4a':
            cmd += ['-movflags', '+faststart']
        cmd.append(tmp)

        mode = 'copy' if copy else 'encode'
        self._set(job, message='Copying audio stream' if copy else 'Encoding', mode=mode, dest=dest)

        code, errors = self._run_ffmpeg(job, cmd, duration, t0)

        if self.cancel_event.is_set() and code != 0:
            silent_remove(tmp)
            self._set(job, status='cancelled', message='Cancelled', progress=0.0)
            return
        if code != 0:
            silent_remove(tmp)
            if copy and fmt != 'original':
                # stream copy can fail for odd containers; retry with a real encode
                opts_retry = dict(opts, smartCopy=False)
                with claim_lock:
                    claimed.discard(path_key(dest))
                self._set(job, status='queued')
                return self.process(job, opts_retry, claimed, claim_lock)
            msg = errors[-1] if errors else f'ffmpeg exited with code {code}'
            self._set(job, status='error', message=msg, progress=0.0, elapsed=time.time() - t0)
            return

        self._deliver(job, tmp, dest, t0, 'Copied (no re-encode)' if copy else 'Converted')
