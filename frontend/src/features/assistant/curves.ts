import { api } from '../../api/client'
import type { Analysis, AnalysisStep, Group, SeriesData } from '../../api/types'
import { formatCount, formatValue } from '../../shared/format'
import { trace } from '../graph/curve'
import { compact, extremes, scaleKey, ticksBetween } from '../graph/scales'
import { signalsOf } from '../workspace/compare'
import type { Range } from '../workspace/store'
import { offerText, timeOf } from './assistant'
import { escape as e } from './html'

/** Curves of the report. They are drawn as SVG, so that they stay sharp on paper and the page needs no scripts. */
export interface Figure {
  title: string
  step: string | null // the step that it shows. null: the AI has proposed it
  signals: string[]
  more: number // signals that it had too, but are too many for one picture
  view: Range | null // null: the whole recording
}
export const MOST_FIGURES = 4
const MOST_SIGNALS = 8 // as many as there are colors
const WIDTH = 820
const POINTS = 1500 // two for each pixel
const PATIENCE = 60_000 // ms, until signals are read that nobody has opened yet
const RIGHT = 24 // half of the last time below the curves
const GAP = 12
// The colors of the graph on a light page, see styles.css
const COLORS = ['#257de0', '#c95502', '#00a389', '#c28914', '#e16c93', '#008a17', '#6a4ce2', '#ec4647']
const TEXT = '#141b22', QUIET = '#55616d', GRID = '#e4e8ec'

const touches = (a: Range, b: Range) => a.start <= b.end && b.start <= a.end
const rangesOf = (s: AnalysisStep): Range[] => s.ranges.map((r) => ({ start: r.start_ns, end: r.end_ns }))
const inside = ({ start, end }: Range, length: number | null): Range => ({ start: Math.max(start, 0), end: length ? Math.min(end, length) : end })
const conditionsOf = (s: AnalysisStep) => s.search?.conditions.map((c) => c.signal) ?? []

/** What to draw: the signals that the AI wants to show, and the events that its causes rely on, when these are not visible yet. */
export function plan({ result, steps }: Pick<Analysis, 'result' | 'steps'>, groups: Group[], length: number | null): Figure[] {
  const known = signalsOf(groups)
  const figures: Figure[] = []
  const add = (title: string, step: string | null, ids: string[], view: Range | null) => {
    const there = [...new Set(ids)].filter((id) => known.get(id)?.signal.kind === 'numeric')
    if (there.length && figures.length < MOST_FIGURES) figures.push({ title, step, signals: there.slice(0, MOST_SIGNALS), more: Math.max(there.length - MOST_SIGNALS, 0), view })
  }
  for (const o of result?.offers ?? []) {
    if (o.kind !== 'signals') continue
    if (o.start_ns === undefined || o.end_ns === undefined) add(o.title, null, o.signals, null)
    else {
      const around = o.end_ns > o.start_ns ? 0 : 2e9 // one moment alone would be no curve
      add(o.title, null, o.signals, inside({ start: o.start_ns - around, end: o.end_ns + around }, length))
    }
  }
  const evidence = new Set(result?.causes.flatMap((c) => c.evidence))
  for (const s of steps) {
    const [first] = rangesOf(s)
    const needed = conditionsOf(s)
    if (!first || !needed.length || !evidence.has(s.id)) continue
    if (figures.some((f) => needed.every((id) => f.signals.includes(id)) && (!f.view || rangesOf(s).some((r) => touches(r, f.view!))))) continue
    const around = Math.max((first.end - first.start) / 2, 1e9)
    add(s.detail || s.title, s.id, [...needed, ...s.signals], inside({ start: first.start - around, end: first.end + around }, length))
  }
  return figures
}

/** The events of a search that can be seen in a figure. */
export function marksOf(f: Figure, view: Range, steps: AnalysisStep[]): { step: AnalysisStep; ranges: Range[] } | null {
  const candidates = f.step ? steps.filter((s) => s.id === f.step) : steps
  for (const step of candidates) {
    const needed = conditionsOf(step)
    const ranges = rangesOf(step).filter((r) => touches(r, view))
    if (ranges.length && needed.length && needed.every((id) => f.signals.includes(id))) return { step, ranges }
  }
  return null
}

const labels = (ticks: number[]) => {
  const step = ticks.length > 1 ? ticks[1]! - ticks[0]! : 1
  const digits = Math.max(-Math.floor(Math.log10(step) + 1e-9), 0)
  return ticks.map((t) => (digits > 6 || Math.abs(t) >= 1e7 ? compact(t) : t.toFixed(digits)))
}
const short = (text: string, most: number) => (text.length > most ? `${text.slice(0, most - 1)}…` : text)
const px = (x: number) => String(Math.round(x * 10) / 10)

