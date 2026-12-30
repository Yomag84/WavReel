"""Desktop entry point: hosts the React UI in a native window and exposes the engine to it."""
import json
import os
import subprocess
import sys

import webview
from webview.dom import DOMEventHandler

import ffmpeg
import player
import render
import selfcheck
from compose import ComposeEngine
from download import DownloadEngine
from extract import ExtractEngine

APP_TITLE = 'WavReel'


def ui_index():
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, 'ui', 'index.html')
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'ui', 'dist', 'index.html')


class Api:
    """Every public method is callable from JS as window.pywebview.api.<name>(...).

    `target` is the page: 'audio' (from videos), 'video' (from audio) or 'download' (from links).
    Each has its own queue.
    """

    def __init__(self):
        self._engines = {'audio': ExtractEngine(), 'video': ComposeEngine(), 'download': DownloadEngine()}
        self._player = player.Player()

    def _win(self):
        return webview.windows[0]

    def info(self):
        return {
            'cpus': os.cpu_count() or 4,
            'ffmpeg': os.path.exists(ffmpeg.FFMPEG) or bool(ffmpeg.BIN_DIR),
            'extensions': {t: sorted(e.extensions) for t, e in self._engines.items()},
            'fonts': render.available_fonts(),
            'downloads': os.path.join(os.path.expanduser('~'), 'Downloads', APP_TITLE),
        }

    def gpu(self):
        """Slow (tries each encoder), so the UI asks for it separately from info()."""
        return ffmpeg.hardware_encoders()

    def pick_files(self, target, recursive=True):
        eng = self._engines[target]
        label = 'Audio' if target == 'video' else 'Video'
        return eng.add_paths(self._open(label, eng.extensions, True), recursive)

    def pick_folders(self, target, recursive=True):
        paths = self._win().create_file_dialog(webview.FileDialog.FOLDER, allow_multiple=True)
        return self._engines[target].add_paths(paths or [], recursive)

    def add_paths(self, target, paths, recursive=True):
        return self._engines[target].add_paths(paths or [], recursive)

    def add_links(self, text, options=None, playlist=False):
        return self._engines['download'].add_links(text, options, playlist)

    def pick_media(self, kind, multiple=False):
        """Choose a background/logo image or a background video. Returns a list of paths."""
        if kind == 'video':
            return self._open('Video', ffmpeg.VIDEO_EXTENSIONS, multiple)
        if kind == 'cookies':
            return self._open('Cookie', ('.txt',), False)
        return self._open('Image', render.IMAGE_EXTENSIONS, multiple)

    def _open(self, label, extensions, multiple):
        exts = ';'.join(f'*{e}' for e in sorted(extensions))
        return list(self._win().create_file_dialog(
            webview.FileDialog.OPEN, allow_multiple=multiple,
            file_types=(f'{label} files ({exts})', 'All files (*.*)')) or [])

    def choose_output_dir(self):
        paths = self._win().create_file_dialog(webview.FileDialog.FOLDER)
        return paths[0] if paths else ''

    def remove(self, target, ids):
        self._engines[target].remove(ids)

    def clear(self, target, finished_only=True):
        self._engines[target].clear(finished_only)

    def requeue(self, target):
        self._engines[target].reset_finished()

    def state(self, target, since_rev=0, epoch=-1):
        return self._engines[target].snapshot(since_rev, epoch)

    def start(self, target, opts):
        return self._engines[target].start(opts or {})

    def cancel(self, target):
        self._engines[target].cancel()

    def preview(self, opts, job_id=None):
        return self._engines['video'].preview(opts or {}, job_id)

    def reveal(self, path):
        """Open Finder at a folder, or with a file selected."""
        if path and os.path.exists(path):
            subprocess.Popen(['open', path] if os.path.isdir(path) else ['open', '-R', path])

    # ---- player

    def player_pick(self, folders=False, recursive=True):
        if folders:
            paths = self._win().create_file_dialog(webview.FileDialog.FOLDER, allow_multiple=True)
        else:
            paths = self._open('Media', player.EXTENSIONS, True)
        return self._player.expand(paths, recursive)

    def player_expand(self, paths, recursive=True):
        return self._player.expand(paths, recursive)

    def player_load(self, path, track=0, convert=False):
        return self._player.load(path, track, convert)

    def player_stop(self):
        self._player.stop()

    def player_duration(self, path):
        return ffmpeg.probe(path)[1]

    def player_subtitles(self, path, choice):
        try:
            return {'cues': player.subtitles(path, choice)}
        except (OSError, ValueError, render.OptionError, subprocess.SubprocessError) as e:
            return {'error': str(e)}

    def player_pick_subtitles(self):
        chosen = self._open('Subtitle', render.SUBTITLE_EXTENSIONS, False)
        return {'id': f'file:{chosen[0]}', 'label': os.path.basename(chosen[0])} if chosen else None

    def player_snapshot(self, path, at):
        try:
            return {'path': self._player.snapshot(path, at, self.info()['downloads'])}
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            return {'error': str(e)}

    def fullscreen(self):
        self._win().toggle_fullscreen()


def bind_drop(window, api):
    def on_drop(event):
        files = event.get('dataTransfer', {}).get('files', [])
        paths = [f.get('pywebviewFullPath') for f in files if f.get('pywebviewFullPath')]
        if paths:
            recursive = window.evaluate_js('window.__recursive !== false')
            target = window.evaluate_js('window.__target') or 'audio'
            if target == 'player':
                window.evaluate_js(f'window.__playerDropped({json.dumps(api.player_expand(paths, recursive))})')
                return
            added = api.add_paths(target, paths, recursive)
            window.evaluate_js(f'window.__onDropped && window.__onDropped({added})')

    window.dom.document.events.dragover += DOMEventHandler(lambda e: None, True, True)
    window.dom.document.events.drop += DOMEventHandler(on_drop, True, True)


def main():
    checking = '--self-check' in sys.argv
    api = Api()
    window = webview.create_window(
        APP_TITLE, ui_index(), js_api=api, width=1180, height=760,
        min_size=(860, 560), background_color='#0f1115')
    # When frozen, the window takes the app's icon; in dev, point at the image
    icon = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets', 'icon.png')
    # http_server: module scripts from the Vite build don't load over file://
    try:
        webview.start(selfcheck.run if checking else bind_drop, (window, api), http_server=True, debug='--debug' in sys.argv,
                      icon=None if hasattr(sys, '_MEIPASS') else os.path.abspath(icon))
    finally:
        api._player.stop()      # removes the converted pieces of what was playing
    if checking:
        sys.exit(selfcheck.failed)


if __name__ == '__main__':
    main()
