"""Audio -> video picture: turns the user's options into ffmpeg inputs and a filter graph.

ffmpeg is run with a per-job work folder as its current directory, so text, subtitles and artwork
are referenced by plain file names and never need filter-graph escaping.
"""
import os
import re
import sys
import unicodedata

from encoders import CONTAINERS, number

IMAGE_EXTENSIONS = ('.jpg', '.jpeg', '.png', '.webp', '.bmp', '.gif', '.tif', '.tiff')
SUBTITLE_EXTENSIONS = ('.srt', '.vtt', '.ass', '.ssa', '.lrc')
MAX_SLIDES = 100
STILL_FPS = 10          # nothing moves in the picture, so more frames would only cost time

ASPECTS = {'16:9': (16, 9), '9:16': (9, 16), '1:1': (1, 1), '4:5': (4, 5), '4:3': (4, 3), '21:9': (21, 9)}

# name -> (regular, bold) in the Windows fonts folder
FONT_FILES = {
    'Segoe UI': ('segoeui.ttf', 'segoeuib.ttf'),
    'Arial': ('arial.ttf', 'arialbd.ttf'),
    'Verdana': ('verdana.ttf', 'verdanab.ttf'),
    'Georgia': ('georgia.ttf', 'georgiab.ttf'),
    'Times New Roman': ('times.ttf', 'timesbd.ttf'),
    'Trebuchet MS': ('trebuc.ttf', 'trebucbd.ttf'),
    'Consolas': ('consola.ttf', 'consolab.ttf'),
    'Impact': ('impact.ttf', 'impact.ttf'),
}
FONT_DIR = os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts')
if sys.platform == 'darwin':
    FONT_FILES = {name: (f'{name}.ttf', f'{name} Bold.ttf') for name in
                  ('Arial', 'Verdana', 'Georgia', 'Times New Roman', 'Trebuchet MS', 'Courier New')}
    FONT_FILES['Impact'] = ('Impact.ttf', 'Impact.ttf')
    FONT_DIR = '/System/Library/Fonts/Supplemental'

DEFAULTS = {
    'container': 'mp4', 'codec': 'h264', 'encoder': 'auto', 'quality': 'balanced', 'videoBitrate': 8,
    'speed': 'fast', 'aspect': '16:9', 'resolution': 1080, 'width': 1920, 'height': 1080, 'fps': 30,
    'background': 'artwork', 'color1': '#1b2340', 'color2': '#6d3fa8', 'gradientDir': 'diagonal',
    'image': '', 'images': [], 'slideSeconds': 0, 'crossfade': True, 'loopVideo': '',
    'fit': 'blur', 'artSize': 80,
    'viz': 'bars', 'vizColor1': '#ffffff', 'vizColor2': '#8fa6ff', 'vizPosition': 'bottom',
    'vizHeight': 25, 'vizOpacity': 90, 'vizBars': 64, 'vizGain': 1, 'vizPalette': 'magma',
    'text': True, 'title': '{title}', 'subtitle': '{artist}', 'textPosition': 'bottom', 'textAlign': 'center',
    'font': next(iter(FONT_FILES)), 'textSize': 'medium', 'textColor': '#ffffff', 'textStyle': 'shadow',
    'progressBar': False, 'progressColor': '#6d8cff', 'timer': False,
    'logo': '', 'logoCorner': 'top-right', 'logoSize': 12, 'logoOpacity': 90,
    'subtitles': 'off',
    'audioCodec': 'auto', 'audioBitrate': 256, 'loudness': 'off', 'volume': 0,
    'trimStart': '', 'trimEnd': '', 'fadeIn': 0, 'fadeOut': 0,
}


class OptionError(Exception):
    """A problem the user can fix; the message is shown as-is."""


# ---- small helpers --------------------------------------------------------

def available_fonts():
    return [n for n, files in FONT_FILES.items() if os.path.isfile(os.path.join(FONT_DIR, files[0]))]


def _color(value, default='#000000'):
    value = str(value or '')
    return '0x' + (value if re.fullmatch(r'#[0-9a-fA-F]{6}', value) else default)[1:]


