import { useEffect, useRef } from 'react'
import uPlot from 'uplot'
import type { SeriesData } from '../../api/types'
import { shorten } from '../../shared/format'
import { cssVar, useTheme } from '../../shared/theme'
import { drawn, previewSample } from '../workspace/data'
import { type PlottedSignal, PROBES, useWorkspace, yKey } from '../workspace/store'
import { dashOf, isOutline, markerPath, stepped } from '../workspace/style'
import { distance, eachPoint, type Frame, place, trace } from './curve'
import { axisTextRoom, axisTextWidth } from './fit'
import { dotTimes, useGrid } from './grid'
import { type Touch, touchCurves, useHover } from './hover'
import { axisBase, axisNumber, type Base, POWERS } from './numbers'
import { hasPoints, nearestSample, pointRadius } from './samples'
import { compact, rangeFor, scaleKey, shownAxes, ticksBetween } from './scales'
import { timeTicks, toX } from './time'

export const RIGHT = 14
const REACH = 30 // pixels between the pointer and a curve that still belongs to it

/** A canvas does not know CSS variables. */
const paintOf = (s: PlottedSignal) => s.style.custom ?? cssVar(`--series-${s.color + 1}`)
/** The same color, dark or light enough to read numbers in it. */
const textPaintOf = (s: PlottedSignal) => s.style.custom ?? cssVar(`--series-${s.color + 1}-text`)

interface Props {
  paneId: string
  signals: PlottedSignal[]
  bands: string[] // stacked signals, from top to bottom
  data: SeriesData[] // in the order of `signals`
  source: unknown // changes with every answer of the server
  plot: number
  height: number
  axes: number
  axis: number // width of each
  active: string | null
  selected: string[]
}

/**
 * One lane. uPlot draws the grid and the axes and handles the cursor. The curves are drawn
 * here, each from its own samples, because joining 100 signals to one time axis is slow.
 */
