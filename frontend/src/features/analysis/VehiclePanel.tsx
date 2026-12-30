import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { lazy, type PointerEvent, Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { useShallow } from 'zustand/react/shallow'
import { ApiError, api } from '../../api/client'
import type { Adjust, Group, SignalInfo, SurroundingsData, VehicleData, VehicleMethod, VehicleRole } from '../../api/types'
import { formatSeconds } from '../../shared/format'
import { useTheme } from '../../shared/theme'
import { Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { useProbeValues, useSettledView } from '../workspace/data'
import { hint, run } from '../workspace/shortcuts'
import { type Range, useWorkspace } from '../workspace/store'
import { AroundList, FunctionChips, FunctionList } from './AroundList'
import { type PartRow, PART_IDS, partRows } from './carParts'
import { ObjectTip, pick, useMarked, usePointed } from './ObjectTip'
import { objectsAt, seenId, type SourcesOf, sourcesOf } from './sources'
import { clockAt, clusterOf, measured } from './cluster'
import { Dashboard } from './Dashboard'
import { PartsList } from './PartsList'
import { autoStep, STEPS, stepPlay, usePlay } from './play'
import { PlayButton, PlaySpeed } from './PlayControls'
import { type Scene as Around, sceneAt, WALKER } from './surroundings'
import {
  adjustText, cameraAround, canMove, chosenSignals, type Camera, DASHBOARD_ROLES, type Draft, enlargeDashboard, fitCamera, LAMP_OF, lengthText, messageParts, METHODS, namesOf, partOf, pointAt, type Pose, poseAt, readout, ROLES, roundLength, showDashboard, toGround, toScreen, trustOf,
  useVehicle, type View, zoomAt,
} from './vehicle'
import { drawScene, trueSize } from './vehicleDrawing'
import { isFunction, sensorsOf } from './vehicleMap'
import { FUNCTION_NAMES } from './vehicleInputs'
import { VehicleSetup } from './VehicleSetup'

const Vehicle3D = lazy(() => import('./Vehicle3D'))
const CarPicture = lazy(() => import('./CarPicture'))
const ALL_PARTS: ReadonlySet<string> = new Set(PART_IDS)
const NO_ROWS: PartRow[] = []

const ALL: Range = { start: 0, end: Number.MAX_SAFE_INTEGER } // while the length of the recording is not known
const CHUNK = 60e9 // ns around P1 are read in full detail
const FOLLOW = 12 // px per metre
const SCENE = 10e9 // ns of everything around the car. It is much more than the path
const VIEWS: Record<View, { label: string; title: string }> = {
  path: { label: 'Path', title: 'The whole path' }, follow: { label: 'Follow the car', title: 'The car stays in the middle' },
  around: { label: 'Around the car', title: 'The car from close by, with the road ahead to the right' },
  '3d': { label: '3D', title: 'The car and the others in 3D. Drag to look from another side, right-click and drag to move, wheel to zoom' },
  parts: { label: 'Car parts', title: 'The car in parts. Choose a signal, and the picture points at the part that it is about' },
}

/** The car from above at P1, on the path it drives. */
export function VehiclePanel({ measurementId, groups, start, canLog }: { measurementId: string; groups: Group[]; start: string | null; canLog: boolean }) {
  const { draft, editing, path, whole, view: chosenView, camera, camera3d, hidden, closed, dashboard, large } = useVehicle()
  const setup = useQuery({ queryKey: ['vehicle-setup', measurementId], queryFn: () => api.vehicleSetup(measurementId), staleTime: Infinity, retry: false })
  const current: Draft | null = draft ?? setup.data ?? null
  const signals = useMemo(() => chosenSignals(current?.signals ?? {}, groups), [current, groups])
  const { full, p1 } = useWorkspace(useShallow((s) => ({ full: s.full, p1: s.probes?.p1 })))
  const drawn = useWorkspace((s) => s.panes.length > 0)
  const view = useSettledView()
  const playing = usePlay((s) => s.playing)

  const wanted = current && canMove(signals)
    ? { ...partOf(current, groups, false), options: { ...current.options, path: path && path !== 'straight' ? path : current.options.path } } : null
  const ask = (range: Range | null, enabled = true) => ({
    queryKey: ['vehicle', measurementId, wanted, range?.start, range?.end],
    queryFn: ({ signal }: { signal: AbortSignal }) => api.vehicle(measurementId, { ...wanted!, start_ns: range!.start, end_ns: range!.end }, signal),
    enabled: enabled && !!wanted && !!range,
    staleTime: Infinity, retry: false,
    refetchInterval: (q: { state: { data?: VehicleData | { status: 'pending' } } }) => (q.state.data?.status === 'pending' ? 600 : false as const),
  })
  const query = useQuery({ ...ask((whole ? full : view) ?? ALL), placeholderData: (old, last) => (JSON.stringify(last?.queryKey[2]) === JSON.stringify(wanted) ? keepPreviousData(old) : undefined) })
  const chunk = Math.floor((p1 ?? 0) / CHUNK)
  const around = (n: number): Range => ({ start: Math.max(n * CHUNK - 1e9, 0), end: (n + 1) * CHUNK + 1e9 })
  const near = useQuery(ask(around(chunk), p1 !== undefined))
  useQuery(ask(around(chunk + 1), playing && !!full && (chunk + 1) * CHUNK < full.end)) // before the car gets there
  const data = query.data?.status === 'ready' ? query.data : null
  const duration = data?.duration_ns
  useEffect(() => { if (duration) useWorkspace.getState().setDuration(duration) }, [duration])
  const close = near.data?.status === 'ready' ? near.data : data
  const pose = close && p1 !== undefined ? poseAt(close, p1) : null

  // Only the options that matter here, so that another path does not ask for everything again.
  const others = useMemo(() => {
    const part = current && partOf(current, groups, true)
    if (!part || !Object.keys(part.signals).length) return null
    return { ...part, options: { ...current.options, path: 'auto' as const, wheelbase: 2.7, ratio: 15, track: 1.55, wheel_radius: 0.32, speed_signal: false } }
  }, [current, groups])
  const look = (n: number, enabled: boolean) => ({
    queryKey: ['surroundings', measurementId, others, n],
    queryFn: ({ signal }: { signal: AbortSignal }) => api.surroundings(measurementId, { ...others!, start_ns: n * SCENE, end_ns: (n + 1) * SCENE }, signal),
    enabled: enabled && !!others, staleTime: Infinity, gcTime: 60_000, retry: false,
    refetchInterval: (q: { state: { data?: SurroundingsData | { status: 'pending' } } }) => (q.state.data?.status === 'pending' ? 600 : false as const),
  })
  const part = Math.floor((p1 ?? 0) / SCENE)
  const seen = useQuery(look(part, p1 !== undefined))
  for (const next of [1, 2]) useQuery(look(part + next, playing && !!full && (part + next) * SCENE < full.end))
  const surroundings = seen.data?.status === 'ready' ? seen.data : null
  const ownSpeed = pose ? close?.speed?.[pose.index] ?? null : null
  const scene = useMemo(() => (surroundings && others && p1 !== undefined ? sceneAt(surroundings, p1, others.options, ownSpeed, hidden) : null), [surroundings, others, p1, ownSpeed, hidden])
  const sensors = useMemo(() => (others ? sensorsOf(others) : []), [others])
  const hasFunctions = useMemo(() => !!others && Object.keys(others.signals).some(isFunction), [others])
  const sourcesFor = useMemo<SourcesOf>(() => (kind, n, sensor) => (others ? sourcesOf(others, groups, kind, n, sensor) : []), [others, groups])
  const second = p1 === undefined ? null : Math.floor(p1 / 1e9)
  const cluster = useMemo(() => {
    if (!dashboard || !close || !current) return null
    const gear = pose ? close.values.gear?.[pose.index] : null
    const says = gear == null ? '' : current.adjust.gear?.values[String(gear)] ?? signals.get('gear')?.value_table?.[String(gear)] ?? String(gear)
    const acceleration = pose && measured(close.values.acceleration_x?.[pose.index], signals.get('acceleration_x')?.unit ?? '', current.adjust.acceleration_x, pose.backwards)
    return clusterOf({ data: close, pose, ratio: current.options.ratio, gear: says, acceleration, clock: second === null ? null : clockAt(start, second * 1e9, !canLog), scene, known: FUNCTION_NAMES.filter((x) => Object.keys(others?.signals ?? {}).some((key) => key.startsWith(`function.${x}.`))) })
  }, [dashboard, close, current, pose, signals, scene, others, second, start, canLog])
  const names = useMemo(() => Object.values(namesOf(current ?? { signals: {}, adjust: {} }, groups)).map((x) => x.name), [current, groups])
  const mode: View = chosenView ?? (sensors.length ? 'around' : 'path')
  const inParts = mode === 'parts'
  const [there, setThere] = useState(ALL_PARTS) // the parts that the shown car has
  const rows = useMemo(() => (inParts && current ? partRows(current, groups, there) : NO_ROWS), [inParts, current, groups, there])

  if (setup.error) return <Notice tone="error">{setup.error.message}</Notice>
  if (!setup.data || !current) return <div className="empty"><Spinner label="Looking for the signals of the car" /></div>
  const open = editing || !setup.data.known || !canMove(signals)
  return (
    <div className="vehicle">
      <div className="xy-tools">
        <PlayButtons />
        {!inParts && (
          <div className="segmented" role="group" aria-label="Path">
            <button type="button" aria-pressed={!whole} onClick={() => useVehicle.setState({ whole: false, camera: null })}>Visible time</button>
            <button type="button" aria-pressed={whole} onClick={() => useVehicle.setState({ whole: true, camera: null })}>Whole recording</button>
          </div>
        )}
        <div className="segmented" role="group" aria-label="View">
          {(Object.keys(VIEWS) as View[]).map((v) => <button key={v} type="button" aria-pressed={mode === v} title={VIEWS[v].title} onClick={() => useVehicle.setState({ view: v, camera: null })}>{VIEWS[v].label}</button>)}
        </div>
        {!inParts && <button type="button" title="Undo zooming and moving" disabled={mode === '3d' ? !camera3d : !camera} onClick={() => useVehicle.setState(mode === '3d' ? { camera3d: null } : { camera: null })}>Fit</button>}
        <span className="spacer" />
        {!inParts && data && data.methods.length > 1 && (
          <label>Path from <select value={data.method} onChange={(e) => useVehicle.setState({ path: e.target.value as VehicleMethod, camera: null })}>
            {data.methods.map((m) => <option key={m} value={m}>{METHODS[m]}</option>)}
          </select></label>
        )}
        {!inParts && <button type="button" className="toggle" aria-pressed={dashboard} title={dashboard ? 'Switch the dashboard off' : 'Switch the dashboard on: speed, ACC, gear, lamps and what the driver assistance does'} onClick={() => showDashboard(!dashboard)}>Dashboard</button>}
        <IconButton icon="video" label={hint('video')} disabled={!drawn} onClick={() => run('video')} />
        {document.fullscreenEnabled && <IconButton icon="full" label="Full screen" onClick={(e) => { const all = e.currentTarget.closest('.vehicle')!; if (document.fullscreenElement) void document.exitFullscreen(); else void all.requestFullscreen() }} />}
        <button type="button" className="toggle" aria-pressed={open} disabled={open && !setup.data.known} onClick={() => useVehicle.setState({ editing: !editing, draft: null, offered: null, problems: [] })}>Signals</button>
      </div>
      <div className="vehicle-body">
        <div className="vehicle-main">
          {inParts ? (
            <Suspense fallback={<div className="empty"><Spinner label="Loading 3D" /></div>}><CarPicture measurementId={measurementId} rows={rows} there={there} onCar={setThere} /></Suspense>
          ) : !wanted ? <p className="empty">Choose a signal for the speed, or the two GPS signals.</p>
            : query.error ? (
              <>
                <Messages tone="error" texts={[query.error.message]} names={names} closed={closed} />
                <p className="empty">There is no picture of the car.{query.error instanceof ApiError && [400, 409, 413].includes(query.error.status) && <> Choose other signals under <b>Signals</b>.</>}</p>
              </>
            )
            : !data ? <div className="empty"><Spinner label="Calculating the path" /></div>
            : mode === '3d' ? (
              <Suspense fallback={<div className="empty"><Spinner label="Loading 3D" /></div>}><Vehicle3D data={data} pose={pose} t={p1} scene={scene} sensors={sensors} sourcesFor={sourcesFor} /></Suspense>
            ) : <Scene data={data} pose={pose} scene={scene} sensors={sensors} mode={mode} sourcesFor={sourcesFor} />}
          {!inParts && cluster && data && wanted && !query.error && <Dashboard cluster={cluster} large={large} onSize={() => enlargeDashboard(!large)} onClose={() => showDashboard(false)} />}
          {!inParts && data && wanted && !query.error && (
            <p className="vehicle-trust small muted">
              {[trustOf(data), ...data.notes, data.gaps > 0 && `The signals are missing in ${data.gaps === 1 ? 'one place' : `${data.gaps} places`}. After it, the path goes on where it stopped.`].filter(Boolean).join(' ')}
            </p>
          )}
          {inParts ? null : seen.error ? <Messages tone="error" texts={[seen.error.message]} names={names} closed={closed} />
            : <Messages tone="warning" texts={surroundings?.notes ?? []} names={names} closed={closed} />}
        </div>
        <aside>
          {open && <VehicleSetup measurementId={measurementId} groups={groups} setup={setup.data} current={current} />}
          {inParts && <PartsList rows={rows} />}
          {!inParts && signals.size > 0 && <Readouts dashboard={dashboard} measurementId={measurementId} signals={signals} adjust={current.adjust} data={close} pose={pose} />}
          {!inParts && hasFunctions && scene && <FunctionList functions={scene.functions} sourcesFor={sourcesFor} />}
          {!inParts && others && sensors.length > 0 && <AroundList scene={scene} sensors={sensors} sourcesFor={sourcesFor} />}
        </aside>
      </div>
    </div>
  )
}

/** One line for each. Who closes them does not see the same ones again in this recording. */
function Messages({ tone, texts, names, closed }: { tone: 'warning' | 'error'; texts: string[]; names: string[]; closed: string[] }) {
  const open = texts.filter((x) => !closed.includes(x))
  if (!open.length) return null
  return (
    <Notice tone={tone} onClose={() => useVehicle.setState({ closed: [...closed, ...open] })}>
      <ul className="vehicle-messages">
        {open.map((text) => <li key={text}>{messageParts(text, names).map((x, i) => (x.name ? <b key={i} title={x.name}>{x.text}</b> : x.text))}</li>)}
      </ul>
    </Notice>
  )
}

function PlayButtons() {
  const step = usePlay((s) => s.step)
  const t = useWorkspace((s) => s.probes?.p1)
  const auto = useWorkspace((s) => autoStep(s.view))
  return (
    <>
      <IconButton icon="stepBack" label={`P1 ${step ?? auto} s back`} onClick={() => stepPlay(-1)} />
      <span className="full-only"><PlayButton /></span>
      <IconButton icon="stepOn" label={`P1 ${step ?? auto} s on`} onClick={() => stepPlay(1)} />
      <select aria-label="Step of the two buttons" title="How far the two step buttons move P1. Auto follows the zoom of the graph." value={step ?? ''} onChange={(e) => usePlay.setState({ step: Number(e.target.value) || null })}>
        <option value="">Step: auto ({auto} s)</option>
        {STEPS.map((s) => <option key={s} value={s}>Step: {s} s</option>)}
      </select>
      <span className="full-only">
        <PlaySpeed />
        <output className="vehicle-time" title="Time of P1">{t === undefined ? '–' : `${formatSeconds(t, 3)} s`}</output>
      </span>
    </>
  )
}

/** The exact values at P1. While it moves, those next to it. */
function Readouts({ measurementId, signals, adjust, data, pose, dashboard }: { measurementId: string; signals: Map<VehicleRole, SignalInfo>; adjust: Record<string, Adjust>; data: VehicleData | null; pose: Pose | null; dashboard: boolean }) {
  const { values, current } = useProbeValues(measurementId, [...signals.values()].map((s) => s.id))
  const dragging = useWorkspace((s) => s.dragging)
  const calculated = pose && data?.from_wheels ? data.speed?.[pose.index] : undefined
  return (
    <dl className="vehicle-values">
      {calculated != null && (
        <div title="Of the middle of the rear axle, calculated from the wheels without those that slip"><dt>Calculated speed</dt><dd>{(Math.abs(calculated) * 3.6).toFixed(2)} km/h</dd></div>
      )}
      {ROLES.flatMap(({ role, label }) => {
        const signal = signals.get(role)
        if (!signal || (dashboard && DASHBOARD_ROLES.has(role))) return [] // it is in the dashboard, and the list is long
        const exact = values.get(signal.id)
        const value = current && !dragging && exact?.status === 'ready' ? exact.p1.value : pose ? data?.values[role]?.[pose.index] : undefined
        const own = adjust[role]
        const changed = own && typeof value === 'number' ? value * own.factor + own.offset : value
        const state = own?.values[String(value)] ?? signal.value_table?.[String(value)]
        const text = state ?? readout(changed, null, own?.unit || signal.unit, role === 'latitude' || role === 'longitude' ? 9 : 5)
        const lamp = LAMP_OF[role]
        return [<div key={role} title={[signal.name, adjustText(own)].filter(Boolean).join(': ')}><dt>{label}</dt><dd>{((role === 'brake' && pose && data?.braking?.[pose.index]) || pose?.slips.some((w) => w === role)) && <i className="brake-lamp" />}{lamp && pose?.lamps.includes(lamp) && <i className={`car-lamp ${lamp}`} />}{text}{pose?.slips.some((w) => w === role) && ', slips'}</dd></div>]
      })}
    </dl>
  )
}

function Scene({ data, pose, scene, sensors, mode, sourcesFor }: { data: VehicleData; pose: Pose | null; scene: Around | null; sensors: string[]; mode: View; sourcesFor: SourcesOf }) {
  const box = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  const [hovered, setHovered] = useState<number | null>(null)
  const [mouse, setMouse] = useState<{ x: number; y: number } | null>(null)
  const drag = useRef<{ x: number; y: number; camera: Camera; moved: boolean } | null>(null)
  const theme = useTheme((s) => s.theme)
  const chosen = useVehicle((s) => s.camera)
  const { p1, p2 } = useWorkspace(useShallow((s) => ({ p1: s.probes?.p1, p2: s.probeCount === 2 ? s.probes?.p2 : undefined })))
  const fitted = useMemo(() => fitCamera(data, size.width, size.height), [data, size])
  const camera: Camera = !pose || mode === 'path' ? chosen ?? fitted : mode === 'around' ? cameraAround(pose, size, chosen?.scale) : { x: pose.x, y: pose.y, scale: chosen?.scale ?? FOLLOW }
  const follow = mode !== 'path' && !!pose
  // Again for each picture, because the objects move while the mouse stays.
  const under = (at: { x: number; y: number }) => {
    if (!scene || !pose || !box.current || !trueSize(camera)) return []
    const area = box.current.getBoundingClientRect()
    const by = toGround(camera, at.x - area.left - size.width / 2, at.y - area.top - size.height / 2)
    const [dx, dy, cos, sin] = [camera.x + by.x - pose.x, camera.y + by.y - pose.y, Math.cos(pose.heading), Math.sin(pose.heading)]
    return objectsAt(scene.objects, dx * cos + dy * sin, dy * cos - dx * sin, 5 / camera.scale, WALKER)
  }
  const objects = mouse ? under(mouse) : []
  usePointed(objects.map(seenId))
  const marked = useMarked(scene, sourcesFor)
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
    drawScene(ctx, size, camera, data, pose, p1, scene, sensors, marked)
  }, [data, size, theme, camera.x, camera.y, camera.scale, camera.angle, pose, p1, scene, sensors, marked])

  function move(e: PointerEvent) {
    const start = drag.current
    if (start) {
      const [dx, dy] = [e.clientX - start.x, e.clientY - start.y]
      if (!start.moved && Math.hypot(dx, dy) < 4) return
      start.moved = true
      setHovered(null)
      setMouse(null)
      const by = toGround(start.camera, dx, dy)
      useVehicle.setState({ view: 'path', camera: { ...start.camera, x: start.camera.x - by.x, y: start.camera.y - by.y } })
      return
    }
    const here = { x: e.clientX, y: e.clientY }
    setMouse(here)
    if (under(here).length) return setHovered(null) // an object is above the path
    const at = box.current!.getBoundingClientRect()
    setHovered(pointAt(data, camera, size, e.clientX - at.left, e.clientY - at.top))
  }
  function up(e: PointerEvent) {
    const start = drag.current
    drag.current = null
    if (start && !start.moved && scene?.objects.length) {
      const found = under({ x: e.clientX, y: e.clientY }).map(seenId)
      if (found.length || hovered === null) return pick(found)
    }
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
    <div className={`vehicle-scene${point || objects.length ? ' over' : ''}`} ref={box} onPointerMove={move} onPointerLeave={() => { setHovered(null); setMouse(null) }} onPointerUp={up} onPointerCancel={() => { drag.current = null }}
      onPointerDown={(e) => { if (e.button) return; e.currentTarget.setPointerCapture(e.pointerId); drag.current = { x: e.clientX, y: e.clientY, camera, moved: false } }}>
      <canvas ref={canvas} style={size} role="img" aria-label="The car and its path from above" />
      {second && <b className="xy-probe p2" style={second}><span>P2</span></b>}
      <span className="vehicle-scale" style={{ width: bar * camera.scale }}>{lengthText(bar)}</span>
      {(data.method === 'gps' || data.method === 'all') && <span className="vehicle-north" title="North"><i style={{ transform: `rotate(${camera.angle ?? 0}rad)` }}><Icon name="up" /></i>N</span>}
      {!!scene?.objects.length && !outside && !trueSize(camera) && <span className="vehicle-hint">Zoom in to see the others on the road.</span>}
      {(outside || !pose) && <span className="vehicle-hint">{pose ? 'The car is outside of this picture.' : 'The position at P1 is not known.'}</span>}
      {scene && <FunctionChips functions={scene.functions} />}
      {mouse && objects.length > 0 && <ObjectTip seen={objects} at={mouse} sensors={sensors} sourcesFor={sourcesFor} />}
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
