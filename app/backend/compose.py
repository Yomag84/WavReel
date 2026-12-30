"""Audio -> video."""
import base64
import os
import shutil
import subprocess
import tempfile
import time

import encoders
import render
from encoders import CONTAINERS
from engine import TEMP_TAG, Engine
from ffmpeg import (AUDIO_EXTENSIONS, FFMPEG, NO_WINDOW, hardware_encoders, probe_audio,
                    silent_remove)


def find_art(src, info, work):
    """Artwork for a track: embedded picture first, then an image file beside it."""
    if info['art'] is not None:
        out = os.path.join(work, 'art.png')
        subprocess.run([FFMPEG, '-v', 'error', '-nostdin', '-y', '-i', src, '-map', f'0:{info["art"]}',
                        '-frames:v', '1', out], capture_output=True, timeout=60, creationflags=NO_WINDOW)
        if os.path.isfile(out) and os.path.getsize(out):
            return out
    return render.find_folder_art(src)


class ComposeEngine(Engine):
    extensions = AUDIO_EXTENSIONS

    def __init__(self):
        super().__init__()
        self._preview_info = (None, None)   # (path, probe result) of the last previewed track

    def process(self, job, opts, claimed, claim_lock):
        self._set(job, status='running', progress=0.0, message='Analyzing…', mode='')
        t0 = time.time()
        info = probe_audio(job.src)
        if info['codec'] is None:
            self._set(job, status='error', message='No audio track found')
            return
        o = render.options(opts.get('video'))
        tmp = None
        work = tempfile.mkdtemp(prefix='a2v_')
        try:
            art = find_art(job.src, info, work) if o['background'] == 'artwork' else None
            picture = render.Render(job.src, o, info, work, art)

            ext = o['container']
            dest = self._claim(job, self._destination(job, ext, opts), opts, claimed, claim_lock)
            if not dest:
                return
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            tmp = f'{os.path.splitext(dest)[0]}{TEMP_TAG}.{ext}'

            trimmed = picture.start > 0 or bool(str(o['trimEnd']).strip())
            audio, kept = encoders.audio_args(o, info['codec'], picture.filters_audio or trimmed)
            tail = ['-map', '[vout]', '-map', picture.audio_label or '0:a:0']
            if picture.soft_subs is not None:
                tail += ['-map', f'{picture.soft_subs}:s:0', '-c:s', CONTAINERS[ext]['subs']]
            tail += ['-map_metadata', '0']
            for key in ('title', 'artist', 'album', 'album_artist', 'date', 'genre', 'track', 'comment'):
                if info['tags'].get(key):
                    tail += ['-metadata', f'{key}={info["tags"][key]}']
            # the picture is endless, so the length always has to come from the audio
            tail += ['-t', f'{picture.length:.3f}'] if picture.length else ['-shortest']

            vendor = encoders.pick_hardware(o, hardware_encoders() if o['encoder'] != 'cpu' else {})
            # GPU encoders limit sizes and simultaneous sessions; fall back to the processor
            for use in ([vendor, None] if vendor else [None]):
                self._set(job, dest=dest, mode='encode', progress=0.0,
                          message='Rendering on GPU' if use else 'Rendering')
                cmd = [FFMPEG, '-hide_banner', '-nostdin', '-y', '-loglevel', 'error', '-progress', 'pipe:1',
                       '-nostats', *picture.args(), *tail, *encoders.video_args(o, picture.fps, use), *audio, tmp]
                code, errors = self._run_ffmpeg(job, cmd, picture.length, t0, cwd=work)
                if code == 0 or self.cancel_event.is_set():
                    break

            if code != 0:
                if self.cancel_event.is_set():
                    self._set(job, status='cancelled', message='Cancelled', progress=0.0)
                else:
                    self._set(job, status='error', progress=0.0, elapsed=time.time() - t0,
                              message=errors[0] if errors else f'ffmpeg exited with code {code}')
                return
            message = 'Video created' + (', original audio kept' if kept else '')
            if o['encoder'] in encoders.HARDWARE and not use:
                message += ' (GPU unavailable for these settings, used the processor)'
            self._deliver(job, tmp, dest, t0, message)
        except render.OptionError as e:
            self._set(job, status='error', message=str(e), progress=0.0)
        finally:
            if tmp:
                silent_remove(tmp)
            shutil.rmtree(work, ignore_errors=True)

    def preview(self, opts, job_id=None):
        """Render one small frame with the current options. Returns {'image': data URL} or {'error': text}."""
        with self.lock:
            job = self.jobs.get(job_id) or next(iter(self.jobs.values()), None)
        if not job:
            return {'error': ''}
        work = tempfile.mkdtemp(prefix='a2v_')
        try:
            if self._preview_info[0] != job.src:
                self._preview_info = (job.src, probe_audio(job.src))
            info = self._preview_info[1]
            if info['codec'] is None:
                return {'error': 'No audio track found'}
            o = render.options(opts)
            _, length = render.time_range(o, info['duration'])
            # a third of the way in, leaving two seconds for the visualizer to fill up
            at = max(0.0, min(length / 3, length - 2.5))
            art = find_art(job.src, info, work) if o['background'] == 'artwork' else None
            picture = render.Render(job.src, o, info, work, art, at=at)
            shown = max(0.0, min(1.8, length - 0.3)) if length else 1.8
            cmd = [FFMPEG, '-v', 'error', '-nostdin', '-y', *picture.args(), '-map', '[vout]',
                   '-ss', f'{shown:.2f}', '-frames:v', '1', '-q:v', '3', 'preview.jpg']
            run = subprocess.run(cmd, capture_output=True, encoding='utf-8', errors='replace', timeout=60,
                                 cwd=work, creationflags=NO_WINDOW)
            out = os.path.join(work, 'preview.jpg')
            if run.returncode or not os.path.isfile(out):
                return {'error': (run.stderr.strip().splitlines() or ['Preview failed'])[0]}
            with open(out, 'rb') as f:
                return {'image': 'data:image/jpeg;base64,' + base64.b64encode(f.read()).decode(),
                        'name': os.path.basename(job.src)}
        except render.OptionError as e:
            return {'error': str(e)}
        except (subprocess.SubprocessError, OSError) as e:
            return {'error': f'Preview failed: {e}'}
        finally:
            shutil.rmtree(work, ignore_errors=True)