export function Chart({ paneId, signals, bands, data, source, plot, height, axes, axis: size, active, selected }: Props) {
  const host = useRef<HTMLDivElement>(null)
  const chart = useRef<uPlot | null>(null)
  const theme = useTheme((s) => s.theme)
  const samples = useWorkspace((s) => s.samples)
  const yRanges = useWorkspace((s) => s.yRanges)
  const gridKind = useGrid((s) => s.grid)
  // Kept as text, so that a new selection changes nothing while all signals are in color.
  const gray = useWorkspace((s) => (s.show === 'color' && s.selected.length ? signals.filter((x) => !s.selected.includes(x.id)).map((x) => x.id).join() : ''))
  const width = axes * size + plot + RIGHT
  const keyOf = (s: PlottedSignal) => scaleKey(s, bands)
  const keys = [...new Set(signals.map(keyOf))]
  const focus = signals.find((s) => s.id === active)
  const shown = shownAxes(keys.filter((key) => !key.startsWith('band:')), focus && keyOf(focus))
  // uPlot puts the first axis next to the curves and the others further out.
  const axisLeft = (i: number) => (axes - 1 - i) * size
  const place = (id: string) => ({ index: bands.indexOf(id), count: bands.length, state: scaleKey(signals.find((s) => s.id === id)!).startsWith('state:') })
  // uPlot asks for ticks before the browser has laid out the element, so it cannot be measured.
  const latest = useRef({ data, plot, height, selected })
  latest.current = { data, plot, height, selected }
  // Rebuild the chart only when its structure changes, never for new data or a new range.
  const structure = JSON.stringify([theme, axes, paneId, samples, shown, bands, gridKind, size, gray, signals.map((s) => [s.id, s.color, s.style, s.discrete, s.unit, s.value_table])])

  useEffect(() => {
    const gridOn = gridKind !== 'none'
    const dots = gridKind === 'dots' ? gridDots(shown[0], () => latest.current.plot) : null
    const grid: uPlot.Axis.Grid = {
      show: gridOn, stroke: cssVar(gridKind === 'dashes' ? '--grid-mark' : '--grid'), width: 1,
      ...(gridKind === 'dashes' && { dash: [4, 5].map((n) => n * uPlot.pxRatio) }),
    }
    const font = `500 12px ${cssVar('--font')}`
    const ofKey = new Map(keys.map((key) => [key, signals.flatMap((s, i) => (keyOf(s) === key ? [i] : []))]))
    // Asked for each time that the axis is drawn, because it depends on the values too.
    const baseOn = (key: string): Base => { const of = ofKey.get(key) ?? []; return axisBase(of.map((i) => signals[i]!), of.map((i) => latest.current.data[i])) }
    const curves = createCurves(signals, keyOf, bands, new Set(gray.split(',')), samples, () => latest.current)
    const options: uPlot.Options = {
      width, height,
      padding: [0, RIGHT, 0, (axes - shown.length) * size],
      legend: { show: false },
      cursor: {
        sync: { key: 'measurement', setSeries: false, scales: ['x', null] },
        // Dragging belongs to useAreaZoom. uPlot does not see it, so it must not decide what a click is either.
        drag: { x: false, y: false, setScale: false, click: () => {} },
        points: { show: false },
        bind: {
          mousedown: () => () => null,
          dblclick: () => () => { useWorkspace.getState().fit(); return null },
        },
      },
      scales: {
        x: { time: false, auto: false },
        ...Object.fromEntries(keys.map((key) => [key, {
          range: rangeFor(paneId, key, () => ofKey.get(key)!.flatMap((i) => latest.current.data[i] ?? []), key.startsWith('band:') ? place(key.slice(5)) : undefined),
        }])),
      },
      axes: [
        {
          // Labels are drawn once for all lanes, by TimeAxis. Here only the grid lines.
          grid: { ...grid, show: gridOn && !dots }, size: 0, gap: 0, ticks: { show: false }, font,
          splits: (_u, _i, min, max) => timeTicks({ start: min * 1e9, end: max * 1e9 }, latest.current.plot).ticks.map((t) => t / 1e9),
          values: (_u, splits) => splits.map(() => ''),
        },
        ...shown.map((key, i): uPlot.Axis => {
          const members = ofKey.get(key)!.map((k) => signals[k]!)
          const table = members[0]!.value_table
          const line = cssVar('--text-2')
          const own = members.length === 1
          return {
            scale: key, side: 3, size, gap: 4, font,
            stroke: own ? textPaintOf(members[0]!) : line,
            border: { show: size > 0, stroke: own ? paintOf(members[0]!) : line, width: own ? 2 : 1 },
            ticks: { show: size > 0, stroke: own ? paintOf(members[0]!) : line, width: 1, size: 4 },
            grid: { ...grid, show: gridOn && i === 0, ...(dots && { filter: dots.filter }) },
            space: table ? 15 : 26,
            // A label at the edge of a lane would be cut in half.
            filter: (u, splits) => splits.map((v) => {
              const y = u.valToPos(v, key)
              return y > 7 && y < latest.current.height - 7 ? v : null
            }),
            incrs: () => (!table && baseOn(key) !== 'dec' ? POWERS : key.startsWith('state:') ? WHOLE_STEPS : STEPS),
            values: (_u, ticks) => { const base = baseOn(key); return ticks.map((t) => (t === null || !size ? '' : table ? stateName(table, t, size) : numberOn(t, base, size))) },
          }
        }),
      ],
      // Only there so that uPlot keeps a scale for every unit.
      series: [{}, ...keys.map((key): uPlot.Series => ({ scale: key, paths: () => null, points: { show: false } }))],
      plugins: [
        ...(dots ? [dots.plugin] : []),
        curves.plugin,
        bandAxis(bands.map((id) => signals.find((s) => s.id === id)!), keyOf, () => latest.current.height, size, shown.length * size, gridOn, (s) => baseOn(keyOf(s))),
        axisLabels(() => { const s = signals.find((x) => x.id === useHover.getState().id); return s && keyOf(s) }, size ? [
          ...shown.map((key, i) => ({ key, left: axisLeft(i), table: signals[ofKey.get(key)![0]!]!.value_table })),
          ...bands.map((id) => ({ key: `band:${id}`, left: axisLeft(shown.length), table: signals.find((s) => s.id === id)!.value_table })),
        ] : [], size, baseOn),
      ],
    }
    const u = new uPlot(options, [[0, 1], ...keys.map(() => [null, null])], host.current!)
    chart.current = u
    showView(u)
    const stop = useHover.subscribe((now, old) => { if (now.id !== old.id) curves.highlight(u) })
    touchCurves.set(paneId, (touch) => curves.touch(u, touch))
    return () => { stop(); touchCurves.delete(paneId); u.destroy(); chart.current = null }
  }, [structure])

  useEffect(() => {
    data.forEach((d) => drawn.set(d.id, d))
    if (chart.current) showView(chart.current)
  }, [source, structure, yRanges])

  useEffect(() => {
    const u = chart.current!
    u.setSize({ width, height })
    // The Y axes need other steps for another height. Without the second `true`, this would
    // cancel a resize that is still waiting.
    u.redraw(true, true)
    showView(u) // `redraw` puts back the range from before, which a new chart does not have
  }, [width, height, selected, structure])

  // Follow the shared time range directly, without rendering React for every step.
  useEffect(() => {
    let frame = 0
    const stop = useWorkspace.subscribe((s, old) => {
      if (s.view === old.view) return
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => chart.current && showView(chart.current))
    })
    return () => { stop(); cancelAnimationFrame(frame) }
  }, [])

  return (
    <>
      <div ref={host} />
      {size > 0 && shown.map((key, i) => (
        <AxisGrip width={size} key={key} left={axisLeft(i)} top={0} height={height} lane={height} name={yKey(paneId, key)}
          range={() => { const { min, max } = chart.current!.scales[key]!; return [min!, max!] }} />
      ))}
      {size > 0 && height / bands.length >= 12 && bands.map((id, i) => (
        <AxisGrip width={size} key={id} left={axisLeft(shown.length)} top={(i * height) / bands.length} height={height / bands.length} lane={height} name={yKey(paneId, `band:${id}`)}
          range={() => { const { min, max } = chart.current!.scales[`band:${id}`]!; return [min!, max!] }} />
      ))}
    </>
  )
}

