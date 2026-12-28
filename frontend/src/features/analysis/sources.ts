import type { Group } from '../../api/types'
import { type Found, signalsOf } from '../workspace/compare'
import type { Seen } from './surroundings'
import type { Draft } from './vehicle'
import { type KindName, valuesOf } from './vehicleInputs'
import { keyFor } from './vehicleMap'

/** One signal behind something in the picture, and what it says about it. */
export interface Source extends Found { value: string; label: string }
export type SourcesOf = (kind: KindName, n: string, sensor: string) => Source[]

/** From which signals something comes, such as object 3 of the front radar. When all objects are sent in one message, their signals have no number. */
export function sourcesOf({ signals }: Pick<Draft, 'signals'>, groups: Group[], kind: KindName, n: string, sensor: string): Source[] {
  const byId = signalsOf(groups)
  return Object.entries(valuesOf(kind, n)).flatMap(([value, { label }]) => {
    const found = byId.get(signals[keyFor(kind, n, value, sensor)] ?? signals[keyFor(kind, '', value, sensor)] ?? '')
    return found ? [{ ...found, value, label }] : []
  })
}

const common = (names: string[]) => names.reduce((a, b) => { let i = 0; while (i < a.length && a[i] === b[i]) i++; return a.slice(0, i) })
const backwards = (text: string) => [...text].reverse().join('')

/** How the signals of one thing are called, in short: “Obj03_…” or “…_Obj03”. If their names do not say which one it is, the message that they share, or the first signal. */
export function shortSource(sources: Source[], n: string): string {
  if (!sources.length) return ''
  const names = sources.map((x) => x.signal.name)
  if (names.length === 1) return names[0]!
  const says = (text: string) => !!n && [...text.matchAll(/\d+/g)].some((x) => Number(x[0]) === Number(n))
  // Not in the middle of a word: Obj03_Dist would leave out that there is a type.
  const start = common(names).replace(/(?<=[\d_.])[^\d_.]+$/, '')
  if (says(start)) return `${start}…`
  const end = backwards(common(names.map(backwards))).replace(/^[^\d_.]+(?=[_.])/, '')
  if (says(end)) return `…${end}`
  const messages = new Set(sources.map((x) => x.group.name))
  return messages.size === 1 && sources[0]!.group.name ? sources[0]!.group.name : names[0]!
}

/** An object by its place in the signals, which stays the same when the sensor sees another thing there. */
export const seenId = (o: Pick<Seen, 'sensor' | 'slot'>) => `${o.sensor}/${o.slot}`

/** What is at this place, the closest middle first. x and y in metres from the own car, `near`: so far beside it counts too, because a pedestrian is small. */
export function objectsAt(objects: Seen[], x: number, y: number, near: number, walker: number): Seen[] {
  return objects.filter((o) => {
    const [dx, dy, cos, sin] = [x - o.x, y - o.y, Math.cos(o.heading ?? 0), Math.sin(o.heading ?? 0)]
    if (o.round) return Math.hypot(dx, dy) <= walker + near
    return Math.abs(dx * cos + dy * sin) <= o.length / 2 + near && Math.abs(dy * cos - dx * sin) <= o.width / 2 + near
  }).sort((a, b) => Math.hypot(a.x - x, a.y - y) - Math.hypot(b.x - x, b.y - y))
}
