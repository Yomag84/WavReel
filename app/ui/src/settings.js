// Option lists and saved settings. Keys under `video` and `download` match the DEFAULTS in the Python backend.
export const PAGES = [
  { id: 'audio', label: 'Video to audio', noun: 'video', drop: 'Drop videos or folders here',
    hint: 'Add one file, a batch of files, or several folders at once. Subfolders are scanned automatically.' },
  { id: 'video', label: 'Audio to video', noun: 'audio file', drop: 'Drop audio files or folders here',
    hint: 'Turn songs, podcasts or recordings into videos with artwork, a visualizer, titles and lyrics.' },
  { id: 'download', label: 'Download', noun: 'link', drop: 'Paste links above to get started',
    hint: 'Works with YouTube, TikTok, Instagram, Facebook, X, Vimeo, Reddit and many more. Only download videos you have the right to save.' },
  { id: 'player', label: 'Player', noun: 'file', drop: '', hint: '' },
]

export const DEFAULTS = {
  page: 'audio',
  format: 'mp3', bitrate: 'vbr', outputMode: 'source', outputDir: '',
  keepStructure: true, ifExists: 'skip', workers: 0, smartCopy: true, recursive: true,
  video: {
    workers: 2, container: 'mp4', codec: 'h264', encoder: 'auto', quality: 'balanced', videoBitrate: 8,
    speed: 'fast', aspect: '16:9', resolution: 1080, width: 1920, height: 1080, fps: 30,
    background: 'artwork', color1: '#1b2340', color2: '#6d3fa8', gradientDir: 'diagonal',
    image: '', images: [], slideSeconds: 0, crossfade: true, loopVideo: '', fit: 'blur', artSize: 80,
    viz: 'bars', vizColor1: '#ffffff', vizColor2: '#8fa6ff', vizPosition: 'bottom', vizHeight: 25,
    vizOpacity: 90, vizBars: 64, vizGain: 1, vizPalette: 'magma',
    text: true, title: '{title}', subtitle: '{artist}', textPosition: 'bottom', textAlign: 'center',
    font: 'Liberation Sans', textSize: 'medium', textColor: '#ffffff', textStyle: 'shadow',
    progressBar: false, progressColor: '#6d8cff', timer: false,
    logo: '', logoCorner: 'top-right', logoSize: 12, logoOpacity: 90, subtitles: 'off',
    audioCodec: 'auto', audioBitrate: 256, loudness: 'off', volume: 0,
    trimStart: '', trimEnd: '', fadeIn: 0, fadeOut: 0,
  },
  download: {
    workers: 3, outputDir: '', playlist: false, playlistLimit: 50,
    kind: 'video', quality: '1080', container: 'mp4', compat: true, fps60: true,
    audioFormat: 'mp3', audioBitrate: '192', subtitles: 'off', subtitleLangs: 'en', autoCaptions: false,
    thumbnail: true, metadata: true, addUploader: false, speedLimit: 0, signIn: 'none', cookieFile: '',
  },
}

export function loadSettings() {
  try {
    const saved = JSON.parse(localStorage.getItem('v2a.settings') || '{}')
    return { ...DEFAULTS, ...saved,
      video: { ...DEFAULTS.video, ...saved.video }, download: { ...DEFAULTS.download, ...saved.download } }
  } catch {
    return DEFAULTS
  }
}

export function saveSettings(settings) {
  try { localStorage.setItem('v2a.settings', JSON.stringify(settings)) } catch { /* storage unavailable */ }
}

export const AUDIO_FORMATS = [
  { id: 'mp3', label: 'MP3', hint: 'Plays everywhere' },
  { id: 'm4a', label: 'M4A', hint: 'AAC, small files' },
  { id: 'wav', label: 'WAV', hint: 'Uncompressed' },
  { id: 'flac', label: 'FLAC', hint: 'Lossless, compressed' },
  { id: 'opus', label: 'OPUS', hint: 'Best quality per MB' },
  { id: 'ogg', label: 'OGG', hint: 'Vorbis' },
  { id: 'original', label: 'Original', hint: 'Keep source audio, fastest' },
]
export const BITRATES = [['vbr', 'High (VBR)'], ['128', '128 kbps'], ['192', '192 kbps'], ['256', '256 kbps'], ['320', '320 kbps']]

// One click sets the frame and format a site expects; every choice can still be changed afterwards.
export const PRESETS = [
  { id: 'youtube', label: 'YouTube', patch: { aspect: '16:9', resolution: 1080 } },
  { id: 'shorts', label: 'Shorts, Reels, TikTok', patch: { aspect: '9:16', resolution: 1080 } },
  { id: 'square', label: 'Square post', patch: { aspect: '1:1', resolution: 1080 } },
  { id: 'portrait', label: 'Portrait post (4:5)', patch: { aspect: '4:5', resolution: 1080 } },
  { id: 'small', label: 'Small file to share', patch: { aspect: '16:9', resolution: 480 }, quality: 'small' },
].map((p) => ({ ...p, patch: { container: 'mp4', codec: 'h264', fps: 30, quality: p.quality || 'balanced', ...p.patch } }))

export const CONTAINERS = {
  mp4: { label: 'MP4 (plays everywhere)', video: ['h264', 'hevc', 'av1'], audio: ['aac', 'mp3'] },
  mkv: { label: 'MKV', video: ['h264', 'hevc', 'vp9', 'av1'], audio: ['aac', 'mp3', 'opus', 'flac'] },
  mov: { label: 'MOV (Apple, editing)', video: ['h264', 'hevc'], audio: ['aac', 'alac'] },
  webm: { label: 'WebM (web pages)', video: ['vp9', 'av1'], audio: ['opus'] },
}
export const CODEC_LABELS = {
  h264: 'H.264 (most compatible)', hevc: 'H.265 / HEVC (smaller)', vp9: 'VP9 (slow)', av1: 'AV1 (smallest)',
  aac: 'AAC', mp3: 'MP3', opus: 'Opus', flac: 'FLAC (lossless)', alac: 'Apple Lossless',
}