/** Shows the current time range, and fits the Y axes to it. */
function showView(u: uPlot) {
  const view = useWorkspace.getState().view
  if (view) u.setScale('x', { min: view.start / 1e9, max: view.end / 1e9 })
}

interface Latest { data: SeriesData[]; plot: number; selected: string[] }

/**
 * Draws all curves on one canvas, and the curve under the pointer and the selected one on a
 * second canvas above it. Moving the pointer to another curve then only draws that curve.
 */
function createCurves(signals: PlottedSignal[], keyOf: (s: PlottedSignal) => string, bands: string[], gray: Set<string>, samples: boolean, read: () => Latest) {
  const all = document.createElement('canvas')
  const top = document.createElement('canvas')
  const ring = document.createElement('i')
  all.className = top.className = 'curves'
  ring.className = 'sample-ring'
  ring.hidden = true
  // Where the probes cross the curve that is read, and an arrow from the value at P1 to the one at P2.
  const levels = PROBES.map((name) => Object.assign(document.createElement('i'), { className: `probe-level ${name}`, hidden: true }))
  const rise = Object.assign(document.createElement('i'), { className: 'probe-rise', hidden: true })
  const colors = signals.map((s) => (gray.has(s.id) ? cssVar('--line') : paintOf(s)))
  // The colored ones on top of the gray ones.
  const order = signals.map((_s, i) => i).sort((a, b) => Number(gray.has(signals[b]!.id)) - Number(gray.has(signals[a]!.id)))
  const background = cssVar('--plot')
  const critical = cssVar('--critical')
  let inside = false

  const frameOf = (u: uPlot, i: number): Frame => {
    const { min, max } = u.scales[keyOf(signals[i]!)]!
    const x = u.scales.x!
    return {
      view: { start: x.min! * 1e9, end: x.max! * 1e9 }, min: min!, max: max!,
      width: u.bbox.width / uPlot.pxRatio, height: u.bbox.height / uPlot.pxRatio,
    }
  }

  function prepare(u: uPlot, canvas: HTMLCanvasElement) {
    const { left, top: y, width, height } = u.bbox
    const ratio = uPlot.pxRatio
    if (canvas.width !== width || canvas.height !== height) {
      Object.assign(canvas, { width, height })
      canvas.style.cssText += `;width:${width / ratio}px;height:${height / ratio}px`
    }
    canvas.style.left = `${left / ratio}px`
    canvas.style.top = `${y / ratio}px`
    const ctx = canvas.getContext('2d')!
    ctx.setTransform(1, 0, 0, 1, 0, 0)
    ctx.clearRect(0, 0, width, height)
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
    ctx.lineJoin = 'round'
    return ctx
  }

  function draw(u: uPlot, ctx: CanvasRenderingContext2D, i: number, strong = false) {
    const data = read().data[i]
    if (!data) return
    const { style } = signals[i]!
    const frame = frameOf(u, i)
    paint(ctx, i, data, frame, colors[i]!, strong ? 1 : 0)
    // The same curve once more in another color, but only where it is beyond a limit.
    for (const [limit, above] of [[style.high, true], [style.low, false]] as const) {
      if (limit === null) continue
      const { y } = place(frame.view.start, limit, frame)
      if (above ? y > 0 : y < frame.height) {
        ctx.save()
        ctx.beginPath()
        ctx.rect(0, above ? 0 : y, frame.width, above ? y : frame.height - y)
        ctx.clip()
        paint(ctx, i, data, frame, critical, 1)
        ctx.restore()
      }
      if (y < 0 || y > frame.height) continue
      ctx.strokeStyle = colors[i]!
      ctx.lineWidth = 1
      ctx.setLineDash([7, 4])
      ctx.beginPath()
      ctx.moveTo(0, Math.round(y) + 0.5)
      ctx.lineTo(frame.width, Math.round(y) + 0.5)
      ctx.stroke()
      ctx.setLineDash([])
    }
  }

  function paint(ctx: CanvasRenderingContext2D, i: number, data: SeriesData, frame: Frame, color: string, wider: number) {
    const signal = signals[i]!
    const { style } = signal
    const pointsOnly = style.connect === 'points'
    ctx.strokeStyle = ctx.fillStyle = color
    if (!pointsOnly) {
      const path = new Path2D()
      trace(path, data, stepped(signal), frame)
      ctx.lineWidth = style.width + wider
      ctx.setLineDash(dashOf(style))
      ctx.stroke(path)
      ctx.setLineDash([])
    }
    const room = pointRadius(data, read().plot)
    const radius = pointsOnly ? room || 1.2 : samples && hasPoints(signal, read().selected) ? room : 0
    if (!radius) return
    // Thick lines need larger points, or they would disappear in them.
    const size = radius < 3 ? radius : Math.max(radius, style.width / 2 + 2)
    const outline = isOutline(style.marker)
    const shape = new Path2D(markerPath(style.marker, size))
    ctx.fillStyle = style.marker === 'ring' ? background : color
    ctx.strokeStyle = outline ? color : background
    ctx.lineWidth = outline ? 1.6 : 1
    eachPoint(data, frame, (x, y) => {
      ctx.translate(x, y)
      if (style.marker !== 'cross') ctx.fill(shape)
      if (outline || size > 3) ctx.stroke(shape)
      ctx.translate(-x, -y)
    })
  }

  function highlight(u: uPlot) {
    const ctx = prepare(u, top)
    const hovered = signals.findIndex((s) => s.id === useHover.getState().id)
    const { selected } = read()
    // Stacked curves do not cover each other, so nothing has to step back.
    all.classList.toggle('dimmed', hovered >= 0 && signals.length > 1 && bands.length < signals.length)
    signals.forEach((s, i) => { if (i !== hovered && selected.includes(s.id)) draw(u, ctx, i, true) })
    if (hovered >= 0) draw(u, ctx, hovered, true)
  }

  /** The curve closest to the pointer. The only signal of a lane always counts. */
  function find(u: uPlot, x: number, y: number): number {
    const { data, selected } = read()
    if (signals.length === 1) return data[0]?.t_ns.length ? 0 : -1
    let best = REACH
    let found = -1
    signals.forEach((s, i) => {
      if (!data[i]) return
      // Where curves lie on each other, the selected one wins.
      const d = distance(data[i], stepped(s), frameOf(u, i), x, y, REACH) - (selected.includes(s.id) ? 3 : 0)
      if (d < best) { best = d; found = i }
    })
    return found
  }

  /** Finds the curve at this place of the lane, and puts the ring on the recorded sample that the box describes. */
  function readAt(u: uPlot, left: number, y: number, touch?: Touch) {
    const box = u.over.getBoundingClientRect()
    const { probes, method } = useWorkspace.getState()
    const probe = touch?.name
    const t = probe ? probes![probe] : u.posToVal(left, 'x') * 1e9
    const i = touch?.held ? findHeld(u, left, y, t) : find(u, left, y)
    useHover.setState({ at: { t, x: box.left + left, y: box.top + y, probe }, id: i < 0 ? null : signals[i]!.id })
    const data = i < 0 ? undefined : read().data[i]
    const sample = data && (probe ? previewSample(data, t, method) : nearestSample(data, t))
    const spot = sample && sample.value !== null ? place(sample.t, sample.value, frameOf(u, i)) : null
    ring.hidden = !spot || spot.x < 0 || spot.x > box.width
    if (!spot) return
    ring.style.transform = `translate(${spot.x}px, ${spot.y}px)`
    ring.style.borderColor = colors[i]!
    if (probe) mark(u, i)
  }

  /** A held probe always reads a signal: the one at the pointer, or else the one whose value is closest to it. */
  function findHeld(u: uPlot, left: number, y: number, t: number): number {
    const { single, active, method } = useWorkspace.getState()
    const own = single ? signals.findIndex((s) => s.id === active) : -1
    if (own >= 0) return own
    const near = find(u, left, y)
    if (near >= 0) return near
    let best = Infinity
    let found = -1
    read().data.forEach((data, i) => {
      const value = previewSample(data, t, method)?.value
      const away = value == null ? Infinity : Math.abs(place(t, value, frameOf(u, i)).y - y)
      if (away < best) { best = away; found = i }
    })
    return found
  }

  function mark(u: uPlot, i: number) {
    const { probes, probeCount, method } = useWorkspace.getState()
    const frame = frameOf(u, i)
    const spots = PROBES.slice(0, probeCount).map((name) => {
      const value = previewSample(read().data[i]!, probes![name], method)?.value
      return value == null ? null : place(probes![name], value, frame)
    })
    spots.forEach((spot, k) => {
      if (!spot || spot.y < 0 || spot.y > frame.height) return
      levels[k]!.hidden = false
      levels[k]!.style.top = `${spot.y}px`
      levels[k]!.style.borderColor = colors[i]!
    })
    const [from, to] = spots
    if (!from || !to || Math.abs(to.y - from.y) < 8) return // too short for an arrow
    rise.hidden = false
    rise.className = `probe-rise ${to.y < from.y ? 'up' : 'down'}`
    rise.style.cssText = `left:${Math.min(Math.max((from.x + to.x) / 2, 8), frame.width - 8)}px;top:${Math.min(from.y, to.y)}px;height:${Math.abs(to.y - from.y)}px;color:${colors[i]!}`
  }

  /** The same for a probe, which lies above the lanes and keeps the mouse for itself. */
  function touch(u: uPlot, at: Touch | null) {
    for (const e of [ring, rise, ...levels]) e.hidden = true
    const { view, probes } = useWorkspace.getState()
    if (!at || !view || !probes) return
    const { top, width } = u.over.getBoundingClientRect()
    readAt(u, toX(probes[at.name], view, width), at.y - top, at)
  }

  function leave() {
    if (!inside) return
    inside = false
    ring.hidden = true
    if (useHover.getState().at) useHover.setState({ at: null, id: null }) // else the pointer is in the legend already
  }

  const plugin: uPlot.Plugin = {
    hooks: {
      init: (u) => {
        u.over.before(all, top)
        u.over.append(...levels, rise, ring)
        u.over.addEventListener('mouseenter', () => { inside = true })
        u.over.addEventListener('mouseleave', leave)
        let from = { x: 0, y: 0 }
        u.over.addEventListener('mousedown', (e) => { from = { x: e.clientX, y: e.clientY } })
        u.over.addEventListener('click', (e) => {
          const { id } = useHover.getState()
          if (id && !e.shiftKey && Math.hypot(e.clientX - from.x, e.clientY - from.y) < 4) useWorkspace.getState().select(id, e.ctrlKey || e.metaKey)
        })
      },
      draw: (u) => {
        const ctx = prepare(u, all)
        order.forEach((i) => draw(u, ctx, i))
        highlight(u)
      },
      setCursor: (u) => {
        const { left, top: y } = u.cursor
        if (!inside || left == null || y == null || left < 0) return
        readAt(u, left, y)
      },
      destroy: leave,
    },
  }
  return { plugin, highlight, touch }
}