def parse_time(text):
    """'90', '1:30', '1:02:03.5' -> seconds; blank -> None."""
    text = str(text or '').strip()
    if not text:
        return None
    if not re.fullmatch(r'(\d+:){0,2}\d+(\.\d+)?', text):
        raise OptionError(f'Trim time "{text}" is not valid. Use seconds, m:ss or h:mm:ss')
    total = 0.0
    for part in text.split(':'):
        total = total * 60 + float(part)
    return total


def frame_size(o):
    if o['aspect'] == 'custom':
        w, h = number(o['width'], 128, 7680, 1920), number(o['height'], 128, 7680, 1080)
    else:
        a, b = ASPECTS.get(o['aspect'], (16, 9))
        short = number(o['resolution'], 240, 2160, 1080)
        w, h = (short * a / b, short) if a >= b else (short, short * b / a)
    return round(w / 2) * 2, round(h / 2) * 2


def time_range(o, duration):
    """Return (start, length) in seconds; length is 0 when the source length is unknown."""
    start = parse_time(o['trimStart']) or 0.0
    end = parse_time(o['trimEnd'])
    if end is not None and end <= start:
        raise OptionError('Trim end must be after trim start')
    if duration and start >= duration:
        raise OptionError('Trim start is past the end of this file')
    if duration:
        end = min(end, duration) if end is not None else duration
    return start, (end - start) if end is not None else 0.0


def fill_template(text, tags, src):
    stem = os.path.splitext(os.path.basename(src))[0]
    values = {
        'filename': stem, 'title': tags.get('title') or stem,
        'artist': tags.get('artist') or tags.get('album_artist') or '',
        'album': tags.get('album') or '', 'track': (tags.get('track') or '').split('/')[0],
        'year': (tags.get('date') or tags.get('year') or '')[:4],
    }
    out = re.sub(r'\{(\w+)\}', lambda m: values.get(m.group(1).lower(), m.group(0)), str(text or ''))
    if out != text:   # drop separators left dangling by an empty tag
        out = out.strip(' -–—|·')
    return ' '.join(out.split())


def wrap(text, max_units, max_lines=3):
    """Word-wrap using rough glyph widths (wide CJK characters count double)."""
    def width(s):
        return sum(2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in s)
    lines, line = [], ''
    for word in text.split():
        while width(word) > max_units:      # a single word (or CJK run) longer than the line
            if line:
                lines.append(line)
                line = ''
            cut = len(word)
            while cut > 1 and width(word[:cut]) > max_units:
                cut -= 1
            lines.append(word[:cut])
            word = word[cut:]
        if line and width(line) + 1 + width(word) > max_units:
            lines.append(line)
            line = word
        else:
            line = f'{line} {word}'.strip()
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][:-1].rstrip() + '…'
    return lines


# ---- files that sit beside the audio --------------------------------------

def find_folder_art(src):
    """An image named like the track, else the usual album-art names in the same folder."""
    folder, name = os.path.split(src)
    stem = os.path.splitext(name)[0].lower()
    try:
        files = {f.lower(): f for f in os.listdir(folder)}
    except OSError:
        return None
    for base in (stem, 'cover', 'folder', 'front', 'album', 'albumart'):
        for ext in IMAGE_EXTENSIONS:
            if base + ext in files:
                return os.path.join(folder, files[base + ext])
    return None


def find_subtitles(src):
    base = os.path.splitext(src)[0]
    return next((base + e for e in SUBTITLE_EXTENSIONS if os.path.isfile(base + e)), None)


def _lrc_to_srt(text):
    cues = []
    for line in text.splitlines():
        stamps = re.findall(r'\[(\d+):(\d+(?:[.:]\d+)?)\]', line)
        words = re.sub(r'\[[^\]]*\]|<\d+:[\d.:]+>', '', line).strip()
        cues += [(int(m) * 60 + float(s.replace(':', '.')), words) for m, s in stamps]
    cues.sort(key=lambda c: c[0])

    def stamp(t):
        ms = round(t * 1000)
        return f'{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}'
    out = []
    for i, (t, words) in enumerate(cues):
        end = cues[i + 1][0] if i + 1 < len(cues) else t + 5
        if words and end > t:
            out.append(f'{len(out) + 1}\n{stamp(t)} --> {stamp(end)}\n{words}\n')
    return '\n'.join(out)


