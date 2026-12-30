import { call } from './api.js'
import { Check, PathBox, Section, Seg } from './controls.jsx'

/** Where files go and what happens when one is already there. Shared by both converter pages. */
export function SaveTo({ settings, set, source }) {
  const browse = async () => {
    const dir = await call('choose_output_dir')
    if (dir) set({ outputDir: dir, outputMode: 'custom' })
  }
  return (
    <Section title="Save to">
      <Seg label="Save to" value={settings.outputMode} onChange={(outputMode) => set({ outputMode })}
           options={[['source', `Same as ${source}`], ['custom', 'Custom folder']]} />
      {settings.outputMode === 'custom' && <>
        <PathBox value={settings.outputDir} empty="No folder selected" onBrowse={browse} />
        <Check checked={settings.keepStructure} onChange={(keepStructure) => set({ keepStructure })}>Keep folder structure</Check>
      </>}
    </Section>
  )
}

export function IfExists({ settings, set }) {
  return (
    <Section title="If the file already exists">
      <Seg label="If the file already exists" value={settings.ifExists} onChange={(ifExists) => set({ ifExists })}
           options={[['skip', 'Skip'], ['rename', 'Rename'], ['overwrite', 'Overwrite']]} />
    </Section>
  )
}