interface Lane { key: string; series: { data: SeriesData; name: string; unit: string; color: string }[] }

/** One lane for each unit, and one for each signal with states, as in the graph. */
function lanesOf(ready: SeriesData[], groups: Group[]): Lane[] {
  const known = signalsOf(groups)
  const lanes = new Map<string, Lane>()
  ready.forEach((data, i) => {
    const { signal } = known.get(data.id)!
    const key = scaleKey({ ...data, unit: signal.unit })
    if (!lanes.has(key)) lanes.set(key, { key, series: [] })
    lanes.get(key)!.series.push({ data, name: signal.name, unit: signal.unit, color: COLORS[i]! })
  })
  return [...lanes.values()]
}

function picture(lanes: Lane[], view: Range, marks: Range[], about: string, number: number): string {
  const states = (l: Lane) => (l.key.startsWith('state:') ? l.series[0]!.data.value_table ?? {} : null)
  const left = lanes.some((l) => Object.keys(states(l) ?? {}).length) ? 112 : 58
  const width = WIDTH - left - RIGHT
  const xOf = (t: number) => left + ((t - view.start) / (view.end - view.start)) * width
  const out: string[] = [], shades: string[] = []
  const times = ticksBetween(view.start / 1e9, view.end / 1e9, width, 100)
  let y = 0
  lanes.forEach((lane, n) => {
    // The names stand above the curves, in as many lines as they need.
    const rows: Lane['series'][] = [[]]
    let used = 0
    for (const s of lane.series) {
      const wide = 34 + Math.min(s.name.length, 40) * 7.4
      if (used && used + wide > width - 60) { rows.push([]); used = 0 }
      rows.at(-1)!.push(s)
      used += wide
    }
    rows.forEach((row, i) => {
      y += 18
      out.push(`<text x="${left}" y="${y - 5}" fill="${TEXT}">${row.map((s, k) => `<tspan${k ? ' dx="16"' : ''} fill="${s.color}" font-weight="700">━</tspan> ${e(short(s.name, 40))}`).join('')}${i === rows.length - 1 && lane.series[0]!.unit ? `<tspan dx="6" fill="${QUIET}">in ${e(short(lane.series[0]!.unit, 16))}</tspan>` : ''}</text>`)
    })
    const table = states(lane)
    const height = table ? 52 : lanes.length > 3 ? 90 : 130
    const ends = lane.series.flatMap((s) => extremes(s.data, view))
    const low = ends.length ? Math.min(...ends) : 0, high = ends.length ? Math.max(...ends) : 1
    const space = table ? 0.4 : low === high ? 1 : (high - low) * 0.08
    const frame = { view, min: low - space, max: high + space, width, height }
    const yOf = (v: number) => y + ((frame.max - v) / (frame.max - frame.min)) * height
    for (const r of marks) {
      const from = Math.max(xOf(r.start), left), to = Math.min(xOf(r.end), left + width)
      shades.push(`<rect x="${px(from)}" y="${px(y)}" width="${px(Math.max(to - from, 2))}" height="${height}"/>`)
    }
    const ticks = ticksBetween(frame.min, frame.max, height, table ? 15 : 26, !!table)
    const texts = labels(ticks)
    ticks.forEach((v, i) => out.push(`<path d="M${left} ${px(yOf(v))}h${width}" stroke="${GRID}"/><text x="${left - 7}" y="${px(yOf(v) + 4)}" text-anchor="end" fill="${QUIET}">${e(short(table?.[String(v)] ?? texts[i]!, 15))}</text>`))
    for (const t of times) out.push(`<path d="M${px(xOf(t * 1e9))} ${px(y)}v${height}" stroke="${GRID}"/>`)
    out.push(`<clipPath id="c${number}-${n}"><rect x="${left}" y="${px(y)}" width="${width}" height="${height}"/></clipPath><g clip-path="url(#c${number}-${n})" fill="none" stroke-width="2" stroke-linejoin="round" stroke-linecap="round">`)
    for (const { data, color } of lane.series) {
      let d = ''
      trace({ moveTo: (x, y) => { d += `M${px(x)} ${px(y)}` }, lineTo: (x, y) => { d += `L${px(x)} ${px(y)}` } }, data, data.discrete || !!data.value_table, frame, left, y)
      out.push(`<path d="${d}" stroke="${color}"/>`)
    }
    out.push('</g>')
    y += height + GAP
  })
  labels(times).forEach((text, i) => out.push(`<text x="${px(Math.min(xOf(times[i]! * 1e9), WIDTH - (text.length + 2) * 3.8))}" y="${y + 6}" text-anchor="middle" fill="${QUIET}">${text} s</text>`))
  return `<svg viewBox="0 0 ${WIDTH} ${y + 14}" role="img" aria-label="${e(about)}" font-size="12.5"><g fill="#1c2630" fill-opacity="0.13">${shades.join('')}</g>${out.join('')}</svg>`
}

