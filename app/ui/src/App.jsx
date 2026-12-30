import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { call } from './api.js'
import AudioSettings from './AudioSettings.jsx'
import DownloadSettings from './DownloadSettings.jsx'
import Player, { Glyph } from './Player.jsx'
import { loadSettings, PAGES, saveSettings } from './settings.js'
import VideoSettings from './VideoSettings.jsx'

const FILTERS = [
  { id: 'all', label: 'All' },
  { id: 'queued', label: 'Queued' },
  { id: 'running', label: 'In progress' },
  { id: 'done', label: 'Done' },
  { id: 'problem', label: 'Problems' },
]
const STATUS_LABEL = {
  queued: 'Queued', running: 'Working', done: 'Done',
  skipped: 'Skipped', error: 'Failed', cancelled: 'Cancelled',
}

function fmtSize(bytes) {
  if (!bytes) return '—'
  const u = ['B', 'KB', 'MB', 'GB', 'TB']
  let i = 0
  while (bytes >= 1024 && i < u.length - 1) { bytes /= 1024; i++ }
  return `${bytes.toFixed(i > 1 ? 1 : 0)} ${u[i]}`
}

function fmtTime(s) {
  s = Math.round(s || 0)
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}`
           : `${m}:${String(sec).padStart(2, '0')}`
}

export default function App() {
  const [settings, setSettings] = useState(loadSettings)
  const [links, setLinks] = useState('')
  const [gpu, setGpu] = useState({})
  const [info, setInfo] = useState({ cpus: 4, ffmpeg: true })
  const [jobs, setJobs] = useState(() => new Map())
  const [order, setOrder] = useState([])
  const [meta, setMeta] = useState({ counts: {}, total: 0, running: false, overall: 0, elapsed: 0, outputDir: '' })
  const [selected, setSelected] = useState(() => new Set())
  const [filter, setFilter] = useState('all')
  const [query, setQuery] = useState('')
  const [dragging, setDragging] = useState(false)
  const [toast, setToast] = useState('')
  const [busy, setBusy] = useState(false)
  const [now, setNow] = useState(null)               // what the player has open
  const [theater, setTheaterState] = useState(false)
  const player = useRef(null)
  const sync = useRef({ rev: 0, epoch: -1 })

  const target = settings.page
  const page = PAGES.find((p) => p.id === target) || PAGES[0]
  const downloading = target === 'download'
  const inPlayer = target === 'player'
  const plural = (n) => `${n} ${page.noun}${n === 1 ? '' : 's'}`

  useEffect(() => {
    saveSettings(settings)
    window.__target = settings.page
    window.__recursive = settings.recursive
  }, [settings])

  const set = (patch) => setSettings((s) => ({ ...s, ...patch }))

  const showToast = useCallback((msg) => {
    setToast(msg)
    clearTimeout(showToast.t)
    showToast.t = setTimeout(() => setToast(''), 2600)
  }, [])

  const refresh = useCallback(async () => {
    const st = await call('state', target, sync.current.rev, sync.current.epoch)
    if (target !== window.__target) return st      // the page changed while waiting
    sync.current = { rev: st.rev, epoch: st.epoch }
    if (st.full) {
      setJobs(new Map(st.jobs.map((j) => [j.id, j])))
      setOrder(st.order)
      setSelected((sel) => new Set([...sel].filter((id) => st.order.includes(id))))
    } else if (st.jobs.length) {
      setJobs((prev) => {
        const next = new Map(prev)
        st.jobs.forEach((j) => next.set(j.id, j))
        return next
      })
      setOrder((prev) => {
        const known = new Set(prev)
        const added = st.jobs.filter((j) => !known.has(j.id)).map((j) => j.id)
        return added.length ? [...prev, ...added] : prev
      })
    }
    setMeta({ counts: st.counts, total: st.total, running: st.running,
              overall: st.overall, elapsed: st.elapsed, outputDir: st.outputDir })
    return st
  }, [target])

  // Poll the backend: fast while converting, slow when idle.
  useEffect(() => {
    if (target === 'player') return
    let alive = true, timer
    const tick = async () => {
      let st
      try { st = await refresh() } catch { /* backend not ready yet */ }
      if (alive) timer = setTimeout(tick, st?.running ? 300 : 1200)
    }
    sync.current = { rev: 0, epoch: -1 }      // each page has its own queue
    tick()
    return () => { alive = false; clearTimeout(timer) }
  }, [refresh, target])

  // Full screen is the real window; the page only hides everything except the player.
  const setTheater = (on) => {
    if (on !== theater) { setTheaterState(on); call('fullscreen') }
  }
  useEffect(() => {
    if (!theater) return
    let filled = false          // left with the green button or the menu instead of ours
    const check = () => {
      if (window.innerHeight >= window.screen.height - 40) filled = true
      else if (filled) setTheaterState(false)
    }
    check()
    window.addEventListener('resize', check)
    return () => window.removeEventListener('resize', check)
  }, [theater])

  useEffect(() => {
    call('info').then(setInfo).catch(() => {})
    call('gpu').then(setGpu).catch(() => {})
  }, [])

  // Drag & drop: only the Python side knows the actual paths.
  useEffect(() => {
    let depth = 0
    // false while reordering the playlist
    const files = (e) => [...(e.dataTransfer?.types || [])].some((t) => t === 'Files' || t === 'text/uri-list')
    // without this, WebKit leaves the app and opens the dropped file instead
    const over = (e) => { if (files(e)) { e.preventDefault(); e.dataTransfer.dropEffect = 'copy' } }
    const enter = (e) => {
      if (!files(e)) return
      e.preventDefault(); depth++; setDragging(true)
    }
    // A null relatedTarget means the drag left the window (or was cancelled), which
    // also covers dragleave events the counter missed and would otherwise strand the overlay.
    const leave = (e) => { depth = Math.max(0, depth - 1); if (!depth || !e.relatedTarget) { depth = 0; setDragging(false) } }
    const drop = async (e) => {
      depth = 0; setDragging(false)
      if (!files(e)) return
      e.preventDefault()
      const paths = await call('take_dropped')
      const recursive = window.__recursive !== false
      if (!paths?.length) return
      if (window.__target === 'player') { window.__playerDropped(await call('player_expand', paths, recursive)); return }
      const n = await call('add_paths', window.__target || 'audio', paths, recursive)
      showToast(n ? `Added ${plural(n)}` : downloading ? 'Paste links here instead of dropping files' : `No new ${page.noun}s found`)
      refresh()
    }
    window.addEventListener('dragenter', enter, true)
    window.addEventListener('dragleave', leave, true)
    window.addEventListener('dragover', over, true)
    window.addEventListener('drop', drop, true)
    return () => {
      window.removeEventListener('dragenter', enter, true)
      window.removeEventListener('dragleave', leave, true)
      window.removeEventListener('dragover', over, true)
      window.removeEventListener('drop', drop, true)
    }
  }, [refresh, showToast]) // eslint-disable-line -- refresh changes with the page

  const act = async (name, ...args) => {
    setBusy(true)
    try {
      const res = await call(name, target, ...args)
      await refresh()
      return res
    } finally {
      setBusy(false)
    }
  }

  const addFiles = async () => {
    const n = await act('pick_files', settings.recursive)
    if (n) showToast(`Added ${plural(n)}`)
  }
  const addFolders = async () => {
    const n = await act('pick_folders', settings.recursive)
    if (n !== undefined) showToast(n ? `Added ${plural(n)}` : `No new ${page.noun}s in the selected folder(s)`)
  }
  const addLinks = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      const n = await call('add_links', links, settings.download, settings.download.playlist)
      if (n) setLinks('')
      showToast(n ? `Added ${plural(n)}` : 'No new links found. Links start with http')
      await refresh()
    } finally {
      setBusy(false)
    }
  }
  const openPage = (id) => {
    setJobs(new Map()); setOrder([]); setSelected(new Set()); setFilter('all'); setQuery('')
    setMeta({ counts: {}, total: 0, running: false, overall: 0, elapsed: 0, outputDir: '' })
    set({ page: id })
  }

  const play = (path) => { openPage('player'); player.current.open(path) }
  const convertFromPlayer = async (media) => {
    const to = media.video ? 'audio' : 'video'
    const n = await call('add_paths', to, [media.path], false)
    openPage(to)
    showToast(n ? `Added ${media.name}` : 'Already in the list')
  }

  const start = async () => {
    if (!downloading && settings.outputMode === 'custom' && !settings.outputDir) {
      showToast('Choose an output folder first')
      return
    }
    const own = target === 'audio' ? {} : { workers: settings[target].workers }
    if (downloading) own.outputDir = settings.download.outputDir || info.downloads
    const ok = await act('start', { ...settings, workers: settings.workers || info.cpus, ...own })
    if (!ok) showToast(downloading ? 'Nothing to download' : 'Nothing queued to convert')
  }

  const counts = meta.counts
  const queued = counts.queued || 0
  const finished = (counts.done || 0) + (counts.skipped || 0) + (counts.error || 0) + (counts.cancelled || 0)
  const problems = (counts.error || 0) + (counts.cancelled || 0)

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase()
    return order.map((id) => jobs.get(id)).filter((j) => {
      if (!j) return false
      if (filter === 'problem' && !['error', 'cancelled'].includes(j.status)) return false
      if (filter === 'done' && !['done', 'skipped'].includes(j.status)) return false
      if (['queued', 'running'].includes(filter) && j.status !== filter) return false
      return !q || `${j.src} ${j.name}`.toLowerCase().includes(q)
    })
  }, [order, jobs, filter, query])

  const totalSize = useMemo(() => {
    let s = 0
    jobs.forEach((j) => { s += j.size })
    return s
  }, [jobs])

  const allSelected = visible.length > 0 && visible.every((j) => selected.has(j.id))
  const toggleAll = () => setSelected(allSelected ? new Set() : new Set(visible.map((j) => j.id)))
  const toggle = (id) => setSelected((s) => {
    const n = new Set(s)
    n.has(id) ? n.delete(id) : n.add(id)
    return n
  })

  const previewId = selected.size ? order.find((id) => selected.has(id)) : order[0]
  const running = meta.running
  const pct = Math.round(meta.overall * 100)
  const eta = running && meta.overall > 0.02 ? meta.elapsed / meta.overall - meta.elapsed : 0

  return (
    // a clicked button gives up the focus, so Space goes back to meaning play or pause
    <div className={`app ${theater ? 'theater' : ''}`}
         onClick={(e) => { if (e.detail && document.activeElement?.tagName === 'BUTTON') document.activeElement.blur() }}>
      <header className="topbar">
        <div className="brand">
          <img className="logo" src="./logo.svg" alt="" />
          <h1>WavReel</h1>
        </div>
        {now && !inPlayer && (
          <div className="nowchip">
            <button className="tool" aria-label={now.playing ? 'Pause' : 'Play'} title={now.playing ? 'Pause' : 'Play'} onClick={() => player.current.toggle()}>
              <Glyph name={now.playing ? 'pause' : 'play'} />
            </button>
            <button className="name" title={`Go to the player: ${now.name}`} onClick={() => openPage('player')}>{now.name}</button>
          </div>
        )}
        <nav className="tabs" aria-label="Pages">
          {PAGES.map((p) => (
            <button key={p.id} className={target === p.id ? 'on' : ''} aria-current={target === p.id ? 'page' : undefined}
                    onClick={() => target !== p.id && openPage(p.id)}>{p.label}</button>
          ))}
        </nav>
        {!info.ffmpeg && <div className="warn">ffmpeg not found — conversions will fail</div>}
      </header>

      <Player ref={player} active={inPlayer} recursive={settings.recursive} toast={showToast} onNow={setNow}
              onConvert={convertFromPlayer} theater={theater} setTheater={setTheater} />

      {!inPlayer && <><div className="body">
        <main className="queue">
          {downloading && (
            <form className="links" onSubmit={addLinks}>
              <textarea rows="2" aria-label="Video links" placeholder="Paste one or more video links"
                        value={links} onChange={(e) => setLinks(e.target.value)}
                        onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) addLinks(e) }} />
              <button className="btn primary" disabled={busy || !links.trim()}>Add links</button>
            </form>
          )}
          <div className="toolbar">
            {downloading ? (
              <label className="check" title="When a link is part of a playlist or channel, add its other videos too">
                <input type="checkbox" checked={settings.download.playlist} onChange={(e) => set({ download: { ...settings.download, playlist: e.target.checked } })} />
                Add whole playlists
              </label>
            ) : <>
            <button className="btn primary" onClick={addFiles} disabled={busy}>
              <Icon d="M12 5v14M5 12h14" /> Add files
            </button>
            <button className="btn" onClick={addFolders} disabled={busy}>
              <Icon d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" /> Add folders
            </button>
            <label className="check" title="Also look inside subfolders when adding folders">
              <input type="checkbox" checked={settings.recursive} onChange={(e) => set({ recursive: e.target.checked })} />
              Subfolders
            </label>
            </>}
            <div className="spacer" />
            <button className="btn ghost" disabled={!selected.size || running}
                    onClick={() => act('remove', [...selected]).then(() => setSelected(new Set()))}>
              Remove{selected.size ? ` (${selected.size})` : ''}
            </button>
            <button className="btn ghost" disabled={!finished || running} onClick={() => act('clear', true)}>Clear finished</button>
            <button className="btn ghost" disabled={!meta.total || running} onClick={() => act('clear', false)}>Clear all</button>
          </div>

          <div className="filters">
            {FILTERS.map((f) => {
              const n = f.id === 'all' ? meta.total
                : f.id === 'done' ? (counts.done || 0) + (counts.skipped || 0)
                : f.id === 'problem' ? problems : counts[f.id] || 0
              return (
                <button key={f.id} className={`chip ${filter === f.id ? 'on' : ''}`} onClick={() => setFilter(f.id)}>
                  {f.label} <span>{n}</span>
                </button>
              )
            })}
            <div className="spacer" />
            <input className="search" placeholder="Search" aria-label="Search the list" value={query} onChange={(e) => setQuery(e.target.value)} />
          </div>

          {meta.total === 0 ? (
            <div className="empty">
              <div className="dropicon">
                <svg viewBox="0 0 24 24"><path d="M12 3v12M7 10l5 5 5-5" /><path d="M5 21h14" /></svg>
              </div>
              <h2>{page.drop}</h2>
              <p>{page.hint}</p>
              {!downloading && <div className="row">
                <button className="btn primary" onClick={addFiles}>Add files</button>
                <button className="btn" onClick={addFolders}>Add folders</button>
              </div>}
              <small>{(info.extensions?.[target] || []).join('  ')}</small>
            </div>
          ) : (
            <div className="table">
              <div className="thead">
                <input type="checkbox" checked={allSelected} onChange={toggleAll} aria-label="Select all" />
                <span>{downloading ? 'Video' : 'File'}</span><span className="r">Size</span><span>Status</span><span>Progress</span>
              </div>
              <div className="tbody">
                {visible.map((j) => (
                  <Row key={j.id} job={j} selected={selected.has(j.id)} onToggle={toggle}
                       onReveal={(p) => call('reveal', p)} onPlay={play} />
                ))}
                {visible.length === 0 && <div className="none">No files match this filter.</div>}
              </div>
            </div>
          )}
        </main>

        <aside className="settings">
          <fieldset disabled={running}>
            {target === 'audio' && <AudioSettings settings={settings} set={set} info={info} />}
            {target === 'video' && <VideoSettings settings={settings} set={set} info={info} gpu={gpu} jobId={previewId} running={running} />}
            {downloading && <DownloadSettings settings={settings} set={set} info={info} />}
          </fieldset>
        </aside>
      </div>

      <footer className="bottombar">
        <div className="stats">
          <div className="overall"><div style={{ width: `${pct}%` }} /></div>
          <div className="line">
            <span><b>{meta.total}</b> {downloading ? 'video' : 'file'}{meta.total === 1 ? '' : 's'}{totalSize ? ` · ${fmtSize(totalSize)}` : ''}</span>
            {(meta.total > 0) && <span>{counts.done || 0} done{counts.skipped ? ` · ${counts.skipped} skipped` : ''}{problems ? ` · ${problems} failed/cancelled` : ''}</span>}
            {meta.elapsed > 0 && <span>{fmtTime(meta.elapsed)} elapsed{eta ? ` · ~${fmtTime(eta)} left` : ''}</span>}
            {running && <span>{pct}%</span>}
          </div>
        </div>
        <div className="actions">
          {meta.outputDir && !running && <button className="btn ghost" onClick={() => call('reveal', meta.outputDir)}>Open output</button>}
          {!running && problems + (counts.done || 0) + (counts.skipped || 0) > 0 && queued === 0 &&
            <button className="btn" onClick={() => act('requeue')}>{downloading ? 'Download again' : 'Convert again'}</button>}
          {running
            ? <button className="btn danger big" onClick={() => act('cancel')}>Cancel</button>
            : <button className="btn primary big" onClick={start} disabled={!queued || busy}>
                {downloading ? 'Download' : 'Convert'} {queued ? `${queued} ${downloading ? 'video' : 'file'}${queued > 1 ? 's' : ''}` : ''}
              </button>}
        </div>
      </footer></>}

      {dragging && <div className="dropzone"><div>{downloading ? 'Paste links instead of dropping files' : inPlayer ? 'Drop media or folders to play them' : `Drop ${page.noun}s or folders to add them`}</div></div>}
      {toast && <div className="toast">{toast}</div>}
    </div>
  )
}

function Row({ job, selected, onToggle, onReveal, onPlay }) {
  const p = Math.round(job.progress * 100)
  return (
    <div className={`tr ${selected ? 'sel' : ''}`} onClick={() => onToggle(job.id)}>
      <input type="checkbox" checked={selected} onChange={() => onToggle(job.id)} onClick={(e) => e.stopPropagation()} />
      <div className="file">
        {!/^https?:/.test(job.src) && <button className="tool" aria-label={`Play ${job.name}`} title="Play the original" onClick={(e) => { e.stopPropagation(); onPlay(job.src) }}><Glyph name="play" /></button>}
        <div>
        <div className="name" title={job.src}>{job.name}</div>
        <div className={/^https?:/.test(job.src) ? 'folder link-detail' : 'folder'} title={job.folder}>{'\u200e' + job.folder}</div>
        </div>
      </div>
      <span className="r muted">{fmtSize(job.size)}</span>
      <span className={`badge ${job.status}`} title={job.message}>
        {STATUS_LABEL[job.status]}{job.mode === 'copy' && job.status === 'done' ? ' · fast' : ''}
      </span>
      <div className="prog">
        {job.status === 'running' && <><div className="bar"><div style={{ width: `${p}%` }} /></div><span title={job.message}>{p}%{/MB\/s/.test(job.message) ? ` · ${job.message}` : ''}</span></>}
        {job.status === 'error' && <span className="err" title={job.message}>{job.message}</span>}
        {(job.status === 'done' || job.status === 'skipped') && job.dest && (<>
          <button className="link" onClick={(e) => { e.stopPropagation(); onPlay(job.dest) }}>Play</button>
          <button className="link" onClick={(e) => { e.stopPropagation(); onReveal(job.dest) }} title={job.dest}>
            Show file{job.status === 'done' && job.elapsed ? ` · ${job.elapsed}s` : ''}
          </button>
        </>)}
      </div>
    </div>
  )
}

function Icon({ d }) {
  return <svg className="ic" viewBox="0 0 24 24"><path d={d} /></svg>
}