/** Those of uPlot, which it does not take from outside */
const STEPS = Array.from({ length: 48 }, (_, i) => i - 24).flatMap((n) => [1, 2, 2.5, 5].map((m) => Number(`${m}e${n}`)))
const WHOLE_STEPS = [1, 2, 5, 10, 20, 50, 100, 1000, 10000, 1e5, 1e6, 1e7, 1e8, 1e9]

const numberOn = (value: number, base: Base, axis: number) => (base === 'dec' ? compact(value) : axisNumber(value, base, (text) => axisTextWidth(text) <= axisTextRoom(axis)))

/** As much of the name of a state as fits on an axis. */
const stateName = (table: Record<string, string>, value: number, axis: number) => shorten(table[value] ?? '', axisTextRoom(axis), axisTextWidth)

/** Dots in place of the lines of the grid. Their rows are at the numbers of the axis, or evenly spread when no axis says where. */
function gridDots(key: string | undefined, plot: () => number) {
  let rows: number[] = []
  const color = cssVar('--grid-dot')
  const plugin: uPlot.Plugin = {
    hooks: {
      drawAxes: (u) => {
        const { ctx, bbox } = u
        const { min, max } = u.scales.x!
        if (min == null || max == null) return
        const heights = key ? rows.map((v) => u.valToPos(v, key, true)) : Array.from({ length: Math.floor(bbox.height / (28 * uPlot.pxRatio)) }, (_, i) => bbox.top + (i + 0.5) * 28 * uPlot.pxRatio)
        const dot = Math.max(1, Math.round(1.6 * uPlot.pxRatio))
        ctx.save()
        ctx.fillStyle = color
        for (const t of dotTimes({ start: min * 1e9, end: max * 1e9 }, plot())) {
          const x = Math.round(u.valToPos(t / 1e9, 'x', true) - dot / 2)
          for (const y of heights) ctx.fillRect(x, Math.round(y - dot / 2), dot, dot)
        }
        ctx.restore()
      },
    },
  }
  // uPlot asks which lines it shall draw, just before `drawAxes`: none, but this is where they are.
  return { plugin, filter: (_u: uPlot, splits: number[]) => { rows = splits; return [] } }
}

