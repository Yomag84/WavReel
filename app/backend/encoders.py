"""What fits in each video container, and the ffmpeg encoder arguments for the chosen quality."""

# container -> video codecs, audio encoders on offer, codecs that can be kept as-is, subtitle codec.
# The first entry of each list is the fallback when the requested one doesn't fit the container.
CONTAINERS = {
    'mp4':  {'video': ['h264', 'hevc', 'av1'], 'audio': ['aac', 'mp3'],
             'copy': {'aac', 'mp3'}, 'subs': 'mov_text'},
    'mkv':  {'video': ['h264', 'hevc', 'vp9', 'av1'], 'audio': ['aac', 'mp3', 'opus', 'flac'],
             'copy': {'aac', 'mp3', 'opus', 'vorbis', 'flac', 'ac3', 'eac3', 'alac',
                      'pcm_s16le', 'pcm_s24le'}, 'subs': 'srt'},
    'mov':  {'video': ['h264', 'hevc'], 'audio': ['aac', 'alac'],
             'copy': {'aac', 'mp3', 'alac', 'pcm_s16le', 'pcm_s24le'}, 'subs': 'mov_text'},
    'webm': {'video': ['vp9', 'av1'], 'audio': ['opus'],
             'copy': {'opus', 'vorbis'}, 'subs': 'webvtt'},
}
AUDIO_ENCODERS = {'aac': 'aac', 'mp3': 'libmp3lame', 'opus': 'libopus', 'flac': 'flac', 'alac': 'alac'}
LOSSLESS_AUDIO = {'flac', 'alac'}


# quality -> constant-quality value; lower is better
QUALITY = {
    'h264': {'high': 18, 'balanced': 22, 'small': 27},
    'hevc': {'high': 20, 'balanced': 25, 'small': 30},
    'vp9':  {'high': 24, 'balanced': 32, 'small': 40},
    'av1':  {'high': 24, 'balanced': 32, 'small': 42},
}
SOFTWARE = {'h264': 'libx264', 'hevc': 'libx265', 'vp9': 'libvpx-vp9', 'av1': 'libsvtav1'}
HARDWARE = {'nvidia': 'nvenc', 'intel': 'qsv', 'amd': 'amf', 'apple': 'videotoolbox'}   # h264_<x> / hevc_<x>
APPLE_QUALITY = {'high': 72, 'balanced': 60, 'small': 45}      # VideoToolbox: 1-100, higher is better



def number(value, low, high, default):
    try:
        return max(low, min(high, float(value)))
    except (TypeError, ValueError):
        return default


def pick_codec(o):
    allowed = CONTAINERS[o['container']]['video']
    return o['codec'] if o['codec'] in allowed else allowed[0]


def pick_hardware(o, available):
    """GPU vendor to use for these options, or None for the processor."""
    codec = pick_codec(o)
    vendors = HARDWARE if o['encoder'] == 'auto' else [o['encoder']]
    return next((v for v in vendors if codec in available.get(v, ())), None)


def video_args(o, fps, vendor=None):
    """ffmpeg arguments for the video stream; `vendor` comes from pick_hardware()."""
    codec = pick_codec(o)
    speed = {'fast': 0, 'slow': 2}.get(o['speed'], 1)
    hw = HARDWARE.get(vendor)
    encoder = f'{codec}_{hw}' if hw else SOFTWARE[codec]
    args = ['-c:v', encoder, '-g', str(fps * 4)]
    q = QUALITY[codec].get(o['quality'], QUALITY[codec]['balanced'])

    if hw == 'nvenc':
        args += ['-preset', ('p2', 'p4', 'p6')[speed]]
        rate = ['-rc', 'vbr', '-cq', str(q + 2), '-b:v', '0']
    elif hw == 'qsv':
        args += ['-preset', ('veryfast', 'medium', 'slower')[speed]]
        rate = ['-global_quality', str(q + 2)]
    elif hw == 'amf':
        args += ['-quality', ('speed', 'balanced', 'quality')[speed]]
        rate = ['-rc', 'cqp', '-qp_i', str(q), '-qp_p', str(q + 2)]
    elif hw == 'videotoolbox':
        rate = ['-q:v', str(APPLE_QUALITY.get(o['quality'], APPLE_QUALITY['balanced']))]
    elif codec in ('h264', 'hevc'):
        args += ['-preset', ('veryfast', 'medium', 'slow')[speed]]
        rate = ['-crf', str(q)]
        if codec == 'hevc':
            args += ['-x265-params', 'log-level=error']
    elif codec == 'vp9':
        args += ['-row-mt', '1', '-tile-columns', '2']
        args += (['-deadline', 'realtime', '-cpu-used', '7'] if speed == 0
                 else ['-deadline', 'good', '-cpu-used', ('', '4', '2')[speed]])
        rate = ['-crf', str(q), '-b:v', '0']
    else:
        args += ['-preset', ('11', '8', '5')[speed]]
        rate = ['-crf', str(q)]

    if o['quality'] == 'bitrate':
        kbps = int(number(o['videoBitrate'], 0.1, 200, 8) * 1000)
        rate = ['-b:v', f'{kbps}k']
        if codec != 'av1':     # SVT-AV1 only accepts a peak rate in constant-quality mode
            rate += ['-maxrate', f'{kbps * 3 // 2}k', '-bufsize', f'{kbps * 2}k']
    args += rate
    if codec == 'hevc' and o['container'] in ('mp4', 'mov'):
        args += ['-tag:v', 'hvc1']      # needed for playback on Apple devices
    if o['container'] in ('mp4', 'mov'):
        args += ['-movflags', '+faststart']
    return args


def audio_args(o, source_codec, must_encode):
    """Return (ffmpeg arguments, True if the original audio is kept untouched)."""
    box = CONTAINERS[o['container']]
    wanted = o['audioCodec']
    if wanted == 'auto' and not must_encode and source_codec in box['copy']:
        return ['-c:a', 'copy'], True
    codec = wanted if wanted in box['audio'] else box['audio'][0]
    args = ['-c:a', AUDIO_ENCODERS[codec]]
    if codec not in LOSSLESS_AUDIO:
        args += ['-b:a', f'{int(number(o["audioBitrate"], 32, 320, 256))}k']
    if codec == 'opus':
        args += ['-ar', '48000']
    if codec in ('mp3', 'opus'):
        args += ['-ac', '2']        # MP3 can't hold surround, and Opus rejects some surround layouts
    return args, False
