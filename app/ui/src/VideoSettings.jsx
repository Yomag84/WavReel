import { useEffect, useRef, useState } from 'react'
import { call } from './api.js'
import { Check, Color, More, Num, PathBox, Section, Seg, Select, Slider, Text } from './controls.jsx'
import { IfExists, SaveTo } from './OutputSettings.jsx'
import { CODEC_LABELS, CONTAINERS, PRESETS } from './settings.js'

const GPU_LABELS = { nvidia: 'NVIDIA', intel: 'Intel', amd: 'AMD', apple: 'Apple' }
const POSITIONS = [['top', 'Top'], ['center', 'Middle'], ['bottom', 'Bottom']]

/** One frame with the current options, redrawn shortly after each change. */
function Preview({ video, jobId, running }) {
  const [shot, setShot] = useState({})
  const latest = useRef(0)
  const key = JSON.stringify(video)
  useEffect(() => {
    if (!jobId || running) return
    const ticket = ++latest.current
    const timer = setTimeout(async () => {
      setShot((s) => ({ ...s, loading: true }))
      const result = await call('preview', JSON.parse(key), jobId).catch(() => ({ error: 'Preview failed' }))
      if (ticket === latest.current) setShot(result)
    }, 450)
    return () => clearTimeout(timer)
  }, [key, jobId, running])

  return (
    <div className={`preview ${shot.loading ? 'loading' : ''}`} aria-live="polite">
      {jobId && shot.image ? <img src={shot.image} alt={`Preview of ${shot.name}`} />
        : <p className={shot.error && jobId ? 'bad' : ''}>
            {(jobId && shot.error) || (jobId ? 'Drawing preview…' : 'Add an audio file to see a preview')}
          </p>}
    </div>
  )
}

