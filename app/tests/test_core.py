import os
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))
import download
import encoders
import player
import render
from engine import Engine, scan_folder


class RenderOptions(unittest.TestCase):
    def test_times(self):
        self.assertEqual(render.parse_time('1:02:03.5'), 3723.5)
        self.assertIsNone(render.parse_time(' '))
        with self.assertRaises(render.OptionError):
            render.parse_time('abc')

    def test_trim_must_fit_the_track(self):
        o = render.options({'trimStart': '10', 'trimEnd': '99'})
        self.assertEqual(render.time_range(o, 60), (10, 50))
        with self.assertRaises(render.OptionError):
            render.time_range(o, 5)

    def test_frame_sizes(self):
        for aspect, size in {'16:9': (1920, 1080), '9:16': (1080, 1920), '4:5': (1080, 1350)}.items():
            self.assertEqual(render.frame_size(render.options({'aspect': aspect})), size)

    def test_empty_tags_leave_no_separator(self):
        self.assertEqual(render.fill_template('{artist} - {title}', {}, '/x/Song.mp3'), 'Song')

    def test_lyrics(self):
        self.assertIn('00:00:01,500 --> 00:00:04,000\nHi', render._lrc_to_srt('[00:01.50]Hi\n[00:04.00]'))


class Encoders(unittest.TestCase):
    def test_codec_always_fits_container(self):
        self.assertEqual(encoders.pick_codec(render.options({'container': 'webm', 'codec': 'h264'})), 'vp9')

    def test_audio_is_kept_only_when_untouched(self):
        o = render.options({})
        self.assertTrue(encoders.audio_args(o, 'mp3', False)[1])
        self.assertFalse(encoders.audio_args(o, 'mp3', True)[1])

    def test_hardware_choice(self):
        o = render.options({})
        self.assertEqual(encoders.pick_hardware(o, {'apple': ['h264']}), 'apple')
        self.assertIsNone(encoders.pick_hardware(o, {}))

    def test_apple_quality(self):
        args = encoders.video_args(render.options({'codec': 'hevc'}), 30, 'apple')
        self.assertEqual(args[1], 'hevc_videotoolbox')
        self.assertIn('-q:v', args)
        self.assertIn('hvc1', args)


class Downloads(unittest.TestCase):
    def test_links_are_found_once(self):
        text = 'see https://a.com/1, https://a.com/1 and http://b.com/x?y=1\nfile:///secret'
        self.assertEqual(download.parse_links(text), ['https://a.com/1', 'http://b.com/x?y=1'])

    def test_quality(self):
        opts, ext = download.format_options({**download.DEFAULTS, 'quality': '720'})
        self.assertEqual((opts['format_sort'][0], ext), ('res:720', 'mp4'))


class Queue(unittest.TestCase):
    def test_names_differing_only_in_case_do_not_collide(self):
        e, claimed = Engine(), set()
        with tempfile.TemporaryDirectory() as d:
            for name in ('a.mov', 'A.mkv'):
                open(os.path.join(d, name), 'w').close()
                e.add_paths([os.path.join(d, name)])
            dests = [e._claim(j, os.path.join(d, os.path.basename(j.src)[0] + '.mp3'), {'ifExists': 'rename'},
                              claimed, e.lock) for j in e.jobs.values()]
        self.assertEqual([os.path.basename(p) for p in dests], ['a.mp3', 'A (1).mp3'])

    def test_mac_companion_files_are_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ('a.mp4', '._a.mp4'):
                open(os.path.join(d, name), 'w').close()
            for recursive in (True, False):
                self.assertEqual(scan_folder(d, recursive, {'.mp4'}), [os.path.join(d, 'a.mp4')])

    def test_source_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, 'a.mp4')
            open(src, 'w').close()

            class Fake(Engine):
                def process(self, job, opts, claimed, lock):
                    self._set(job, status='done', dest=self._claim(job, job.src, opts, claimed, lock))
            e = Fake()
            e.add_paths([src])
            e.start({'ifExists': 'overwrite', 'workers': 1})
            deadline = time.time() + 5
            while e.running and time.time() < deadline:
                time.sleep(0.01)
            self.assertEqual(os.path.basename(next(iter(e.jobs.values())).dest), 'a (1).mp4')


class Playback(unittest.TestCase):
    def test_subtitle_cues(self):
        text = 'WEBVTT\n\n00:01.000 --> 00:02.500 line:0\n<i>Hi</i> &amp; bye\n\n01:00:00.000 --> 01:00:01.000\nLate\n'
        self.assertEqual(player._parse_vtt(text), [[1.0, 2.5, 'Hi & bye'], [3600.0, 3601.0, 'Late']])

    def test_what_plays_without_converting(self):
        h264 = {'codec_name': 'h264', 'pix_fmt': 'yuv420p'}
        aac = [{'codec_name': 'aac'}]
        self.assertTrue(player._plays_directly('a.MP4', h264, aac))
        self.assertFalse(player._plays_directly('a.mkv', h264, aac))
        self.assertFalse(player._plays_directly('a.mp4', {**h264, 'pix_fmt': 'yuv422p10le'}, aac))
        self.assertTrue(player._plays_directly('a.flac', None, [{'codec_name': 'flac'}]))
        self.assertFalse(player._plays_directly('a.wma', None, [{'codec_name': 'wmav2'}]))

    def test_playlist_covers_the_whole_file(self):
        stream = player.Stream('x.mkv', {'duration': 10.0, 'video': True, 'audio': []}, 0, '')
        try:
            lengths = [float(line[8:-1]) for line in stream.playlist().splitlines() if line.startswith('#EXTINF:')]
        finally:
            stream.close()
        self.assertEqual(lengths, [4, 4, 2])

    def test_server_only_serves_opened_files(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'a b.mp3')
            with open(path, 'wb') as f:
                f.write(bytes(range(100)))
            p = player.Player()
            url = p._url('file', path, 'media.mp3')

            def get(address, part=None):
                request = urllib.request.Request(address, headers={'Range': part} if part else {})
                with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=5) as r:
                    return r.status, r.read(), r.headers.get('Content-Range')
            self.assertEqual(get(url)[:2], (200, bytes(range(100))))
            self.assertEqual(get(url, 'bytes=10-19'), (206, bytes(range(10, 20)), 'bytes 10-19/100'))
            self.assertEqual(get(url, 'bytes=-5')[1], bytes(range(95, 100)))
            for bad in (url.replace(p.token, 'guess'), url.replace('/file/1/', '/file/2/')):
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    get(bad)
                self.assertEqual(caught.exception.code, 404)
                caught.exception.close()
            p.server.shutdown()
            p.server.server_close()


if __name__ == '__main__':
    unittest.main()
