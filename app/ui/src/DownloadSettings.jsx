import { call } from './api.js'
import { Check, More, Num, PathBox, Section, Seg, Select, Slider, Text } from './controls.jsx'
import { IfExists } from './OutputSettings.jsx'

export default function DownloadSettings({ settings, set, info }) {
  const d = settings.download
  const up = (patch) => set({ download: { ...d, ...patch } })
  const on = (key) => (value) => up({ [key]: value })
  const chooseFolder = async () => {
    const outputDir = await call('choose_output_dir')
    if (outputDir) up({ outputDir })
  }
  const chooseCookies = async () => {
    const [cookieFile] = await call('pick_media', 'cookies')
    if (cookieFile) up({ cookieFile })
  }
  return <>
    <Section title="What to save">
      <Seg label="What to save" value={d.kind} onChange={on('kind')} options={[['video', 'Video'], ['audio', 'Audio only'], ['mute', 'No sound']]} />
      {d.kind === 'audio' ? <>
        <Select label="Format" value={d.audioFormat} onChange={on('audioFormat')}
                options={[['mp3', 'MP3 (plays everywhere)'], ['m4a', 'M4A (fast, no quality loss)'], ['opus', 'Opus'], ['original', 'Original (fastest)'], ['flac', 'FLAC'], ['wav', 'WAV']]} />
        {['mp3', 'm4a', 'opus'].includes(d.audioFormat) && <Select label="Quality when converting" value={d.audioBitrate} onChange={on('audioBitrate')} options={['128', '192', '256', '320'].map((n) => [n, `${n} kbps`])} />}
      </> : <>
        <Select label="Quality" value={d.quality} onChange={on('quality')}
                options={[['best', 'Best available'], ['2160', '4K (2160p)'], ['1440', '1440p'], ['1080', '1080p Full HD'], ['720', '720p HD'], ['480', '480p'], ['360', '360p'], ['smallest', 'Smallest file']]} />
        <p className="hint">If a video isn't offered at this quality, you get the closest one.</p>
        <Select label="File type" value={d.container} onChange={on('container')} options={[['mp4', 'MP4 (plays everywhere)'], ['mkv', 'MKV']]} />
        <Check checked={d.compat} onChange={on('compat')} title="Prefers H.264 video and AAC sound. Turn off for newer formats with better quality per MB.">Prefer formats every device can play</Check>
        <Check checked={d.fps60} onChange={on('fps60')}>Allow 60 fps</Check>
      </>}
    </Section>

    <Section title="Save to">
      <PathBox value={d.outputDir || info.downloads} empty="No folder selected" onBrowse={chooseFolder} />
      <Check checked={d.addUploader} onChange={on('addUploader')}>Put the channel name in the file name</Check>
    </Section>
    <IfExists settings={settings} set={set} />

    <Section title="Include">
      <Check checked={d.thumbnail} onChange={on('thumbnail')}>Cover picture</Check>
      <Check checked={d.metadata} onChange={on('metadata')}>Title, channel and chapters</Check>
      {d.kind === 'video' && <>
        <Select label="Subtitles" value={d.subtitles} onChange={on('subtitles')} options={[['off', 'Off'], ['embed', 'Inside the video'], ['file', 'Separate .srt file']]} />
        {d.subtitles !== 'off' && <>
          <Text label="Languages (codes, separated by commas)" placeholder="en, fr, yo" value={d.subtitleLangs} onChange={on('subtitleLangs')} />
          <Check checked={d.autoCaptions} onChange={on('autoCaptions')}>Use automatic captions if there are no others</Check>
        </>}
      </>}
    </Section>

    <Section title="Speed and access">
      <Slider label="Downloads at once" min="1" max="6" value={d.workers} onChange={on('workers')} />
      <More title="Limits and sign-in">
        <Num label="Speed limit (MB/s, 0 for none)" min="0" step="0.5" value={d.speedLimit} onChange={on('speedLimit')} />
        <Num label="Most videos to take from a playlist" min="1" max="1000" value={d.playlistLimit} onChange={on('playlistLimit')} />
        <Select label="For videos that need your sign-in" value={d.signIn} onChange={on('signIn')} options={[['none', "Don't sign in"], ['firefox', 'Use my Firefox sign-in'], ['file', 'Use a cookies.txt file']]} />
        {d.signIn === 'file' && <PathBox value={d.cookieFile} empty="No file selected" onBrowse={chooseCookies} />}
      </More>
    </Section>
  </>
}
