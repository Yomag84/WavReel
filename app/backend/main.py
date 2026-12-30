"""Desktop entry point: hosts the React UI in a native window and exposes the engine to it."""
import json
import os
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.isdir(os.path.join(HERE, '..', 'vendor')):       # the installed app brings its own copies of these
    sys.path.insert(1, os.path.join(HERE, '..', 'vendor'))
os.environ['WEBKIT_GST_ENABLE_HLS_SUPPORT'] = '1'           # how the player gets files that are converted as they play
if os.path.exists('/proc/driver/nvidia'):                   # WebKit often shows an empty window with NVIDIA's driver
    os.environ.setdefault('WEBKIT_DISABLE_DMABUF_RENDERER', '1')

import gi

gi.require_version('Gtk', '3.0')
gi.require_version('WebKit2', '4.1')
import webview
from gi.repository import Gio, GLib
from webview.platforms import gtk as gtk_window

import ffmpeg
import player
import render
import selfcheck
from compose import ComposeEngine
from download import DownloadEngine
from extract import ExtractEngine

APP_TITLE = 'WavReel'


def ui_index():
    return os.path.join(HERE, '..', 'ui', 'dist', 'index.html')


def downloads_dir():
    """The Downloads folder, which has a translated name on many computers."""
    folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
    return os.path.join(folder or os.path.join(os.path.expanduser('~'), 'Downloads'), APP_TITLE)


def show_in_files(path):
    """Open the file manager with a file selected, or just its folder if the file manager can't do that."""
    try:
        Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(
            'org.freedesktop.FileManager1', '/org/freedesktop/FileManager1', 'org.freedesktop.FileManager1',
            'ShowItems', GLib.Variant('(ass)', ([GLib.filename_to_uri(path)], '')), None,
            Gio.DBusCallFlags.NONE, 5000)
    except GLib.Error:
        open_folder(os.path.dirname(path))


def open_folder(path):
    try:
        subprocess.run(['xdg-open', path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


class Api:
    """Every public method is callable from JS as window.pywebview.api.<name>(...).

    `target` is the page: 'audio' (from videos), 'video' (from audio) or 'download' (from links).
    Each has its own queue.
    """

    def __init__(self):
        self._engines = {'audio': ExtractEngine(), 'video': ComposeEngine(), 'download': DownloadEngine()}
        self._player = player.Player()
        self._dropped = Dropped()

    def _win(self):
        return webview.windows[0]

    def info(self):
        return {
            'cpus': os.cpu_count() or 4,
            'ffmpeg': os.path.exists(ffmpeg.FFMPEG) or bool(ffmpeg.BIN_DIR),
            'extensions': {t: sorted(e.extensions) for t, e in self._engines.items()},
            'fonts': render.available_fonts(),
            'downloads': downloads_dir(),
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

    def take_dropped(self):
        return self._dropped.take()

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
        exts = ';'.join(f'*{e}' for ext in sorted(extensions) for e in (ext, ext.upper()))      # .MP4 too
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
        """Open the file manager at a folder, or with a file selected."""
        if path and os.path.exists(path):
            threading.Thread(target=open_folder if os.path.isdir(path) else show_in_files, args=(path,), daemon=True).start()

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


class Dropped:
    """The files being dragged over the window. The page can't see their paths, so it asks for them after a drop."""

    def __init__(self):
        self.drag, self.paths = None, []
        browser = gtk_window.BrowserView
        browser.on_drag_data = lambda view, widget, drag, x, y, data, info, time: self.seen(drag, data)

    def seen(self, drag, data):
        if drag != self.drag:       # GTK reports each drag several times, once for each kind of data
            self.drag, self.paths = drag, []
        found = [GLib.filename_from_uri(uri)[0] for uri in data.get_uris() or [] if uri.startswith('file:///')]
        self.paths = found or self.paths
        return False

    def take(self):
        paths, self.paths = self.paths, []
        return paths


def main():
    checking = '--self-check' in sys.argv
    api = Api()
    window = webview.create_window(
        APP_TITLE, ui_index(), js_api=api, width=1180, height=760,
        min_size=(860, 560), background_color='#0f1115')
    GLib.set_prgname('wavreel')         # ties the window to wavreel.desktop, for its name and icon in the dock
    # http_server: module scripts from the Vite build don't load over file://
    try:
        webview.start(selfcheck.run if checking else None, (window, api) if checking else None, http_server=True, gui='gtk', debug='--debug' in sys.argv,
                      icon=os.path.abspath(os.path.join(HERE, '..', 'assets', 'icon.png')))
    finally:
        api._player.stop()      # removes the converted pieces of what was playing
    if checking:
        sys.exit(selfcheck.failed)


if __name__ == '__main__':
    main()