/** The lowest and highest value that can be seen. */
function ends({ t_ns, values }: SeriesData, view: Range): [number, number] | null {
  let low = Infinity, high = -Infinity
  t_ns.forEach((t, i) => {
    const v = values[i]
    if (v == null || t < view.start || t > view.end) return
    low = Math.min(low, v)
    high = Math.max(high, v)
  })
  return low === Infinity ? null : [low, high]
}

/** A figure with its events, and with a table of its numbers. `failed`: why curves are missing. */
export function drawn(f: Figure, number: number, series: SeriesData[], length: number | null, x: Pick<Analysis, 'steps'>, groups: Group[], failed = ''): string {
  const known = signalsOf(groups)
  const ready = series.filter((s) => s.t_ns.length)
  const last = Math.max(length ?? 0, ...ready.map((s) => s.t_ns.at(-1)!))
  const view = f.view ?? { start: 0, end: last }
  const there = view.end > view.start && ready.length > 0
  const marks = there ? marksOf(f, view, x.steps) : null
  const lanes = lanesOf(ready, groups)
  const missing = f.signals.filter((id) => !ready.some((s) => s.id === id)).map((id) => known.get(id)?.signal.name ?? '')
  const notes = [
    f.view && timeOf(view),
    marks && `Shaded: ${e(offerText({ kind: 'events', title: '', ...marks.step.search! }, groups))}, ${formatCount(marks.step.search!.total)} time${marks.step.search!.total === 1 ? '' : 's'} in the recording (<a href="#${e(marks.step.id)}">${e(marks.step.id)}</a>)`,
    f.more && `${f.more} more signal${f.more === 1 ? ' is' : 's are'} not shown`,
    missing.length && `Without ${e(missing.join(', '))}: ${e(failed || 'no values at this time')}`,
  ].filter(Boolean)
  const row = ({ data, unit, color, name }: Lane['series'][number]) => {
    const value = (v: number) => e(data.value_table?.[String(v)] ?? formatValue(v, 6))
    const [low, high] = ends(data, view)?.map(value) ?? ['–', '–']
    return `<tr><td><i style="background:${color}"></i>${e(name)}</td><td>${e(known.get(data.id)!.group.name)}</td><td>${low}</td><td>${high}</td><td>${e(unit)}</td></tr>`
  }
  return `<figure><figcaption><b>${e(f.title)}</b><span>${notes.join(' · ')}</span></figcaption>${there ? `${picture(lanes, view, marks?.ranges ?? [], `Curves: ${f.title}`, number)}
<table><thead><tr><th>Signal</th><th>Message</th><th>Lowest</th><th>Highest</th><th>Unit</th></tr></thead><tbody>${lanes.flatMap((l) => l.series.map(row)).join('')}</tbody></table>` : ''}</figure>`
}

/** Reads the curves of a report and draws them. Without them, it is still a report. */
export async function curvesOf(measurementId: string, x: Pick<Analysis, 'result' | 'steps'>, groups: Group[], length: number | null, abort?: AbortSignal): Promise<string[]> {
  const until = Date.now() + PATIENCE
  return Promise.all(plan(x, groups, length).map(async (f, i) => {
    try {
      for (;;) {
        const { signals, duration_ns } = await api.signals(measurementId, { signal_ids: f.signals, start_ns: f.view && Math.round(f.view.start), end_ns: f.view && Math.round(f.view.end), max_points: POINTS }, abort)
        const waiting = signals.some((s) => s.status === 'pending')
        if (waiting && Date.now() < until) { await new Promise((done) => setTimeout(done, 600)); abort?.throwIfAborted(); continue }
        const reason = waiting ? 'they are still being read. Open the report again later' : ''
        return drawn(f, i, signals.filter((s) => s.status === 'ready'), duration_ns ?? length, x, groups, reason)
      }
    } catch (error) {
      abort?.throwIfAborted()
      return drawn(f, i, [], length, x, groups, (error as Error).message)
    }
  }))
}
