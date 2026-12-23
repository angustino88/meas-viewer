import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { type PointerEvent, useEffect, useMemo, useRef, useState } from 'react'
import { useShallow } from 'zustand/react/shallow'
import { api } from '../../api/client'
import type { Group, SignalInfo, VehicleData, VehicleMethod, VehicleRole } from '../../api/types'
import { formatSeconds } from '../../shared/format'
import { useTheme } from '../../shared/theme'
import { Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { useProbeValues, useSettledView } from '../workspace/data'
import { hint } from '../workspace/shortcuts'
import { type Range, useWorkspace } from '../workspace/store'
import { SPEEDS, stepPlay, stopPlay, togglePlay, usePlay } from './play'
import { canMove, chosenSignals, type Camera, type Draft, fitCamera, lengthText, METHODS, pointAt, type Pose, poseAt, readout, ROLES, roundLength, toScreen, trustOf, useVehicle, zoomAt } from './vehicle'
import { drawScene } from './vehicleDrawing'
import { VehicleSetup } from './VehicleSetup'

const CHUNK = 60e9 // ns around P1 are read in full detail
const FOLLOW = 12 // px per metre

/** The car from above at P1, on the path it drives. */
export function VehiclePanel({ measurementId, groups }: { measurementId: string; groups: Group[] }) {
  const { draft, editing, path, whole, follow, camera } = useVehicle()
  const setup = useQuery({ queryKey: ['vehicle-setup', measurementId], queryFn: () => api.vehicleSetup(measurementId), staleTime: Infinity, retry: false })
  const current: Draft | null = draft ?? setup.data ?? null
  const signals = useMemo(() => chosenSignals(current?.signals ?? {}, groups), [current, groups])
  const { full, p1 } = useWorkspace(useShallow((s) => ({ full: s.full, p1: s.probes?.p1 })))
  const view = useSettledView()
  const playing = usePlay((s) => s.playing)
  useEffect(() => stopPlay, [])

  const wanted = current && canMove(signals)
    ? { signals: Object.fromEntries([...signals].map(([role, s]) => [role, s.id])), options: { ...current.options, path: path && path !== 'straight' ? path : current.options.path } } : null
  const ask = (range: Range | null, enabled = true) => ({
    queryKey: ['vehicle', measurementId, wanted, range?.start, range?.end],
    queryFn: ({ signal }: { signal: AbortSignal }) => api.vehicle(measurementId, { ...wanted!, start_ns: range!.start, end_ns: range!.end }, signal),
    enabled: enabled && !!wanted && !!range,
    staleTime: Infinity, retry: false,
    refetchInterval: (q: { state: { data?: VehicleData | { status: 'pending' } } }) => (q.state.data?.status === 'pending' ? 600 : false as const),
  })
  const query = useQuery({ ...ask(whole ? full : view), placeholderData: (old, last) => (JSON.stringify(last?.queryKey[2]) === JSON.stringify(wanted) ? keepPreviousData(old) : undefined) })
  const chunk = Math.floor((p1 ?? 0) / CHUNK)
  const around = (n: number): Range => ({ start: Math.max(n * CHUNK - 1e9, 0), end: (n + 1) * CHUNK + 1e9 })
  const near = useQuery(ask(around(chunk), p1 !== undefined))
  useQuery(ask(around(chunk + 1), playing && !!full && (chunk + 1) * CHUNK < full.end)) // before the car gets there
  const data = query.data?.status === 'ready' ? query.data : null
  const close = near.data?.status === 'ready' ? near.data : data
  const pose = close && p1 !== undefined ? poseAt(close, p1) : null

  if (setup.error) return <Notice tone="error">{setup.error.message}</Notice>
  if (!setup.data || !current) return <div className="empty"><Spinner label="Looking for the signals of the car" /></div>
  const open = editing || !setup.data.known || !canMove(signals)
  return (
    <div className="vehicle">
      <div className="xy-tools">
        <PlayButtons />
        <div className="segmented" role="group" aria-label="Path">
          <button type="button" aria-pressed={!whole} onClick={() => useVehicle.setState({ whole: false, camera: null })}>Visible time</button>
          <button type="button" aria-pressed={whole} onClick={() => useVehicle.setState({ whole: true, camera: null })}>Whole recording</button>
        </div>
        <button type="button" className="toggle" aria-pressed={follow} title="The car stays in the middle" onClick={() => useVehicle.setState({ follow: !follow, camera: null })}>Follow the car</button>
        <button type="button" title="Show the whole path again" disabled={!follow && !camera} onClick={() => useVehicle.setState({ follow: false, camera: null })}>Fit</button>
        <span className="spacer" />
        {data && data.methods.length > 1 && (
          <label>Path from <select value={data.method} onChange={(e) => useVehicle.setState({ path: e.target.value as VehicleMethod, camera: null })}>
            {data.methods.map((m) => <option key={m} value={m}>{METHODS[m]}</option>)}
          </select></label>
        )}
        <button type="button" className="toggle" aria-pressed={open} disabled={open && !setup.data.known} onClick={() => useVehicle.setState({ editing: !editing, draft: null })}>Signals</button>
      </div>
      <div className="vehicle-body">
        <div className="vehicle-main">
          {!wanted ? <p className="empty">Choose a signal for the speed, or the two GPS signals.</p>
            : query.error ? <Notice tone="error">{query.error.message}</Notice>
            : !data ? <div className="empty"><Spinner label="Calculating the path" /></div>
            : <Scene data={data} pose={pose} />}
          {data && wanted && !query.error && (
            <p className="vehicle-trust small muted">
              {[trustOf(data), ...data.notes, data.gaps > 0 && `The signals are missing in ${data.gaps === 1 ? 'one place' : `${data.gaps} places`}. After it, the path goes on where it stopped.`].filter(Boolean).join(' ')}
            </p>
          )}
        </div>
        <aside>
          {open && <VehicleSetup measurementId={measurementId} groups={groups} setup={setup.data} current={current} />}
          {signals.size > 0 && <Readouts measurementId={measurementId} signals={signals} data={close} pose={pose} />}
        </aside>
      </div>
    </div>
  )
}

function PlayButtons() {
  const { playing, speed } = usePlay()
  const t = useWorkspace((s) => s.probes?.p1)
  return (
    <>
      <IconButton icon="stepBack" label="P1 0.1 s back" onClick={() => stepPlay(-0.1)} />
      <IconButton icon={playing ? 'pause' : 'play'} className="on" label={hint('play')} aria-pressed={playing} onClick={togglePlay} />
      <IconButton icon="stepOn" label="P1 0.1 s on" onClick={() => stepPlay(0.1)} />
      <select aria-label="Speed of playing" value={speed} onChange={(e) => usePlay.setState({ speed: Number(e.target.value) })}>
        {SPEEDS.map((s) => <option key={s} value={s}>{s}×</option>)}
      </select>
      <output className="vehicle-time" title="Time of P1">{t === undefined ? '–' : `${formatSeconds(t, 3)} s`}</output>
    </>
  )
}

/** The exact values at P1. While it moves, those next to it. */
function Readouts({ measurementId, signals, data, pose }: { measurementId: string; signals: Map<VehicleRole, SignalInfo>; data: VehicleData | null; pose: Pose | null }) {
  const { values, current } = useProbeValues(measurementId, [...signals.values()].map((s) => s.id))
  const dragging = useWorkspace((s) => s.dragging)
  return (
    <dl className="vehicle-values">
      {ROLES.flatMap(({ role, label }) => {
        const signal = signals.get(role)
        if (!signal) return []
        const exact = values.get(signal.id)
        const value = current && !dragging && exact?.status === 'ready' ? exact.p1.value : pose ? data?.values[role]?.[pose.index] : undefined
        const text = readout(value, signal.value_table, signal.unit, role === 'latitude' || role === 'longitude' ? 9 : 5)
        return [<div key={role} title={signal.name}><dt>{label}</dt><dd>{role === 'brake' && pose?.braking && <i className="brake-lamp" />}{text}</dd></div>]
      })}
    </dl>
  )
}

function Scene({ data, pose }: { data: VehicleData; pose: Pose | null }) {
  const box = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  const [hovered, setHovered] = useState<number | null>(null)
  const drag = useRef<{ x: number; y: number; camera: Camera; moved: boolean } | null>(null)
  const theme = useTheme((s) => s.theme)
  const follow = useVehicle((s) => s.follow)
  const chosen = useVehicle((s) => s.camera)
  const { p1, p2 } = useWorkspace(useShallow((s) => ({ p1: s.probes?.p1, p2: s.probeCount === 2 ? s.probes?.p2 : undefined })))
  const fitted = useMemo(() => fitCamera(data, size.width, size.height), [data, size])
  const camera: Camera = follow && pose ? { x: pose.x, y: pose.y, scale: chosen?.scale ?? FOLLOW } : chosen ?? fitted
  const latest = useRef({ camera, size, follow })
  latest.current = { camera, size, follow }

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setSize({ width: Math.floor(entry!.contentRect.width), height: Math.floor(entry!.contentRect.height) }))
    observer.observe(box.current!)
    // Not with onWheel, because React does not let it keep the page from scrolling.
    const wheel = (e: WheelEvent) => {
      e.preventDefault()
      const { camera, size, follow } = latest.current
      const at = box.current!.getBoundingClientRect()
      const [left, top] = follow ? [size.width / 2, size.height / 2] : [e.clientX - at.left, e.clientY - at.top]
      useVehicle.setState({ camera: zoomAt(camera, size, left, top, Math.exp(-e.deltaY * (e.deltaMode ? 0.05 : 0.0015))) })
    }
    const element = box.current!
    element.addEventListener('wheel', wheel, { passive: false })
    return () => { observer.disconnect(); element.removeEventListener('wheel', wheel) }
  }, [])
  useEffect(() => setHovered(null), [data])

  useEffect(() => {
    if (!size.width || !size.height) return
    const ratio = devicePixelRatio
    const [width, height] = [Math.round(size.width * ratio), Math.round(size.height * ratio)]
    const c = canvas.current!
    if (c.width !== width || c.height !== height) Object.assign(c, { width, height })
    const ctx = c.getContext('2d')!
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
    ctx.clearRect(0, 0, size.width, size.height)
    drawScene(ctx, size, camera, data, pose, p1)
  }, [data, size, theme, camera.x, camera.y, camera.scale, pose, p1])

  function move(e: PointerEvent) {
    const start = drag.current
    if (start) {
      const [dx, dy] = [e.clientX - start.x, e.clientY - start.y]
      if (!start.moved && Math.hypot(dx, dy) < 4) return
      start.moved = true
      setHovered(null)
      useVehicle.setState({ follow: false, camera: { ...start.camera, x: start.camera.x - dx / start.camera.scale, y: start.camera.y + dy / start.camera.scale } })
      return
    }
    const at = box.current!.getBoundingClientRect()
    setHovered(pointAt(data, camera, size, e.clientX - at.left, e.clientY - at.top))
  }
  function up() {
    const start = drag.current
    drag.current = null
    if (!start || start.moved || hovered === null) return
    const s = useWorkspace.getState()
    s.setProbe('p1', data.t_ns[hovered]!)
    useWorkspace.getState().showProbe()
  }
  const place = (i: number) => toScreen(camera, size, data.x[i]!, data.y[i]!)
  const point = hovered !== null && data.x[hovered] != null ? place(hovered) : null
  const other = p2 === undefined ? null : poseAt(data, p2)
  const second = other && toScreen(camera, size, other.x, other.y)
  const car = pose && toScreen(camera, size, pose.x, pose.y)
  const outside = car && (car.left < 0 || car.top < 0 || car.left > size.width || car.top > size.height)
  const bar = roundLength(camera.scale)
  return (
    <div className={`vehicle-scene${point ? ' over' : ''}`} ref={box} onPointerMove={move} onPointerLeave={() => setHovered(null)} onPointerUp={up} onPointerCancel={() => { drag.current = null }}
      onPointerDown={(e) => { if (e.button) return; e.currentTarget.setPointerCapture(e.pointerId); drag.current = { x: e.clientX, y: e.clientY, camera, moved: false } }}>
      <canvas ref={canvas} style={size} role="img" aria-label="The car and its path from above" />
      {second && <b className="xy-probe p2" style={second}><span>P2</span></b>}
      <span className="vehicle-scale" style={{ width: bar * camera.scale }}>{lengthText(bar)}</span>
      {data.method === 'gps' && <span className="vehicle-north" title="North"><Icon name="up" />N</span>}
      {(outside || !pose) && <span className="vehicle-hint">{pose ? 'The car is outside of this picture.' : 'The position at P1 is not known.'}</span>}
      {point && (
        <>
          <i className="xy-ring" style={point} />
          <dl className="xy-tip" style={{ top: Math.max(Math.min(point.top - 20, size.height - 50), 4), ...(point.left > size.width / 2 ? { right: size.width - point.left + 12 } : { left: point.left + 12 }) }}>
            <dt>Time</dt><dd>{formatSeconds(data.t_ns[hovered!]!, 3)} s</dd>
            <dd className="muted small">Click to move P1 here</dd>
          </dl>
        </>
      )}
    </div>
  )
}
