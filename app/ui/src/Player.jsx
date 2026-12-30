import Hls from 'hls.js/light'
import { useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react'
import { call } from './api.js'
import { Check, Section, Seg, Select, Slider } from './controls.jsx'
import './player.css'

const SPEEDS = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2, 3, 4]
const PICTURE = { fit: 'contain', brightness: 100, contrast: 100, saturation: 100, rotate: 0, mirror: false }
const REPEATS = { off: 'Repeat is off', all: 'Repeating the playlist', one: 'Repeating this file' }
const SHORTCUTS = [
  ['Space or K', 'Play or pause'], ['← →', 'Back or forward 5 seconds'], ['J L', 'Back or forward 10 seconds'],
  [', .', 'Previous or next frame'], ['0 to 9', 'Jump to 0% to 90%'], ['Home End', 'Start or end'],
  ['P N', 'Previous or next file'], ['[ ]', 'Slower or faster'], ['Backspace', 'Normal speed'],
  ['↑ ↓', 'Volume'], ['M', 'Mute'], ['A B', 'Set the loop start or end'], ['X', 'Clear the loop'],
  ['R', 'Repeat'], ['C', 'Subtitles on or off'], ['S', 'Save a picture of this frame'],
  ['F', 'Full screen'], ['Esc', 'Leave full screen'],
]
const PATHS = {
  play: 'M7 4.5v15l12-7.5z', pause: 'M8 5v14M16 5v14', prev: 'M18 5v14L8 12zM6 5v14', next: 'M6 5v14l10-7zM18 5v14',
  back: 'M4 12a8 8 0 1 0 2.6-5.9M4 4v4.5h4.5', forward: 'M20 12a8 8 0 1 1-2.6-5.9M20 4v4.5h-4.5',
  frameBack: 'M15 6l-6 6 6 6', frameNext: 'M9 6l6 6-6 6', shuffle: 'M3 7h4l10 10h4M18 14l3 3-3 3M3 17h4l3-3M14 10l3-3h4M18 4l3 3-3 3',
  repeat: 'M4 11V9a3 3 0 0 1 3-3h13M17 3l3 3-3 3M20 13v2a3 3 0 0 1-3 3H4M7 21l-3-3 3-3',
  volume: 'M4 9.5v5h3.5L12 18.5v-13L7.5 9.5zM15.5 9a4 4 0 0 1 0 6M18 6.5a8 8 0 0 1 0 11', mute: 'M4 9.5v5h3.5L12 18.5v-13L7.5 9.5zM16 9.5l5 5M21 9.5l-5 5',
  camera: 'M4 8h3.5L9 5.5h6L16.5 8H20v11H4zM12 10.5a3 3 0 1 0 0 6 3 3 0 0 0 0-6', captions: 'M3 6h18v12H3zM7 14h4M13 14h4',
  pip: 'M3 5h18v14H3zM12 12h6v4h-6z', full: 'M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5', window: 'M9 4v5H4M20 9h-5V4M15 20v-5h5M4 15h5v5',
  panel: 'M3 5h18v14H3zM15 5v14', close: 'M6 6l12 12M18 6L6 18', note: 'M9 18V6l10-2v12M9 18a2.5 2.5 0 1 1-2.5-2.5A2.5 2.5 0 0 1 9 18M19 16a2.5 2.5 0 1 1-2.5-2.5A2.5 2.5 0 0 1 19 16',
}

export function Glyph({ name }) {
  return <svg className={`ic ${name === 'play' ? 'solid' : ''}`} viewBox="0 0 24 24" aria-hidden="true"><path d={PATHS[name]} /></svg>
}

