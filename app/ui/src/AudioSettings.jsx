import { Check, Section, Select, Slider } from './controls.jsx'
import { IfExists, SaveTo } from './OutputSettings.jsx'
import { AUDIO_FORMATS, BITRATES } from './settings.js'

export default function AudioSettings({ settings, set, info }) {
  const lossless = ['wav', 'flac', 'original'].includes(settings.format)
  return <>
    <Section title="Output format">
      <div className="formats">
        {AUDIO_FORMATS.map((f) => (
          <button key={f.id} type="button" className={`fmt ${settings.format === f.id ? 'on' : ''}`} onClick={() => set({ format: f.id })}>
            <strong>{f.label}</strong><small>{f.hint}</small>
          </button>
        ))}
      </div>
      {!lossless && <Select label="Quality" value={settings.bitrate} options={BITRATES} onChange={(bitrate) => set({ bitrate })} />}
    </Section>
    <SaveTo settings={settings} set={set} source="video" />
    <IfExists settings={settings} set={set} />
    <Section title="Performance">
      <Slider label="Parallel conversions" min="1" max={Math.max(info.cpus, 2)} value={settings.workers || info.cpus}
              onChange={(workers) => set({ workers })} />
      {settings.format !== 'original' && (
        <Check checked={settings.smartCopy} onChange={(smartCopy) => set({ smartCopy })}
               title="If the video already contains audio in the chosen format, copy it without re-encoding (much faster, no quality loss)">
          Smart copy (skip re-encoding when possible)
        </Check>
      )}
    </Section>
  </>
}
