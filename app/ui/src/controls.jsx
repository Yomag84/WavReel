// Small form controls shared by the settings panels.
export function Section({ title, children }) {
  return <section><h3>{title}</h3>{children}</section>
}

/** Collapsible group for less common options. */
export function More({ title, children }) {
  return <details className="more"><summary>{title}</summary><div>{children}</div></details>
}

export function Field({ label, children }) {
  return <label className="field"><span>{label}</span>{children}</label>
}

export function Seg({ value, options, onChange, label }) {
  return (
    <div className="seg" role="group" aria-label={label} style={{ gridTemplateColumns: `repeat(${options.length}, 1fr)` }}>
      {options.map(([id, text]) => (
        <button key={id} type="button" className={value === id ? 'on' : ''} aria-pressed={value === id}
                onClick={() => onChange(id)}>{text}</button>
      ))}
    </div>
  )
}

export function Select({ label, value, options, onChange }) {
  return (
    <Field label={label}>
      <select value={value} onChange={(e) => onChange(options.find(([id]) => String(id) === e.target.value)[0])}>
        {options.map(([id, text]) => <option key={id} value={id}>{text}</option>)}
      </select>
    </Field>
  )
}

export function Check({ checked, onChange, title, children }) {
  return (
    <label className="check" title={title}>
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} /> {children}
    </label>
  )
}

export function Slider({ label, value, unit = '', onChange, ...range }) {
  return (
    <label className="slider">
      <span>{label} <b>{value}{unit}</b></span>
      <input type="range" value={value} onChange={(e) => onChange(Number(e.target.value))} {...range} />
    </label>
  )
}

export function Text({ label, value, onChange, ...props }) {
  return <Field label={label}><input type="text" value={value} onChange={(e) => onChange(e.target.value)} {...props} /></Field>
}

export function Num({ label, value, onChange, ...props }) {
  return <Field label={label}><input type="number" value={value} onChange={(e) => onChange(e.target.value === '' ? '' : Number(e.target.value))} {...props} /></Field>
}

export function Color({ label, value, onChange }) {
  return <Field label={label}><input type="color" value={value} onChange={(e) => onChange(e.target.value)} /></Field>
}

/** A chosen file or folder with Browse and an optional clear button. */
export function PathBox({ value, empty, onBrowse, onClear }) {
  return (
    <div className="pathbox">
      <span title={value}>{value ? <bdi>{value}</bdi> : empty}</span>
      {value && onClear && <button type="button" className="btn small" onClick={onClear}>Clear</button>}
      <button type="button" className="btn small" onClick={onBrowse}>Browse</button>
    </div>
  )
}