function clock(s, long) {
  s = Math.max(0, Math.floor(s || 0))
  const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, sec = String(s % 60).padStart(2, '0')
  return h || long ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`
}
const clamp = (v, low, high) => Math.min(high, Math.max(low, v))

function Tool({ icon, label, keys, on, children, ...props }) {
  return (
    <button type="button" className={`tool ${on ? 'on' : ''}`} aria-label={label} aria-pressed={on === undefined ? undefined : !!on}
            title={keys ? `${label} (${keys})` : label} {...props}>
      {icon && <Glyph name={icon} />}{children}
    </button>
  )
}

/** Position bar: played and loaded parts, chapters, the A-B loop, a waveform for sound, frame previews for video. */
function Scrubber({ media, time, duration, buffered, loop, onSeek, live }) {
  const box = useRef(null)
  const [hover, setHover] = useState(null)
  const [drag, setDrag] = useState(null)
  const [frame, setFrame] = useState(null)
  const at = (e) => {
    const r = box.current.getBoundingClientRect()
    return clamp((e.clientX - r.left) / r.width, 0, 1) * duration
  }
  const step = Math.max(1, Math.round(duration / 200))
  const moment = hover === null ? null : Math.floor(hover / step) * step
  useEffect(() => {       // wait for the pointer to settle, so a quick sweep doesn't ask for every frame
    if (moment === null || !media?.frames) return
    const timer = setTimeout(() => setFrame(`${media.frames}${moment}`), 120)
    return () => clearTimeout(timer)
  }, [moment, media])
  useEffect(() => setFrame(null), [media])

  const shown = drag ?? time
  const pct = (t) => `${duration ? clamp(t / duration, 0, 1) * 100 : 0}%`
  const chapter = hover === null ? null : media?.chapters.findLast((c) => c.start <= hover)
  const enabled = !!media && duration > 0
  return (
    <div className={`scrub ${media?.wave ? 'wave' : ''}`} ref={box} role="slider" tabIndex={enabled ? 0 : -1} aria-label="Position"
         aria-disabled={!enabled} aria-valuemin={0} aria-valuemax={Math.round(duration)} aria-valuenow={Math.round(shown)}
         aria-valuetext={`${clock(shown)} of ${clock(duration)}`}
         onPointerDown={(e) => { if (!enabled || e.button) return; e.currentTarget.setPointerCapture(e.pointerId); setDrag(at(e)); if (live) onSeek(at(e)) }}
         onPointerMove={(e) => { if (!enabled) return; setHover(at(e)); if (drag !== null) { setDrag(at(e)); if (live) onSeek(at(e)) } }}
         onPointerUp={(e) => { if (drag !== null) { onSeek(at(e)); setDrag(null) } }}
         onPointerCancel={() => setDrag(null)} onPointerLeave={() => setHover(null)}>
      <div className="rail" style={media?.wave ? { maskImage: `url("${media.wave}")`, WebkitMaskImage: `url("${media.wave}")` } : undefined}>
        {buffered.map(([a, b]) => <i key={a} className="loaded" style={{ left: pct(a), width: `calc(${pct(b)} - ${pct(a)})` }} />)}
        <i className="played" style={{ width: pct(shown) }} />
      </div>
      {loop.a !== null && <i className="loop" style={{ left: pct(loop.a), right: loop.b === null ? undefined : `calc(100% - ${pct(loop.b)})` }} />}
      {media?.chapters.map((c) => c.start > 0 && <i key={c.start} className="mark" style={{ left: pct(c.start) }} />)}
      {enabled && <i className="knob" style={{ left: pct(shown) }} />}
      {hover !== null && enabled && (
        <div className="peek" style={{ left: `clamp(${media.frames ? 100 : 50}px, ${pct(hover)}, calc(100% - ${media.frames ? 100 : 50}px))` }}>
          {media.frames && <div className="still">{frame && <img src={frame} alt="" onError={() => setFrame(null)} />}</div>}
          {chapter && <span>{chapter.title}</span>}
          <b>{clock(hover)}</b>
        </div>
      )}
    </div>
  )
}

/** The player page. It stays mounted while other pages are open, so sound carries on. */
export default function Player({ ref, active, recursive, toast, onNow, onConvert, theater, setTheater }) {
  const video = useRef(null)
  const [list, setList] = useState([])
  const [current, setCurrent] = useState(null)        // path of the open file
  const [media, setMedia] = useState(null)            // its details from Python, including the address to play
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [waiting, setWaiting] = useState(false)
  const [playing, setPlaying] = useState(false)
  const [time, setTime] = useState(0)
  const [length, setLength] = useState(0)
  const [buffered, setBuffered] = useState([])
  const [volume, setVolume] = useState(1)
  const [muted, setMuted] = useState(false)
  const [rate, setRate] = useState(1)
  const [pitch, setPitch] = useState(true)
  const [repeat, setRepeat] = useState('off')
  const [shuffle, setShuffle] = useState(false)
  const [autoNext, setAutoNext] = useState(true)
  const [loop, setLoop] = useState({ a: null, b: null })
  const [picture, setPicture] = useState(PICTURE)
  const [track, setTrack] = useState(0)
  const [subs, setSubs] = useState([])                // choices: embedded tracks and files
  const [sub, setSub] = useState('')
  const [lastSub, setLastSub] = useState('')
  const [cues, setCues] = useState([])
  const [subSize, setSubSize] = useState(100)
  const [subDelay, setSubDelay] = useState(0)
  const [tab, setTab] = useState('list')
  const [panel, setPanel] = useState(true)
  const [countdown, setCountdown] = useState(false)
  const [idle, setIdle] = useState(false)
  const [dragged, setDragged] = useState(null)
  const hls = useRef(null)                            // plays files that are converted on the way
  const ticket = useRef(0)
  const resume = useRef(null)                         // what to do once the new file is ready
  const visited = useRef([])                          // for Previous while shuffling

  const duration = media?.duration || length
  const item = list.find((x) => x.path === current)
  const canPip = typeof document !== 'undefined' && (document.pictureInPictureEnabled
    || HTMLVideoElement.prototype.webkitSupportsPresentationMode?.call(document.createElement('video'), 'picture-in-picture'))

  // ---- opening files

  const load = useCallback(async (path, { play = true, at = 0, audio = 0, convert = false, same = false } = {}) => {
    const mine = ++ticket.current
    const v = video.current
    v.pause()
    hls.current?.destroy(); hls.current = null
    setCurrent(path); setError(''); setLoading(true); setWaiting(false)
    if (!same) {
      setMedia(null); setTime(0); setLength(0); setBuffered([]); setLoop({ a: null, b: null }); setTrack(0)
      setSubs([]); setSub(''); setCues([]); setSubDelay(0)
      v.removeAttribute('src'); v.load()
    }
    const info = await call('player_load', path, audio, convert).catch(() => ({ error: 'This file could not be opened' }))
    if (mine !== ticket.current) return
    if (info.error) { setLoading(false); setError(info.error); return }
    setMedia(info)
    if (!same) setSubs(info.subtitles)
    setList((l) => l.map((x) => (x.path === path ? { ...x, duration: info.duration, video: info.video } : x)))
    resume.current = { play, at }
    if (!info.converted) { v.src = info.url; v.load(); return }
    const patient = { default: { maxTimeToFirstByteMs: 60000, maxLoadTimeMs: 120000,
      timeoutRetry: { maxNumRetry: 1, retryDelayMs: 0, maxRetryDelayMs: 0 }, errorRetry: { maxNumRetry: 2, retryDelayMs: 300, maxRetryDelayMs: 1000 } } }
    const h = hls.current = new Hls({ startPosition: at, maxBufferLength: 24, backBufferLength: 60, fragLoadPolicy: patient })
    h.on(Hls.Events.ERROR, (_, problem) => {
      if (!problem.fatal || hls.current !== h) return
      if (problem.type === Hls.ErrorTypes.MEDIA_ERROR && !h.recovered) { h.recovered = true; h.recoverMediaError() }
      else failure.current()
    })
    h.loadSource(info.url)
    h.attachMedia(v)
  }, [])

  const add = useCallback((entries, playNow) => {
    if (!entries?.length) return 0
    const known = new Set(list.map((x) => x.path))
    const fresh = entries.filter((x) => !known.has(x.path))
    setList((l) => [...l, ...fresh])
    if (playNow || !current) load(entries[0].path)
    return fresh.length
  }, [list, current, load])

  useEffect(() => {       // fill in lengths one at a time, in the background
    const next = list.find((x) => x.duration === undefined && x.path !== current)
    if (!next || !active) return
    let alive = true
    call('player_duration', next.path).catch(() => 0).then((d) => alive
      && setList((l) => l.map((x) => (x.path === next.path && x.duration === undefined ? { ...x, duration: d } : x))))
    return () => { alive = false }
  }, [list, current, active])

  const browse = async (folders) => {
    const found = await call('player_pick', folders, recursive)
    if (folders && found && !found.length) toast('No media found, or no folder chosen')
    add(found)
  }

  const eject = () => {
    ticket.current++
    const v = video.current
    hls.current?.destroy(); hls.current = null
    v.pause(); v.removeAttribute('src'); v.load()
    setCurrent(null); setMedia(null); setError(''); setLoading(false); setWaiting(false); setPlaying(false)
    setTime(0); setLength(0); setBuffered([]); setLoop({ a: null, b: null }); setSubs([]); setSub(''); setCues([])
    call('player_stop')
  }
  const remove = (path) => {
    setList((l) => l.filter((x) => x.path !== path))
    visited.current = visited.current.filter((p) => p !== path)
    if (path === current) eject()
  }

  // ---- moving around

  const seek = useCallback((t) => {
    const v = video.current
    if (!media || !Number.isFinite(t)) return
    const to = clamp(t, 0, Math.max(0, duration - 0.05))
    if (v.readyState > 0) v.currentTime = to
    else if (resume.current) resume.current.at = to
    setTime(to)
  }, [media, duration])
  const nudge = (d) => seek(video.current.currentTime + d)
  const frameStep = (d) => {
    const v = video.current, fps = media?.fps || 25
    v.pause()
    seek((Math.floor(v.currentTime * fps + 0.01) + d + 0.5) / fps)
  }
  const toggle = useCallback(() => {
    const v = video.current
    if (!media) { if (current || list.length) load(current || list[0].path); return }
    if (loading) { resume.current = resume.current && { ...resume.current, play: !resume.current.play }; return }
    if (!v.paused) v.pause()
    else {
      if (v.ended || time >= duration - 0.1) seek(0)
      v.play().catch(() => {})
    }
  }, [media, loading, current, list, load, seek, time, duration])

  /** The file to play next (or before), or null at the end of the playlist. */
  const neighbour = useCallback((d) => {
    if (!list.length) return null
    const i = list.findIndex((x) => x.path === current)
    if (shuffle && d > 0) {
      let left = list.filter((x) => x.path !== current && !visited.current.includes(x.path))
      if (!left.length && repeat === 'all') { visited.current = []; left = list.filter((x) => x.path !== current) }
      return left.length ? left[Math.floor(Math.random() * left.length)].path : null
    }
    if (shuffle) return visited.current.at(-1) || null
    const n = i + d
    if (n >= 0 && n < list.length) return list[n].path
    return repeat === 'all' ? list[(n + list.length) % list.length].path : null
  }, [list, current, shuffle, repeat])
  const go = (d) => {
    if (d < 0 && video.current.currentTime > 3) return seek(0)
    const path = neighbour(d)
    if (!path) return d < 0 ? seek(0) : undefined
    if (shuffle) {
      if (d > 0 && current) visited.current.push(current)
      else visited.current.pop()
    }
    load(path)
  }
  const ended = () => {
    setPlaying(false)
    if (loop.a !== null) { seek(loop.a); video.current.play().catch(() => {}); return }
    if (repeat === 'one' || (repeat === 'all' && list.length === 1)) { seek(0); video.current.play().catch(() => {}); return }
    if (autoNext && neighbour(1)) go(1)
  }

  const setPoint = (which) => {
    const t = video.current.currentTime
    if (!media) return
    setLoop((l) => {
      const n = { ...l, [which]: t }
      if (which === 'b' && n.a === null) n.a = 0
      if (n.b !== null && n.b <= n.a + 0.1) return which === 'a' ? { a: t, b: null } : l
      return n
    })
  }

  // ---- settings that apply to every file

  useEffect(() => {
    const v = video.current
    v.volume = volume; v.muted = muted
    v.defaultPlaybackRate = v.playbackRate = rate
    v.preservesPitch = v.webkitPreservesPitch = pitch
  }, [volume, muted, rate, pitch, media])

  const chooseSub = useCallback(async (id) => {
    setSub(id); setCues([])
    if (!id) return
    setLastSub(id)
    const mine = ticket.current
    const got = await call('player_subtitles', current, id).catch(() => ({ error: 'These subtitles could not be read' }))
    if (mine !== ticket.current) return
    if (got.error || !got.cues.length) { setSub(''); toast(got.error || 'There is no text in these subtitles'); return }
    setCues(got.cues)
  }, [current, toast])
  const openSub = async () => {
    const chosen = await call('player_pick_subtitles')
    if (!chosen) return
    setSubs((s) => (s.some((x) => x.id === chosen.id) ? s : [chosen, ...s]))
    chooseSub(chosen.id)
  }
  const toggleSubs = () => {
    if (sub) return chooseSub('')
    const id = subs.some((s) => s.id === lastSub) ? lastSub : subs[0]?.id
    id ? chooseSub(id) : toast('This file has no subtitles. Open a subtitle file under Sound & text')
  }
  const chooseTrack = (id) => {
    setTrack(id)
    load(current, { same: true, audio: id, at: video.current.currentTime, play: !video.current.paused })
  }
  const snapshot = async () => {
    if (!media?.video) return
    const got = await call('player_snapshot', current, video.current.currentTime)
    toast(got.error || `Picture saved to ${got.path}`)
  }
  const pip = () => {
    const v = video.current
    if (v.webkitSetPresentationMode) v.webkitSetPresentationMode(v.webkitPresentationMode === 'picture-in-picture' ? 'inline' : 'picture-in-picture')
    else if (document.pictureInPictureElement) document.exitPictureInPicture()
    else v.requestPictureInPicture().catch(() => toast('Picture in picture is not available for this file'))
  }
  const changeVolume = (v) => { setVolume(clamp(Math.round(v * 100) / 100, 0, 1)); setMuted(false) }
  const changeRate = (d) => setRate((r) => SPEEDS[clamp(SPEEDS.indexOf(r) + d, 0, SPEEDS.length - 1)])
  const nextRepeat = () => setRepeat((r) => ({ off: 'all', all: 'one', one: 'off' })[r])

  // ---- following the video element

  useEffect(() => {       // smooth position, subtitles and loop points while playing
    if (!playing) return
    let id, last = 0
    const tick = (now) => {
      const v = video.current
      if (loop.b !== null && v.currentTime >= loop.b) v.currentTime = loop.a
      if (now - last > 66) { last = now; setTime(v.currentTime) }
      id = requestAnimationFrame(tick)
    }
    id = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(id)
  }, [playing, loop])

  const ready = () => {
    const v = video.current
    if (media?.video && !media.converted && !v.videoWidth) return failed()      // sound only: this PC can't show the picture
    if (Number.isFinite(v.duration)) setLength(v.duration)
    const todo = resume.current
    resume.current = null
    setLoading(false)
    v.playbackRate = rate
    if (todo?.at > 0) { v.currentTime = todo.at; setTime(todo.at) }
    if (todo?.play) v.play().catch(() => {})
  }
  const failed = () => {
    if (!media || (media.converted ? !hls.current : !video.current.getAttribute('src'))) return
    if (!media.converted) {     // this PC can't play it directly after all, so convert it instead
      load(current, { same: true, convert: true, audio: track, at: time, play: resume.current ? resume.current.play : true })
      return
    }
    setLoading(false); setWaiting(false); setPlaying(false)
    if (duration - time < 1.5 && time > 0) return ended()
    hls.current?.destroy(); hls.current = null
    setError('This file could not be played. It may be damaged or incomplete.')
  }
  const failure = useRef(failed)
  failure.current = failed
  const loaded = () => {
    const b = video.current.buffered
    setBuffered(Array.from({ length: b.length }, (_, i) => [b.start(i), b.end(i)]))
  }

  // ---- the rest of the app

  useImperativeHandle(ref, () => ({
    open: async (path) => add(await call('player_expand', [path], false), true),
    toggle, eject,
  }), [add, toggle])
  useEffect(() => {
    window.__playerDropped = (found) => {
      const n = add(found)
      toast(n ? `Added ${n} file${n === 1 ? '' : 's'}` : !found.length ? 'No media found' : 'Already in the playlist')
    }
  }, [add, toast])
  useEffect(() => { onNow(current && !error ? { name: media?.title || item?.name || '', playing } : null) }, [current, error, media, item?.name, playing, onNow])

  useEffect(() => {       // keyboard media keys and the Windows media controls
    const m = navigator.mediaSession
    if (!m) return
    try {
      m.metadata = media ? new MediaMetadata({ title: media.title || media.name, artist: media.artist, album: media.album,
        artwork: media.artwork ? [{ src: media.artwork }] : [] }) : null
    } catch { /* metadata is optional */ }
    const handlers = { play: toggle, pause: toggle, previoustrack: () => go(-1), nexttrack: () => go(1),
      seekbackward: () => nudge(-10), seekforward: () => nudge(10), seekto: (e) => seek(e.seekTime) }
    for (const [name, fn] of Object.entries(handlers)) {
      try { m.setActionHandler(name, media ? fn : null) } catch { /* not supported here */ }
    }
  })

  const wake = useRef(null)
  const move = () => {
    setIdle(false)
    clearTimeout(wake.current)
    wake.current = setTimeout(() => setIdle(true), 2500)
  }
  useEffect(() => () => clearTimeout(wake.current), [])

  const keys = useRef(null)
  keys.current = (e) => {
    const el = e.target
    if (e.metaKey || e.ctrlKey || e.altKey) return
    if (/^(TEXTAREA|SELECT)$/.test(el.tagName) || (el.tagName === 'INPUT' && !/^(range|checkbox)$/.test(el.type))) return
    if (el.type === 'range' && e.key.startsWith('Arrow')) return
    if (e.key === ' ' && /^(BUTTON|INPUT)$/.test(el.tagName) && el.type !== 'range') return
    if (el.getAttribute?.('role') === 'tab' && e.key.startsWith('Arrow')) return
    const act = {
      ' ': toggle, k: toggle, ArrowLeft: () => nudge(-5), ArrowRight: () => nudge(5), j: () => nudge(-10), l: () => nudge(10),
      ',': () => media?.video && frameStep(-1), '.': () => media?.video && frameStep(1),
      Home: () => seek(0), End: () => seek(duration), p: () => go(-1), n: () => go(1),
      '[': () => changeRate(-1), ']': () => changeRate(1), Backspace: () => setRate(1),
      ArrowUp: () => changeVolume(volume + 0.05), ArrowDown: () => changeVolume(volume - 0.05), m: () => setMuted((x) => !x),
      a: () => setPoint('a'), b: () => setPoint('b'), x: () => setLoop({ a: null, b: null }),
      r: nextRepeat, c: toggleSubs, s: snapshot, f: () => setTheater(!theater), Escape: () => theater && setTheater(false),
    }[e.key.length === 1 ? e.key.toLowerCase() : e.key] || (/^\d$/.test(e.key) && (() => seek(duration * e.key / 10)))
    if (act) { e.preventDefault(); move(); act() }
  }
  useEffect(() => {
    if (!active) return
    const down = (e) => keys.current(e)
    window.addEventListener('keydown', down)
    return () => window.removeEventListener('keydown', down)
  }, [active])

  const words = useMemo(() => {
    const t = time - subDelay
    return cues.filter(([a, b]) => t >= a && t < b).map((c) => c[2]).join('\n')
  }, [cues, time, subDelay])

  const total = list.reduce((s, x) => s + (x.duration || 0), 0)
  const turned = picture.rotate % 180 !== 0
  const chapterNow = media?.chapters.findLast((c) => c.start <= time + 0.05)
  const look = {
    objectFit: picture.fit,
    filter: picture.brightness + picture.contrast + picture.saturation === 300 ? undefined
      : `brightness(${picture.brightness}%) contrast(${picture.contrast}%) saturate(${picture.saturation}%)`,
    transform: `rotate(${picture.rotate}deg) scaleX(${picture.mirror ? -1 : 1})`,
    ...(turned ? { width: '100cqh', height: '100cqw' } : {}),
  }
  const adjust = (patch) => setPicture((p) => ({ ...p, ...patch }))
  const drop = (over) => {
    if (dragged && dragged !== over) {
      setList((l) => {
        const moved = l.find((x) => x.path === dragged), rest = l.filter((x) => x.path !== dragged)
        const down = l.indexOf(moved) < l.findIndex((x) => x.path === over)
        rest.splice(rest.findIndex((x) => x.path === over) + (down ? 1 : 0), 0, moved)
        return rest
      })
    }
    setDragged(null)
  }

  return (
    <div className={`player ${theater ? 'theater' : ''} ${idle && playing ? 'idle' : ''}`} hidden={!active} onPointerMove={move}>
      <div className="screen">
        <div className="stage" onClick={(e) => { if (media && e.detail === 1 && !e.target.closest('button')) toggle() }}
             onDoubleClick={(e) => { if (media && !e.target.closest('button')) { toggle(); setTheater(!theater) } }}>
          <video ref={video} playsInline preload="auto" className={media?.video ? '' : 'sound'} style={look}
                 onLoadedMetadata={ready} onError={() => { if (!hls.current) failed() }} onEnded={ended} onProgress={loaded}
                 onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onPlaying={() => setWaiting(false)}
                 onWaiting={() => setWaiting(true)} onCanPlay={() => setWaiting(false)} onSeeked={() => setWaiting(false)}
                 onTimeUpdate={(e) => { if (media && !loading) setTime(e.target.currentTime) }} />
          {media && !media.video && (
            <div className="nowplaying">
              {media.artwork ? <img src={media.artwork} alt="" /> : <div className="noart"><Glyph name="note" /></div>}
              <h2>{media.title || media.name}</h2>
              <p>{[media.artist, media.album].filter(Boolean).join(' · ')}</p>
            </div>
          )}
          {words && <div className="cues" style={{ fontSize: `calc(clamp(15px, 4.4cqh, 54px) * ${subSize / 100})` }}><span>{words}</span></div>}
          {!current && (
            <div className="blank">
              <div className="dropicon"><Glyph name="play" /></div>
              <h2>{list.length ? 'Choose a file from the playlist' : 'Drop videos, music or folders here'}</h2>
              <p>Plays almost any format. Files stay as they are.</p>
              <div className="row">
                <button className="btn primary" onClick={() => browse(false)}>Open files</button>
                <button className="btn" onClick={() => browse(true)}>Open folders</button>
              </div>
            </div>
          )}
          {error && (
            <div className="blank" role="alert">
              <h2>Can't play {item?.name || 'this file'}</h2><p>{error}</p>
              <div className="row">
                <button className="btn primary" onClick={() => load(current)}>Try again</button>
                {neighbour(1) && <button className="btn" onClick={() => go(1)}>Play next file</button>}
              </div>
            </div>
          )}
          {(loading || waiting) && !error && <div className="spinner" role="status" aria-label="Loading" />}
        </div>

        <div className="deck">
          <div className="times">
            <span className="now">{clock(time, duration >= 3600)}</span>
            <Scrubber media={media} time={time} duration={duration} buffered={buffered} loop={loop} onSeek={seek} live={!!media && !media.converted} />
            <button className="now" title="Switch between total and remaining time" onClick={() => setCountdown(!countdown)}>
              {countdown ? `-${clock(duration - time, duration >= 3600)}` : clock(duration, duration >= 3600)}
            </button>
          </div>
          <div className="controls">
            <div className="group">
              <Tool icon="shuffle" label="Shuffle" on={shuffle} onClick={() => { visited.current = []; setShuffle(!shuffle) }} />
              <Tool icon="repeat" label={REPEATS[repeat]} keys="R" on={repeat !== 'off'} onClick={nextRepeat}>{repeat === 'one' && <sup>1</sup>}</Tool>
              <span className="ab" role="group" aria-label="Loop a section">
                <Tool label="Loop from here" keys="A" on={loop.a !== null} disabled={!media} onClick={() => setPoint('a')}>A</Tool>
                <Tool label="Loop to here" keys="B" on={loop.b !== null} disabled={!media} onClick={() => setPoint('b')}>B</Tool>
                {loop.a !== null && <Tool icon="close" label="Clear the loop" keys="X" onClick={() => setLoop({ a: null, b: null })} />}
              </span>
            </div>
            <div className="group main">
              <Tool icon="prev" label="Previous file" keys="P" disabled={!media} onClick={() => go(-1)} />
              <Tool icon="back" label="Back 10 seconds" keys="J" disabled={!media} onClick={() => nudge(-10)} />
              {media?.video && <Tool icon="frameBack" label="Previous frame" keys="," onClick={() => frameStep(-1)} />}
              <button type="button" className="playbtn" aria-label={playing ? 'Pause' : 'Play'} title={`${playing ? 'Pause' : 'Play'} (Space)`}
                      disabled={!list.length || !!error} onClick={toggle}><Glyph name={playing ? 'pause' : 'play'} /></button>
              {media?.video && <Tool icon="frameNext" label="Next frame" keys="." onClick={() => frameStep(1)} />}
              <Tool icon="forward" label="Forward 10 seconds" keys="L" disabled={!media} onClick={() => nudge(10)} />
              <Tool icon="next" label="Next file" keys="N" disabled={!list.length} onClick={() => go(1)} />
            </div>
            <div className="group end">
              <select className="speed" aria-label="Speed" title="Speed ([ and ])" value={rate} onChange={(e) => { setRate(Number(e.target.value)); e.target.blur() }}>
                {SPEEDS.map((s) => <option key={s} value={s}>{s}×</option>)}
              </select>
              <Tool icon={muted || !volume ? 'mute' : 'volume'} label={muted ? 'Unmute' : 'Mute'} keys="M" on={muted} onClick={() => setMuted(!muted)} />
              <input className="volume" type="range" min="0" max="1" step="0.01" aria-label="Volume" aria-valuetext={`${Math.round(volume * 100)} percent`}
                     title={`Volume ${Math.round(volume * 100)}%`} value={muted ? 0 : volume} onChange={(e) => changeVolume(Number(e.target.value))} />
              <Tool icon="captions" label="Subtitles" keys="C" on={!!sub} disabled={!media} onClick={toggleSubs} />
              {media?.video && <Tool icon="camera" label="Save a picture of this frame" keys="S" onClick={snapshot} />}
              {media?.video && canPip && <Tool icon="pip" label="Picture in picture" onClick={pip} />}
              {!theater && <Tool icon="panel" label="Playlist and options" on={panel} onClick={() => setPanel(!panel)} />}
              <Tool icon={theater ? 'window' : 'full'} label={theater ? 'Leave full screen' : 'Full screen'} keys="F" onClick={() => setTheater(!theater)} />
            </div>
          </div>
        </div>
      </div>

      {panel && !theater && (
        <aside className="settings side">
          <div className="sidetabs" role="tablist" aria-label="Player options"
               onKeyDown={(e) => {
                 const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key]
                 if (!d) return
                 const all = [...e.currentTarget.children], n = all[(all.indexOf(e.target) + d + all.length) % all.length]
                 n.focus(); n.click()
               }}>
            {[['list', 'Playlist'], ['sound', 'Sound & text'], ['picture', 'Picture'], ['info', 'Info']].map(([id, label]) => (
              <button key={id} role="tab" aria-selected={tab === id} tabIndex={tab === id ? 0 : -1} onClick={() => setTab(id)}>{label}</button>
            ))}
          </div>

          {tab === 'list' && <div className="playlist">
            <div className="row">
              <button className="btn small primary" onClick={() => browse(false)}>Add files</button>
              <button className="btn small" onClick={() => browse(true)}>Add folders</button>
              <div className="spacer" />
              <button className="btn small ghost" disabled={!list.length} onClick={() => { visited.current = []; setList([]); eject() }}>Clear</button>
            </div>
            <ol>
              {list.map((x) => (
                <li key={x.path} className={`${x.path === current ? 'on' : ''} ${dragged === x.path ? 'moving' : ''}`} title={x.path}
                    draggable onDragStart={(e) => { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', x.name); setDragged(x.path) }}
                    onDragEnd={() => setDragged(null)} onDragOver={(e) => dragged && e.preventDefault()} onDrop={() => drop(x.path)}>
                  <button className="pick" aria-current={x.path === current || undefined} onClick={() => load(x.path)}>
                    <Glyph name={x.path === current && playing ? 'volume' : x.video ? 'play' : 'note'} /><span>{x.name}</span>
                  </button>
                  <time>{x.duration ? clock(x.duration) : ''}</time>
                  <Tool icon="close" label={`Remove ${x.name}`} onClick={() => remove(x.path)} />
                </li>
              ))}
            </ol>
            {!list.length && <p className="hint">Nothing here yet. Add files, or use the play button beside any file on the other pages.</p>}
            <Check checked={autoNext} onChange={setAutoNext}>Play the next file automatically</Check>
            {list.length > 0 && <p className="hint">{list.length} file{list.length === 1 ? '' : 's'} · {clock(total)}. Drag to change the order.</p>}
          </div>}

          {tab === 'sound' && <>
            <Section title="Sound">
              {media?.audio.length > 1
                ? <Select label="Audio track" value={track} onChange={chooseTrack} options={media.audio.map((a) => [a.id, a.label])} />
                : <p className="hint">{!media ? 'Open a file to see its audio tracks.' : media.audio.length ? 'This file has one audio track.' : 'This file has no sound.'}</p>}
              <Check checked={pitch} onChange={setPitch}>Keep the pitch when changing speed</Check>
            </Section>
            <Section title="Subtitles and lyrics">
              <Select label="Show" value={sub} onChange={chooseSub} options={[['', 'Off'], ...subs.map((s) => [s.id, s.label])]} />
              <button className="btn small" disabled={!media} onClick={openSub}>Open a subtitle file</button>
              <Slider label="Text size" unit="%" min="50" max="200" step="10" value={subSize} onChange={setSubSize} />
              <Slider label="Delay" unit=" s" min="-10" max="10" step="0.1" value={subDelay} onChange={setSubDelay} />
              <p className="hint">Use a positive delay if the text appears too early.</p>
            </Section>
          </>}

          {tab === 'picture' && <Section title="Picture">
            <Seg label="Fit" value={picture.fit} onChange={(fit) => adjust({ fit })} options={[['contain', 'Fit'], ['cover', 'Fill'], ['fill', 'Stretch']]} />
            <Slider label="Brightness" unit="%" min="50" max="200" step="5" value={picture.brightness} onChange={(brightness) => adjust({ brightness })} />
            <Slider label="Contrast" unit="%" min="50" max="200" step="5" value={picture.contrast} onChange={(contrast) => adjust({ contrast })} />
            <Slider label="Colour" unit="%" min="0" max="200" step="5" value={picture.saturation} onChange={(saturation) => adjust({ saturation })} />
            <span className="label">Rotate</span>
            <Seg label="Rotate" value={picture.rotate} onChange={(rotate) => adjust({ rotate })} options={[0, 90, 180, 270].map((r) => [r, `${r}°`])} />
            <Check checked={picture.mirror} onChange={(mirror) => adjust({ mirror })}>Mirror</Check>
            <button className="btn small" onClick={() => setPicture(PICTURE)}>Reset picture</button>
            <p className="hint">These only change how the video looks here. The file isn't touched.</p>
          </Section>}

          {tab === 'info' && <>
            {media && <Section title="File">
              <dl>
                <dt>Name</dt><dd>{media.name}</dd>
                <dt>Length</dt><dd>{clock(duration)}</dd>
                {media.details.map(([k, v]) => [<dt key={k}>{k}</dt>, <dd key={`${k}.`}>{v}</dd>])}
                <dt>File size</dt><dd>{(media.bytes / 1048576).toFixed(1)} MB</dd>
                <dt>Playing</dt><dd>{media.converted ? `Converted as it plays${media.video ? ', up to 1080p' : ''}` : 'Original file'}</dd>
              </dl>
              <div className="row">
                <button className="btn small" onClick={() => call('reveal', current)}>Show in Explorer</button>
                <button className="btn small" onClick={() => onConvert(media)}>{media.video ? 'Convert to audio' : 'Make a video'}</button>
              </div>
            </Section>}
            {media?.chapters.length > 0 && <Section title="Chapters">
              <ol className="chapters">
                {media.chapters.map((c) => (
                  <li key={c.start}><button className={c === chapterNow ? 'on' : ''} onClick={() => seek(c.start + 0.01)}><time>{clock(c.start)}</time>{c.title}</button></li>
                ))}
              </ol>
            </Section>}
            <Section title="Keyboard">
              <dl>{SHORTCUTS.map(([k, what]) => [<dt key={k}><kbd>{k}</kbd></dt>, <dd key={what}>{what}</dd>])}</dl>
            </Section>
          </>}
        </aside>
      )}
    </div>
  )
}