/** The axis of stacked signals: one column, in which every signal has its part. */
function bandAxis(signals: PlottedSignal[], keyOf: (s: PlottedSignal) => string, laneHeight: () => number, size: number, offset: number, gridOn: boolean, baseOn: (s: PlottedSignal) => Base): uPlot.Plugin {
  const style = signals.map((s) => ({ line: paintOf(s), text: textPaintOf(s) }))
  const divider = cssVar('--line')
  const font = `500 12px ${cssVar('--font')}`
  return {
    hooks: {
      drawAxes: (u) => {
        const { ctx } = u
        const ratio = uPlot.pxRatio
        const plot = u.bbox.left / ratio
        const right = plot - offset // left of the shared axes
        const part = laneHeight() / signals.length
        ctx.save()
        ctx.scale(ratio, ratio)
        ctx.font = font
        ctx.textAlign = 'right'
        ctx.textBaseline = 'middle'
        signals.forEach((s, i) => {
          const y = i * part
          if (i > 0 && gridOn && part >= 12) {
            ctx.fillStyle = divider
            ctx.fillRect(plot, Math.round(y), u.bbox.width / ratio, 1)
          }
          if (!size) return
          ctx.fillStyle = style[i]!.line
          ctx.fillRect(right - 2, y + 1, 2, part - 2)
          const { min, max } = u.scales[keyOf(s)]!
          const value = (at: number) => max! - (at / laneHeight()) * (max! - min!)
          const edge = Math.min(8, part / 2)
          if (part < 14) return
          const table = s.value_table
          const base = table ? 'dec' : baseOn(s)
          for (const v of ticksBetween(value(y + part - edge), value(y + edge), part - 2 * edge, table ? 15 : 24, !!table || (s.discrete && !s.unit), base === 'dec' ? undefined : POWERS)) {
            const at = ((max! - v) / (max! - min!)) * laneHeight()
            ctx.fillStyle = style[i]!.line
            ctx.fillRect(right - 6, at - 0.5, 4, 1)
            ctx.fillStyle = style[i]!.text
            ctx.fillText(table ? stateName(table, v, size) : numberOn(v, base, size), right - 9, at)
          }
        })
        ctx.restore()
      },
    },
  }
}

