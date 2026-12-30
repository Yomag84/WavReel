"""`WavReel --self-check`: proves a finished build works, using the real window and the bundled FFmpeg.

Run by the macOS workflow. Prints one line per check; the process exits with 1 if any failed.
"""
import json
import os
import platform
import subprocess
import tempfile
import time

import ffmpeg
from encoders import AUDIO_ENCODERS, SOFTWARE
from extract import FORMATS

FILTERS = ('drawtext', 'subtitles', 'showcqt', 'showspectrum', 'showwaves', 'avectorscope', 'gradients', 'loudnorm')
failed = 1          # until run() gets to the end


def expect(ok, problem):
    """Used instead of `assert`, which PyInstaller removes from the finished app (optimize=1)."""
    if not ok:
        raise RuntimeError(problem)


def _wait(ready, seconds):
    end = time.time() + seconds
    while time.time() < end:
        value = ready()
        if value:
            return value
        time.sleep(0.25)
    return None


def _listed(kind):
    out = subprocess.run([ffmpeg.FFMPEG, '-v', 'error', f'-{kind}'], capture_output=True, text=True).stdout
    return {line.split()[1] for line in out.splitlines() if len(line.split()) > 1}


def _interface(window, api):
    # the list of file types on the first page comes from Python, so it also proves the bridge works
    text = _wait(lambda: window.evaluate_js("(document.querySelector('.empty small') || {}).textContent || ''"), 60)
    expect(text and '.mp4' in text, f'the interface did not load ({text!r})')
    expect(not window.evaluate_js("!!document.querySelector('.warn')"), 'the interface reports FFmpeg missing')


def _ffmpeg_features(window, api):
    needed = {*AUDIO_ENCODERS.values(), *SOFTWARE.values(), *(f[1] for f in FORMATS.values())}
    missing = (needed - _listed('encoders')) | (set(FILTERS) - _listed('filters'))
    expect(not missing, f'FFmpeg lacks {sorted(missing)}')


def _fonts(window, api):
    expect(len(api.info()['fonts']) > 3, f'fonts found: {api.info()["fonts"]}')


def _convert(api, target, path, opts):
    api.clear(target, False)
    expect(api.add_paths(target, [path]) == 1, 'file was not added')
    expect(api.start(target, {'workers': 1, 'ifExists': 'overwrite', **opts}), 'did not start')
    engine = api._engines[target]
    expect(_wait(lambda: not engine.running, 180), 'timed out')
    job = next(iter(engine.jobs.values()))
    expect(job.status == 'done', f'{job.status}: {job.message}')
    codec, duration = ffmpeg.probe(job.dest)
    expect(codec and 2.5 < duration < 3.5, f'bad output: {codec}, {duration}s')
    return job


def _conversions(window, api):
    with tempfile.TemporaryDirectory() as folder:
        song = os.path.join(folder, 'Song é.wav')
        subprocess.run([ffmpeg.FFMPEG, '-v', 'error', '-f', 'lavfi', '-i', 'sine=440:duration=3', song], check=True)
        with open(os.path.join(folder, 'Song é.srt'), 'w', encoding='utf-8') as f:
            f.write('1\n00:00:00,000 --> 00:00:03,000\nHello\n')
        video = {'resolution': 360, 'subtitles': 'burn', 'timer': True, 'progressBar': True}
        for change in ({'encoder': 'cpu'}, {'encoder': 'auto'}, {'encoder': 'auto', 'codec': 'hevc'},
                       {'container': 'webm'}):
            job = _convert(api, 'video', song, {'video': {**video, **change}})
            print(f'     {change}: {job.message}', flush=True)
        shot = api.preview(video)
        expect(shot.get('image'), f'preview: {shot}')
        for fmt in FORMATS:
            _convert(api, 'audio', job.dest, {'format': fmt})


def _player(window, api):
    # one file the window plays as it is, and one that has to be converted while it plays
    js = window.evaluate_js
    with tempfile.TemporaryDirectory() as folder:
        picture = ['-f', 'lavfi', '-i', 'testsrc2=s=640x360:r=30:d=12', '-f', 'lavfi', '-i', 'sine=440:duration=12',
                   '-af', 'volume=0.02', '-pix_fmt', 'yuv420p']
        files = {'direct.mp4': ['-c:v', 'libx264', '-c:a', 'aac'], 'converted.mkv': ['-c:v', 'mpeg4', '-c:a', 'libopus']}
        for name, codecs in files.items():
            subprocess.run([ffmpeg.FFMPEG, '-v', 'error', *picture, *codecs, os.path.join(folder, name)], check=True)
        js("[...document.querySelectorAll('.tabs button')].find((b) => b.textContent === 'Player').click()")
        paths = [os.path.join(folder, name) for name in files]
        js(f'window.__playerDropped({json.dumps(api.player_expand(paths))})')
        expect(_wait(lambda: js("document.querySelectorAll('.pick').length") == len(files), 5), 'files were not added')
        for i, name in enumerate(files):
            js(f"document.querySelectorAll('.pick')[{i}].click()")
            source = 'index.m3u8' if name.startswith('converted') else 'media.mp4'
            at = f"((v) => (v.src.endsWith('{source}') ? v.currentTime : 0))(document.querySelector('video'))"
            expect(_wait(lambda: (js(at) or 0) > 1, 30), f'{name} did not play: '
                   f"{js('(document.querySelector(`[role=alert]`) || {}).textContent')}")
            js("document.querySelector('video').currentTime = 8")
            expect(_wait(lambda: 8.5 < (js(at) or 0) < 12, 20), f'{name} did not play after jumping ahead')
            print(f'     {name}: plays and seeks', flush=True)
        js("[...document.querySelectorAll('.playlist button')].find((b) => b.textContent === 'Clear').click()")
        expect(_wait(lambda: api._player.stream is None, 5), 'converting did not stop')


def _downloader(window, api):
    import yt_dlp           # a secure connection also proves the bundled certificates are found
    with yt_dlp.YoutubeDL({'quiet': True}) as ydl:
        expect(ydl.urlopen('https://github.com').status == 200, 'no secure connection')


def run(window, api):
    global failed
    bad = 0
    print(f'{platform.platform()} {platform.machine()}, GPU encoders: {api.gpu()}', flush=True)
    for check in (_interface, _ffmpeg_features, _fonts, _conversions, _player, _downloader):
        try:
            check(window, api)
            print(f'ok   {check.__name__[1:]}', flush=True)
        except Exception as e:
            bad = 1
            print(f'FAIL {check.__name__[1:]}: {type(e).__name__}: {e}', flush=True)
    failed = bad
    window.destroy()
