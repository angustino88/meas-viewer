import type { SensorOptions, SurroundingsData, VehicleOptions } from '../../api/types'
import { type Fact, factsOfHealth, factsOfLight, factsOfRoad, factsOfSign, problemsOf, reader, type Told } from './told'
import { type Does, functionsAt } from './functions'
import { splitKey } from './vehicleMap'

/** Signs, lights, the free space and the state of the sensors at one moment. x is ahead of the rear axle, y to the left, z up from the road. */
interface Stands { sensor: string; key: string; slot: string; x: number | null; y: number | null; ahead: number | null; z: number | null; facts: Fact[] } // null: the sensor does not say it
export type SignKind = 'limit' | 'end' | 'stop' | 'yield' | 'ban' | 'no_entry' | 'warning' | 'crossing' | 'priority' | 'other'
export interface Sign extends Stands { kind: SignKind; name: string; label: string; size: number } // label: what is written on it
export type Lamp = 'red' | 'yellow' | 'green'
export interface Light extends Stands { lamps: Lamp[]; flashing: boolean; name: string }
export interface Space { sensor: string; points: { x: number; y: number }[] }
export interface Limit { sensor: string; text: string; from: string }
export interface Health { sensor: string; problems: string[]; facts: Fact[]; count: number | null }
export interface Roadside { signs: Sign[]; lights: Light[]; spaces: Space[]; limits: Limit[]; health: Health[]; roads: { sensor: string; facts: Fact[] }[]; functions: Does[] }
export const NOTHING: Roadside = { signs: [], lights: [], spaces: [], limits: [], health: [], roads: [], functions: [] }

/** What a sign looks like, from the meaning of its type. */
const SIGN_KINDS: Record<string, SignKind> = {
  'speed limit': 'limit', 'end of speed limit': 'end', stop: 'stop', 'give way': 'yield', 'no overtaking': 'ban', prohibition: 'ban', 'no entry': 'no_entry', warning: 'warning', 'pedestrian crossing': 'crossing', 'priority road': 'priority',
}
const LAMPS: readonly Lamp[] = ['red', 'yellow', 'green'] // red and yellow can be on together

const capital = (text: string) => text && text[0]!.toUpperCase() + text.slice(1)
type Mounted = (sensor: string) => { how: SensorOptions; place: (x: number, y: number) => [number, number] }

export function roadsideAt(data: SurroundingsData, t: number, options: VehicleOptions, hidden: readonly string[], mounted: Mounted, bumper: number, axle: number): Roadside {
  const at = reader(data, t)
  const seen = <T,>(all: Record<string, T>) => Object.entries(all).filter(([sensor]) => !hidden.includes(sensor))
  const stands = (key: string, told: Told, facts: Fact[]): Stands => {
    const { sensor, rest } = splitKey(key)
    const { how, place } = mounted(sensor)
    const [dx, dy, dz, id] = [told.number('distance_x', 5), told.number('distance_y', 2), told.number('distance_z', 1), told.number('id')]
    const [x, y] = dx === null || dy === null ? [null, null] : sensor ? place(dx, dy) : [dx, dy]
    return { sensor, key: String(id ?? rest), slot: rest, x, y, ahead: x === null ? null : x - (sensor ? bumper : options.objects_from), z: dz === null ? null : dz + how.z + axle, facts }
  }
  const things = (all: SurroundingsData['signs']) => all.filter((x) => !hidden.includes(splitKey(x.key).sensor)).map((x) => ({ key: x.key, told: at(x) }))
  const near = <T extends Stands>(all: T[]) => all.sort((a, b) => (a.ahead ?? 1e9) - (b.ahead ?? 1e9))
  return {
    signs: near(things(data.signs).flatMap(({ key, told }): Sign[] => {
      const [name, value, unit] = [told.text('type'), told.text('value'), told.text('unit')]
      if (!name && !value) return []
      const kind = SIGN_KINDS[told.means('type')] ?? 'other'
      const shown = kind === 'limit' || kind === 'end' || !['0', ''].includes(value.replace(/ .*/, '')) // a stop sign has no speed, but its value is still sent
      return [{ ...stands(key, told, factsOfSign(told)), kind, name: capital(name) || 'Sign', label: shown && kind !== 'warning' && kind !== 'stop' ? `${value} ${unit}`.trim() : '', size: told.number('width') || 0.65 }]
    })),
    lights: near(things(data.lights).flatMap(({ key, told }): Light[] => {
      const [name, x] = [told.text('color'), told.number('distance_x', 5)]
      return name || x !== null ? [{ ...stands(key, told, factsOfLight(told)), lamps: LAMPS.filter((x) => told.means('color').split(' ').includes(x)), name: capital(name) || 'Color not known', flashing: told.flag('flashing') ?? false }] : []
    })),
    spaces: seen(data.spaces).flatMap(([sensor, { points }]) => {
      const { place } = mounted(sensor)
      const edge = points.flatMap((p) => {
        const one = at(p)
        const [x, y] = [one.number('x', 5), one.number('y', 5)]
        if (x === null || y === null) return []
        const [px, py] = sensor ? place(x, y) : [x, y]
        return [{ x: px, y: py }]
      })
      if (edge.length < 2) return []
      const [x, y] = sensor ? place(0, 0) : [options.objects_from, 0]
      return [{ sensor, points: [{ x, y }, ...edge] }]
    }),
    limits: seen(data.limit).flatMap(([sensor, values]) => {
      const told = at(values)
      const [text, sure] = [told.text('value'), told.number('confidence')]
      return text ? [{ sensor, text, from: [told.text('source'), sure !== null && `${Math.round(sure * 100)} %`].filter(Boolean).join(', ') }] : []
    }),
    health: seen(data.health).flatMap(([sensor, values]) => {
      const told = at(values)
      const one = { sensor, problems: problemsOf(told), facts: factsOfHealth(told), count: told.number('count') }
      return one.problems.length || one.facts.length || one.count !== null ? [one] : []
    }),
    roads: seen(data.road).flatMap(([sensor, values]) => { const facts = factsOfRoad(at(values)); return facts.length ? [{ sensor, facts }] : [] }),
    functions: functionsAt(data, t),
  }
}