/** Writes the height of the pointer on the Y axis of the curve it is on, or else on all of them. */
function axisLabels(hovered: () => string | undefined, axes: { key: string; left: number; table: Record<string, string> | null }[], size: number, baseOn: (key: string) => Base): uPlot.Plugin {
  const labels = axes.map(({ left }) => {
    const label = document.createElement('div')
    label.className = 'y-hover'
    label.style.left = `${left}px`
    label.style.width = `${size - 3}px`
    label.hidden = true
    return label
  })
  let inside = false
  return {
    hooks: {
      init: (u) => {
        u.root.append(...labels)
        u.over.addEventListener('mouseenter', () => { inside = true })
        u.over.addEventListener('mouseleave', () => { inside = false; labels.forEach((l) => { l.hidden = true }) })
      },
      setCursor: (u) => {
        const { left, top } = u.cursor
        if (!inside || left == null || top == null || left < 0) return
        const own = hovered()
        axes.forEach(({ key, table }, i) => {
          labels[i]!.hidden = !!table || (own ? own !== key : key.startsWith('band:')) // a height between two states means nothing
          const [value, base] = [u.posToVal(top, key), baseOn(key)]
          labels[i]!.textContent = base === 'dec' ? compact(Number(value.toPrecision(5))) : numberOn(Math.round(value), base, size)
          labels[i]!.style.top = `${top - 9}px`
        })
      },
    },
  }
}