export default function VideoSettings({ settings, set, info, gpu, jobId, running }) {
  const v = settings.video
  const up = (patch) => set({ video: { ...v, ...patch } })
  const on = (key) => (value) => up({ [key]: value })
  const pick = async (key, kind, multiple) => {
    const paths = await call('pick_media', kind, !!multiple)
    if (paths.length) up({ [key]: multiple ? paths : paths[0] })
  }
  const box = CONTAINERS[v.container]
  const codec = box.video.includes(v.codec) ? v.codec : box.video[0]
  const audioCodec = v.audioCodec === 'auto' || box.audio.includes(v.audioCodec) ? v.audioCodec : box.audio[0]
  const preset = PRESETS.find((p) => Object.entries(p.patch).every(([k, x]) => v[k] === x))
  const pictures = ['artwork', 'image', 'slideshow', 'video'].includes(v.background)
  const hasGradient = v.background === 'gradient' || v.background === 'artwork'

  return <>
    <Preview video={v} jobId={jobId} running={running} />

    <Section title="Format">
      <Select label="Made for" value={preset?.id || 'custom'} onChange={(id) => up(PRESETS.find((p) => p.id === id)?.patch || {})}
              options={[...PRESETS.map((p) => [p.id, p.label]), ['custom', 'Custom']]} />
      <div className="pair">
        <Select label="Shape" value={v.aspect} onChange={on('aspect')}
                options={[['16:9', '16:9 wide'], ['9:16', '9:16 upright'], ['1:1', '1:1 square'], ['4:5', '4:5'], ['4:3', '4:3'], ['21:9', '21:9'], ['custom', 'Custom size']]} />
        {v.aspect === 'custom' ? <div className="pair"><Num label="Width" min="128" max="7680" value={v.width} onChange={on('width')} /><Num label="Height" min="128" max="7680" value={v.height} onChange={on('height')} /></div>
          : <Select label="Resolution" value={v.resolution} onChange={on('resolution')}
                    options={[[2160, '4K (2160p)'], [1440, '1440p'], [1080, '1080p'], [720, '720p'], [480, '480p'], [360, '360p']]} />}
      </div>
      <Select label="Quality" value={v.quality} onChange={on('quality')}
              options={[['high', 'High'], ['balanced', 'Balanced'], ['small', 'Small file'], ['bitrate', 'Set a bitrate']]} />
      {v.quality === 'bitrate' && <Num label="Video bitrate (Mbps)" min="0.1" max="200" step="0.5" value={v.videoBitrate} onChange={on('videoBitrate')} />}
      <More title="File type, frame rate and speed">
        <Select label="File type" value={v.container} onChange={on('container')} options={Object.entries(CONTAINERS).map(([id, c]) => [id, c.label])} />
        <Select label="Video codec" value={codec} onChange={on('codec')} options={box.video.map((id) => [id, CODEC_LABELS[id]])} />
        <Select label="Frames per second" value={v.fps} onChange={on('fps')} options={[24, 25, 30, 50, 60].map((n) => [n, String(n)])} />
        <p className="hint">Videos where nothing moves are made at 10 fps, which is much faster and looks the same.</p>
        <Select label="Encode with" value={v.encoder} onChange={on('encoder')}
                options={[['auto', 'Fastest available'], ['cpu', 'Processor (smallest files)'], ...Object.keys(gpu).map((id) => [id, `${GPU_LABELS[id]} graphics`])]} />
        <Seg label="Encoding speed" value={v.speed} onChange={on('speed')} options={[['fast', 'Fast'], ['balanced', 'Balanced'], ['slow', 'Best']]} />
      </More>
    </Section>

    <Section title="Background">
      <Select label="Show" value={v.background} onChange={on('background')}
              options={[['artwork', 'Cover art from each track'], ['image', 'One image'], ['slideshow', 'Slideshow'], ['video', 'Looping video'], ['gradient', 'Gradient'], ['color', 'Solid colour']]} />
      {v.background === 'artwork' && <p className="hint">Uses the picture inside the file, or an image beside it with the same name or called cover or folder. Tracks without one get the gradient.</p>}
      {v.background === 'image' && <PathBox value={v.image} empty="No image selected" onBrowse={() => pick('image', 'image')} />}
      {v.background === 'video' && <PathBox value={v.loopVideo} empty="No video selected" onBrowse={() => pick('loopVideo', 'video')} />}
      {v.background === 'slideshow' && <>
        <PathBox value={v.images.length ? `${v.images.length} image${v.images.length > 1 ? 's' : ''}` : ''} empty="No images selected" onBrowse={() => pick('images', 'image', true)} />
        <Num label="Seconds per image (0 spreads them over the track)" min="0" value={v.slideSeconds} onChange={on('slideSeconds')} />
        <Check checked={v.crossfade} onChange={on('crossfade')}>Fade between images</Check>
      </>}
      {pictures && <>
        <Select label="Fit" value={v.fit} onChange={on('fit')} options={[['blur', 'Whole picture over a blurred copy'], ['contain', 'Whole picture over a colour'], ['cover', 'Fill the frame (crops edges)']]} />
        {v.fit !== 'cover' && <Slider label="Picture size" unit="%" min="20" max="100" value={v.artSize} onChange={on('artSize')} />}
      </>}
      {(hasGradient || v.background === 'color' || (pictures && v.fit === 'contain')) && <div className="pair">
        <Color label={hasGradient ? 'Gradient from' : 'Colour'} value={v.color1} onChange={on('color1')} />
        {hasGradient && <Color label="Gradient to" value={v.color2} onChange={on('color2')} />}
      </div>}
      {hasGradient && <Seg label="Gradient direction" value={v.gradientDir} onChange={on('gradientDir')} options={[['vertical', 'Down'], ['horizontal', 'Across'], ['diagonal', 'Diagonal']]} />}
    </Section>

    <Section title="Visualizer">
      <Select label="Style" value={v.viz} onChange={on('viz')}
              options={[['none', 'None'], ['bars', 'Bars'], ['spectrum', 'Smooth spectrum'], ['wave', 'Waveform'], ['line', 'Waveform line'], ['spectrogram', 'Spectrogram'], ['scope', 'Stereo scope']]} />
      {v.viz !== 'none' && <>
        {v.viz === 'spectrogram'
          ? <Select label="Colours" value={v.vizPalette} onChange={on('vizPalette')} options={['magma', 'viridis', 'plasma', 'fire', 'cool', 'rainbow', 'intensity'].map((p) => [p, p[0].toUpperCase() + p.slice(1)])} />
          : <div className="pair"><Color label="Bottom colour" value={v.vizColor1} onChange={on('vizColor1')} /><Color label="Top colour" value={v.vizColor2} onChange={on('vizColor2')} /></div>}
        <Seg label="Visualizer position" value={v.vizPosition} onChange={on('vizPosition')} options={POSITIONS} />
        <Slider label="Height" unit="%" min="5" max="100" step="5" value={v.vizHeight} onChange={on('vizHeight')} />
        <More title="Fine-tune">
          {v.viz === 'bars' && <Slider label="Number of bars" min="16" max="160" step="8" value={v.vizBars} onChange={on('vizBars')} />}
          <Slider label="Sensitivity" unit="×" min="0.25" max="4" step="0.25" value={v.vizGain} onChange={on('vizGain')} />
          <Slider label="Opacity" unit="%" min="10" max="100" step="5" value={v.vizOpacity} onChange={on('vizOpacity')} />
        </More>
      </>}
    </Section>

    <Section title="Text and lyrics">
      <Check checked={v.text} onChange={on('text')}>Show title</Check>
      {v.text && <>
        <Text label="First line" value={v.title} onChange={on('title')} />
        <Text label="Second line" value={v.subtitle} onChange={on('subtitle')} />
        <p className="hint">Filled in per file: {'{title} {artist} {album} {year} {track} {filename}'}</p>
        <Seg label="Title position" value={v.textPosition} onChange={on('textPosition')} options={POSITIONS} />
        <More title="Text style">
          <Seg label="Text alignment" value={v.textAlign} onChange={on('textAlign')} options={[['left', 'Left'], ['center', 'Centre'], ['right', 'Right']]} />
          <Select label="Font" value={!info.fonts?.length || info.fonts.includes(v.font) ? v.font : info.fonts[0]} onChange={on('font')} options={(info.fonts || [v.font]).map((f) => [f, f])} />
          <Seg label="Text size" value={v.textSize} onChange={on('textSize')} options={[['small', 'Small'], ['medium', 'Medium'], ['large', 'Large']]} />
          <div className="pair">
            <Color label="Colour" value={v.textColor} onChange={on('textColor')} />
            <Select label="Effect" value={v.textStyle} onChange={on('textStyle')} options={[['shadow', 'Shadow'], ['outline', 'Outline'], ['box', 'Dark box'], ['plain', 'None']]} />
          </div>
        </More>
      </>}
      <Select label="Lyrics or subtitles" value={v.subtitles} onChange={on('subtitles')} options={[['off', 'Off'], ['burn', 'Draw on the video'], ['soft', 'Add as a track viewers can turn on']]} />
      {v.subtitles !== 'off' && <p className="hint">Uses a .lrc, .srt, .vtt or .ass file beside the audio with the same name.</p>}
    </Section>

    <Section title="Extras">
      <Check checked={v.progressBar} onChange={on('progressBar')}>Progress bar</Check>
      {v.progressBar && <Color label="Progress bar colour" value={v.progressColor} onChange={on('progressColor')} />}
      <Check checked={v.timer} onChange={on('timer')}>Elapsed time</Check>
      <div className="field"><span>Logo or watermark</span></div>
      <PathBox value={v.logo} empty="None" onBrowse={() => pick('logo', 'image')} onClear={() => up({ logo: '' })} />
      {v.logo && <>
        <Select label="Corner" value={v.logoCorner} onChange={on('logoCorner')} options={[['top-left', 'Top left'], ['top-right', 'Top right'], ['bottom-left', 'Bottom left'], ['bottom-right', 'Bottom right']]} />
        <Slider label="Logo size" unit="%" min="4" max="40" value={v.logoSize} onChange={on('logoSize')} />
        <Slider label="Logo opacity" unit="%" min="10" max="100" step="5" value={v.logoOpacity} onChange={on('logoOpacity')} />
      </>}
    </Section>

    <Section title="Sound">
      <Select label="Audio" value={audioCodec} onChange={on('audioCodec')} options={[['auto', 'Keep original when possible'], ...box.audio.map((id) => [id, `Convert to ${CODEC_LABELS[id]}`])]} />
      <Select label="Quality when converting" value={v.audioBitrate} onChange={on('audioBitrate')} options={[128, 192, 256, 320].map((n) => [n, `${n} kbps`])} />
      <Select label="Even out loudness" value={v.loudness} onChange={on('loudness')} options={[['off', 'Off'], ['-14', 'Online video (-14 LUFS)'], ['-16', 'Podcast (-16 LUFS)'], ['-23', 'Broadcast (-23 LUFS)']]} />
      <More title="Trim, fade and volume">
        <div className="pair">
          <Text label="Start at" placeholder="0:00" value={v.trimStart} onChange={on('trimStart')} />
          <Text label="Stop at" placeholder="End" value={v.trimEnd} onChange={on('trimEnd')} />
        </div>
        <p className="hint">Applies to every file in the list.</p>
        <div className="pair">
          <Num label="Fade in (s)" min="0" max="30" step="0.5" value={v.fadeIn} onChange={on('fadeIn')} />
          <Num label="Fade out (s)" min="0" max="30" step="0.5" value={v.fadeOut} onChange={on('fadeOut')} />
        </div>
        <Slider label="Volume" unit=" dB" min="-20" max="20" value={v.volume} onChange={on('volume')} />
      </More>
    </Section>

    <SaveTo settings={settings} set={set} source="audio" />
    <IfExists settings={settings} set={set} />
    <Section title="Performance">
      <Slider label="Videos at once" min="1" max={Math.max(2, Math.ceil(info.cpus / 2))} value={v.workers} onChange={on('workers')} />
    </Section>
  </>
}