def _prepare_subtitles(path, work):
    """Copy subtitles into the work folder as UTF-8 (lyrics become SRT). Returns the file name."""
    with open(path, 'rb') as f:
        raw = f.read()
    if raw[:2] in (b'\xff\xfe', b'\xfe\xff'):
        text = raw.decode('utf-16', errors='replace')
    else:
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = raw.decode('cp1252', errors='replace')
    ext = os.path.splitext(path)[1].lower()
    if ext == '.lrc':
        text, ext = _lrc_to_srt(text), '.srt'
    if not text.strip():
        return None
    name = 'subs' + ext
    with open(os.path.join(work, name), 'w', encoding='utf-8') as f:
        f.write(text)
    return name


# ---- filter graph ---------------------------------------------------------

BT709 = 'out_color_matrix=bt709:out_range=tv'


class Render:
    """Inputs + filter graph for one track. `at` renders a still-preview window starting there."""

    def __init__(self, src, o, info, work, art=None, at=None):
        self.o, self.info, self.work, self.src = o, info, work, src
        self.preview = at is not None
        self.start, self.length = time_range(o, info['duration'])
        self.offset = at or 0.0             # seconds into the finished video
        self.w, self.h = frame_size(o)
        self.fps = int(number(o['fps'], 1, 120, 30))
        if self.preview:
            scale = min(1, 640 / max(self.w, self.h))
            self.w, self.h = round(self.w * scale / 2) * 2, round(self.h * scale / 2) * 2
            self.fps = 15
        elif self._motionless():
            self.fps = min(self.fps, STILL_FPS)
        self.inputs, self.count, self.graph, self.labels = [], 0, [], 0
        self.soft_subs = None

        self.add_input(src, *self._seek())
        audio = self._audio_filters()
        self.filters_audio = bool(audio)
        viz = o['viz'] != 'none'
        self.audio_label = None
        viz_source = '0:a:0'
        if audio and not self.preview:
            if viz:
                self.graph.append(f'[0:a:0]{audio},asplit=2[aout][aviz]')
                viz_source = 'aviz'
            else:
                self.graph.append(f'[0:a:0]{audio}[aout]')
            self.audio_label = '[aout]'

        self.vh = round(self.h * number(o['vizHeight'], 5, 100, 25) / 200) * 2 if viz else 0
        v, still = self._background(art)
        if still:       # draw the logo and title once, then repeat the finished frame
            v = self.chain([self._title(self._logo(v))], self.hold())
        if viz:
            v = self._visualizer(v, viz_source)
        if not still:
            v = self._title(self._logo(v))
        v = self._subtitles(v)
        v = self._progress(v)
        v = self._timer(v)
        self._finish(v)

    # -- plumbing

    def _seek(self):
        at = self.start + self.offset
        return ['-ss', f'{at:.3f}'] if at > 0 else []

    def add_input(self, path, *args):
        self.inputs += [*args, '-i', path]
        self.count += 1
        return self.count - 1

    def label(self):
        self.labels += 1
        return f'v{self.labels}'

    def chain(self, sources, filters):
        out = self.label()
        self.graph.append(''.join(f'[{s}]' for s in sources) + f'{filters}[{out}]')
        return out

    def hold(self):
        """Repeat a single prepared frame forever, so still backgrounds are only computed once."""
        return f'loop=loop=-1:size=1:start=0,settb=1/{self.fps},setpts=N,fps={self.fps}'

    def write(self, name, text):
        with open(os.path.join(self.work, name), 'w', encoding='utf-8', newline='') as f:
            f.write(text)
        return name

    @staticmethod
    def need(path, what):
        if not path:
            raise OptionError(f'Choose {what} first')
        if not os.path.isfile(path):
            raise OptionError(f'File not found: {path}')
        return path

    def _motionless(self):
        o = self.o
        return not (o['viz'] != 'none' or o['background'] in ('video', 'slideshow') or any(self._fades())
                    or o['progressBar'] or o['timer'] or (o['subtitles'] == 'burn' and find_subtitles(self.src)))

    # -- audio

    def _audio_filters(self):
        o, f = self.o, []
        gain = number(o['volume'], -30, 30, 0)
        if gain:
            f.append(f'volume={gain}dB')
        if o['loudness'] != 'off':
            f.append(f'loudnorm=I={number(o["loudness"], -40, -5, -14)}:TP=-1.5:LRA=11,aresample=48000')
        fade_in, fade_out = self._fades()
        if fade_in:
            f.append(f'afade=t=in:d={fade_in}')
        if fade_out:
            f.append(f'afade=t=out:st={self.length - fade_out:.3f}:d={fade_out}')
        return ','.join(f)

    def _fades(self):
        limit = self.length / 2 if self.length else 30
        fade_in = min(number(self.o['fadeIn'], 0, 30, 0), limit)
        fade_out = min(number(self.o['fadeOut'], 0, 30, 0), limit) if self.length else 0
        return round(fade_in, 3), round(fade_out, 3)

    # -- background

    def _background(self, art):
        """Return (label, True if it is a single still frame)."""
        o, kind = self.o, self.o['background']
        if kind == 'image':
            art = self.need(o['image'], 'a background image')
        if kind == 'image' or (kind == 'artwork' and art):
            i = self.add_input(art)
            return self._fit(f'{i}:v:0', still=True), True
        if kind == 'slideshow':
            return self._slideshow()
        if kind == 'video':
            i = self.add_input(self.need(o['loopVideo'], 'a background video'), '-stream_loop', '-1')
            moving = self.chain([f'{i}:v:0'], f'fps={self.fps},setpts=N/({self.fps}*TB)')
            return self._fit(moving, still=False), False
        # solid colour, gradient, or a track that has no artwork
        return self._fill(self.w, self.h, o['color1'], o['color2'],
                          'solid' if kind == 'color' else o['gradientDir']), True

    def _fill(self, w, h, c1, c2, direction):
        """One frame of solid colour or gradient."""
        if direction == 'solid':
            src = f'color=c={_color(c1)}:s={w}x{h},format=rgb24'
        else:
            x1, y1 = {'vertical': (0, h - 1), 'horizontal': (w - 1, 0)}.get(direction, (w - 1, h - 1))
            src = (f'gradients=s={w}x{h}:c0={_color(c1)}:c1={_color(c2)}:nb_colors=2'
                   f':x0=0:y0=0:x1={x1}:y1={y1}:speed=0.00001')
        return self.chain([], f'{src},trim=end_frame=1,scale={BT709},format=yuv420p,setsar=1')

    def _fit(self, source, still):
        """Place a picture or clip in the frame: fill it, fit inside it, or fit over a blurred copy."""
        w, h, fit = self.w, self.h, self.o['fit']
        first = 'trim=end_frame=1,' if still else ''
        source = self.chain([source], f'{first}setsar=1')
        if fit == 'cover':
            top = self.chain([source], f'scale={w}:{h}:force_original_aspect_ratio=increase:{BT709},'
                                       f'crop={w}:{h},format=yuva420p')
        else:
            size = number(self.o['artSize'], 20, 100, 80) / 100
            if fit == 'blur':
                a, b = self.label(), self.label()
                self.graph.append(f'[{source}]split=2[{a}][{b}]')
                source = b
            top = self.chain([source], f'scale={int(w * size)}:{int(h * size)}:force_original_aspect_ratio=decrease'
                                       f':force_divisible_by=2:{BT709},format=yuva420p')
        if fit == 'blur':
            # blur a small copy: looks the same and costs a fraction of a full-size blur
            sw, sh = max(16, w // 16 * 2), max(16, h // 16 * 2)
            base = self.chain([a], f'scale={sw}:{sh}:force_original_aspect_ratio=increase:{BT709},'
                                   f'crop={sw}:{sh},format=yuv420p,gblur=sigma={max(2, min(sw, sh) / 22):.1f},'
                                   f'eq=brightness=-0.12,scale={w}:{h}:flags=bicubic,setsar=1')
        else:
            base = self._fill(w, h, self.o['color1'], '', 'solid')
            if not still:
                base = self.chain([base], self.hold())
        return self.chain([base, top], 'overlay=(W-w)/2:(H-h)/2,format=yuv420p,setsar=1')

    def _slideshow(self):
        images = [self.need(p, 'the slideshow images') for p in self.o['images'] or []]
        if not images:
            raise OptionError('Choose the slideshow images first')
        if len(images) > MAX_SLIDES:
            raise OptionError(f'A slideshow can use up to {MAX_SLIDES} images')
        each = number(self.o['slideSeconds'], 0, 3600, 0)
        if not each:
            each = self.length / len(images) if self.length else 5
        each = max(each, 0.5)
        if self.preview:      # only the slide on screen at the preview position
            i = self.add_input(images[int(self.offset / each) % len(images)])
            return self._fit(f'{i}:v:0', still=True), True
        slides = [self._fit(f'{self.add_input(p)}:v:0', still=True) for p in images]
        n = len(slides)
        joined = self.chain(slides, f'concat=n={n}:v=1:a=0') if n > 1 else slides[0]
        filters = (f'loop=loop=-1:size={n}:start=0,settb=1/1000,setpts=N*{round(each * 1000)},'
                   f'fps={self.fps}')
        if self.o['crossfade'] and n > 1:
            # averaging the last half second of frames is a linear cross-fade at every cut
            filters += f',tmix=frames={max(2, self.fps // 2)}'
        return self.chain([joined], filters), False

    # -- overlays

    def _visualizer(self, base, audio):
        o, w, h, fps = self.o, self.w, self.vh, self.fps
        kind = o['viz']
        # Endless silence after the track: visualizers stop a few frames early, and ffmpeg
        # then stalls waiting to combine them with the (endless) background.
        gain = f'apad,volume={number(o["vizGain"], 0.1, 10, 1)}'
        opacity = number(o['vizOpacity'], 5, 100, 90) / 100
        sync = f'setpts=PTS-STARTPTS,fps={fps}'
        y = {'top': '0', 'center': '(H-h)/2'}.get(o['vizPosition'], 'H-h')

        if kind == 'spectrogram':
            palette = o['vizPalette'] if re.fullmatch(r'[a-z]+', str(o['vizPalette'])) else 'magma'
            top = self.chain([audio], f'{gain},aformat=channel_layouts=mono,showspectrum=s={w // 4 * 2}x{h // 4 * 2}:slide=scroll'
                                      f':mode=combined:color={palette}:scale=cbrt:fscale=log:fps={fps},'
                                      f'{sync},scale={w}:{h}:{BT709},format=yuva420p,'
                                      f'colorchannelmixer=aa={opacity}')
            return self.chain([base, top], f'overlay=0:{y}')

        # Everything else is drawn in white, then used as a mask over the two-colour gradient.
        vw = w
        if kind == 'scope':
            vw = h = min(h, w)
            shape = (f'aformat=channel_layouts=stereo,avectorscope=s={h}x{h}:r={fps}:draw=aaline:scale=cbrt'
                     f':rc=255:gc=255:bc=255:rf=25:gf=25:bf=25')
        elif kind == 'bars':
            bars = int(number(o['vizBars'], 8, 256, 64)) // 2 * 2
            step = max(2, w // bars)
            vw = step * bars
            gap = max(1, round(step * 0.3))
            bar_mask = self.chain([audio], f'{gain},showcqt=s={bars}x{h}:fps={fps}:bar_h={h}:axis_h=0:sono_h=0:axis=0'
                                           f':count=2:bar_g=2:bar_v=12:cscheme=1|1|1|1|1|1:basefreq=40:endfreq=16000,'
                                           f'format=gray,lut=y=if(gt(val\\,40)\\,{round(255 * opacity)}\\,0),'
                                           f'scale={vw}:{h}:flags=neighbor,{sync}')
            # the gaps never change, so they are drawn once rather than on every frame
            gaps = self.chain([], f'color=c=white:s={vw}x{h},format=gray,trim=end_frame=1,'
                                  f'drawgrid=x=0:y=-1:w={step}:h={h * 2}:t={gap}:c=black,{self.hold()}')
            mask = self.chain([bar_mask, gaps], 'blend=all_mode=darken')
        elif kind == 'spectrum':
            shape = (f'showcqt=s={w}x{h}:fps={fps}:bar_h={h}:axis_h=0:sono_h=0:axis=0:count=2:bar_g=2:bar_v=12'
                     f':cscheme=1|1|1|1|1|1:basefreq=40:endfreq=16000')
        else:
            mode = 'cline' if kind == 'wave' else 'p2p'
            shape = (f'aformat=channel_layouts=mono,showwaves=s={w}x{h}:mode={mode}:r={fps}:scale=sqrt'
                     f':draw=full:colors=white')
            if kind == 'line':      # thicken the one-pixel trace so it survives compression
                shape += ',format=gray' + ',dilation' * max(1, round(min(self.w, self.h) / 540))
        if kind != 'bars':
            mask = self.chain([audio], f'{gain},{shape},{sync},format=gray,lut=y=val*{opacity}')
        paint = self.chain([self._fill(vw, h, o['vizColor2'], o['vizColor1'], 'vertical')],
                           f'{self.hold()},format=yuva420p')
        top = self.chain([paint, mask], 'alphamerge')
        return self.chain([base, top], f'overlay=(W-w)/2:{y}')

    def _logo(self, base):
        o = self.o
        if not o['logo']:
            return base
        i = self.add_input(self.need(o['logo'], 'a logo image'))
        width = max(8, int(self.w * number(o['logoSize'], 2, 60, 12) / 100))
        pad = round(min(self.w, self.h) * 0.035)
        top = self.chain([f'{i}:v:0'], f'trim=end_frame=1,scale={width}:-2:{BT709},format=yuva420p,'
                                       f'colorchannelmixer=aa={number(o["logoOpacity"], 5, 100, 90) / 100}')
        v, _, side = str(o['logoCorner']).partition('-')
        return self.chain([base, top], f'overlay={pad if side == "left" else f"W-w-{pad}"}:'
                                       f'{pad if v == "top" else f"H-h-{pad}"}:eof_action=repeat')

    def _subtitles(self, base):
        mode = self.o['subtitles']
        path = find_subtitles(self.src) if mode != 'off' else None
        name = _prepare_subtitles(path, self.work) if path else None
        if not name:
            return base
        if mode == 'soft':
            if not self.preview:
                at = ['-ss', f'{self.start:.3f}'] if self.start else []
                self.soft_subs = self.add_input(name, *at)
            return base
        style = ''
        if name.endswith(('.srt', '.vtt')):     # styled formats keep their own look
            below = self.vh / self.h if self.o['vizPosition'] == 'bottom' else 0
            margin = round(288 * min(0.7, 0.05 + below))
            style = f":force_style='FontName={self.o['font']},Fontsize=16,Outline=1,Shadow=0,MarginV={margin}'"
        shift = self.start + self.offset
        return self.chain([base], f'setpts=PTS+{shift:.3f}/TB,subtitles={name}{style},setpts=PTS-{shift:.3f}/TB')

    def _progress(self, base):
        if not self.o['progressBar'] or not self.length:
            return base
        height = max(2, round(self.h * 0.008))
        track = self.chain([base], f'drawbox=x=0:y=ih-{height}:w=iw:h={height}:c=white@0.2:t=fill')
        fill = self.chain([self._fill(self.w, height // 2 * 2 or 2, self.o['progressColor'], '', 'solid')], self.hold())
        return self.chain([track, fill], f"overlay=x='-W+W*(t+{self.offset:.3f})/{self.length:.3f}':y=H-{height}")

    def _fonts(self):
        """Filter-ready paths of the (regular, bold) font files, or None if no known font is installed."""
        fonts = available_fonts()
        if not fonts:
            return None
        files = FONT_FILES[self.o['font'] if self.o['font'] in fonts else fonts[0]]
        return ["'" + os.path.join(FONT_DIR, f).replace('\\', '/').replace(':', '\\:') + "'" for f in files]

    def _draw(self, name, text, font, size, x, y, expansion='none'):
        edge = max(1, size // 18)
        style = {'shadow': f':shadowcolor=black@0.7:shadowx={edge}:shadowy={edge}',
                 'outline': f':bordercolor=black@0.85:borderw={edge}',
                 'box': f':box=1:boxcolor=black@0.55:boxborderw={size // 4}'}.get(self.o['textStyle'], '')
        return (f'drawtext=fontfile={font}:textfile={self.write(name, text)}:expansion={expansion}:fontsize={size}'
                f':fontcolor={_color(self.o["textColor"], "#ffffff")}:x={x}:y={y}:y_align=font{style}')

    def _title(self, base):
        o, w, h, fonts = self.o, self.w, self.h, self._fonts()
        if not o['text'] or not fonts:
            return base
        pad, position = round(min(w, h) * 0.05), o['textPosition']
        scale = {'small': 0.04, 'medium': 0.055, 'large': 0.08}.get(o['textSize'], 0.055)
        lines = []
        for template, font, ratio in ((o['title'], fonts[1], 1), (o['subtitle'], fonts[0], 0.68)):
            size = max(8, round(min(w, h) * scale * ratio))
            text = fill_template(template, self.info['tags'], self.src)
            lines += [(t, font, size) for t in wrap(text, max(4, int((w - 2 * pad) / (size * 0.56))))]
        block = sum(round(size * 1.35) for _, _, size in lines)
        # keep clear of a visualizer that sits in the same part of the frame
        shift = self.vh if o['vizPosition'] == position and self.vh < h * 0.6 else 0
        if position == 'top':
            y = pad + shift
        elif position == 'center':
            y = (h - block) // 2 - ((shift + block) // 2 if shift else 0)
        else:
            y = h - block - pad - shift
        y = max(pad // 2, y)
        x = {'left': str(pad), 'right': f'w-text_w-{pad}'}.get(o['textAlign'], '(w-text_w)/2')
        filters = []
        for i, (text, font, size) in enumerate(lines):
            filters.append(self._draw(f'text{i}.txt', text, font, size, x, y))
            y += round(size * 1.35)
        return self.chain([base], ','.join(filters)) if filters else base

    def _timer(self, base):
        o, fonts = self.o, self._fonts()
        if not o['timer'] or not fonts:
            return base
        s = int(self.length)
        hours = s >= 3600
        clock = '%H\\:%M\\:%S' if hours else '%M\\:%S'
        total = f' / {f"{s // 3600:02}:" if hours else ""}{s // 60 % 60:02}:{s % 60:02}' if s else ''
        # top-right by default; use a corner the title and logo aren't in
        v = 'bottom' if o['text'] and o['textPosition'] == 'top' else 'top'
        left = o['logo'] and o['logoCorner'] == f'{v}-right'
        size, pad = max(8, round(min(self.w, self.h) * 0.035)), round(min(self.w, self.h) * 0.05)
        return self.chain([base], self._draw(
            'timer.txt', f'%{{pts:gmtime:{int(self.offset)}:{clock}}}{total}', fonts[0], size,
            pad if left else f'w-text_w-{pad}', pad if v == 'top' else self.h - pad - round(size * 1.2),
            expansion='normal'))

    def _finish(self, base):
        filters = []
        fade_in, fade_out = self._fades()
        if not self.preview:
            if fade_in:
                filters.append(f'fade=t=in:d={fade_in}')
            if fade_out:
                filters.append(f'fade=t=out:st={self.length - fade_out:.3f}:d={fade_out}')
        filters.append(f'fps={self.fps},format=yuv420p,setsar=1,'
                       'setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv')
        self.graph.append(f'[{base}]{",".join(filters)}[vout]')

    # -- command pieces

    def args(self):
        """Inputs and filter graph. The graph goes in a file: long slideshows exceed the command-line limit."""
        self.write('graph.txt', ';\n'.join(self.graph))
        return [*self.inputs, '-/filter_complex', 'graph.txt']


def options(raw):
    o = {**DEFAULTS, **{k: v for k, v in (raw or {}).items() if k in DEFAULTS and v is not None}}
    if o['container'] not in CONTAINERS:
        o['container'] = 'mp4'
    if o['font'] not in FONT_FILES:
        o['font'] = DEFAULTS['font']
    return o