/** Y axis: drag moves the curve, the wheel scales it, a double click fits it again. */
function AxisGrip({ left, width, top, height, lane, name, range }: { left: number; width: number; top: number; height: number; lane: number; name: string; range: () => [number, number] }) {
  const element = useRef<HTMLDivElement>(null)
  const read = useRef(range)
  read.current = range
  const { setY } = useWorkspace.getState()

  useEffect(() => {
    const e = element.current!
    const wheel = (w: WheelEvent) => {
      w.preventDefault()
      w.stopPropagation()
      const [min, max] = read.current()
      const box = e.getBoundingClientRect()
      const at = max - ((w.clientY - box.top + top) / lane) * (max - min)
      const factor = Math.exp(Math.max(-100, Math.min(100, w.deltaY)) / 400)
      setY(name, [at - (at - min) * factor, at + (max - at) * factor])
    }
    e.addEventListener('wheel', wheel, { passive: false })
    return () => e.removeEventListener('wheel', wheel)
  }, [name, setY, top, lane])

  function start(e: React.PointerEvent<HTMLDivElement>) {
    const target = e.currentTarget
    const [min, max] = read.current()
    const from = e.clientY
    target.setPointerCapture(e.pointerId)
    const move = (m: PointerEvent) => {
      const shift = ((m.clientY - from) / lane) * (max - min)
      setY(name, [min + shift, max + shift])
    }
    const end = () => target.removeEventListener('pointermove', move)
    target.addEventListener('pointermove', move)
    target.addEventListener('pointerup', end, { once: true })
    target.addEventListener('pointercancel', end, { once: true })
  }
  return (
    <div ref={element} className="axis-grip" style={{ left, top, height, width }} onPointerDown={start} onDoubleClick={() => setY(name, null)}
      title="Drag to move, wheel to scale, double-click to fit" />
  )
}
