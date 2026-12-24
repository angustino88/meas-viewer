import type { Adjust, CarLamp, VehicleData } from '../../api/types'
import { type Alert, alertsOf, type Does, happens, type Tone } from './functions'
import type { Line, Scene, Seen } from './surroundings'
import type { Pose } from './vehicle'
import { FUNCTIONS, type FunctionName } from './vehicleInputs'

/** The instruments of the car at one moment. null and '' are not known, and what no signal tells is not there. */
export interface Cluster {
  speed: number | null // km/h, always positive
  acceleration: number | null // m/s². Less than 0 while it gets slower, also backwards
  limit: string
  gear: string
  steering: number | null // degrees, to the left
  brake: boolean | null
  lamps: { name: CarLamp; on: boolean }[]
  acc: Acc | null
  signs: { sign: Telltale; name: string; tone: Tone }[]
  message: { text: string; strong: boolean } | null // of what a function warns now
  alerts: Alert[]
  keepsLane: boolean // the lane keeping assist steers
  others: { kind: 'car' | 'truck' | 'bike' | 'person' | 'other'; x: number; y: number; width: number; height: number; oncoming: boolean; pale: boolean; target: boolean }[] // the farthest first
  lines: { points: Line['points']; dashed: boolean; own: 'left' | 'right' | null }[]
  way: number
}
/** ready: it waits with its set speed. paused: the driver drives faster than it wants. */
export interface Acc { state: 'active' | 'paused' | 'ready' | 'off' | 'fault'; speed: string; gap: number | null; distance: string }
/** Functions with the same symbol, as in a car. */
export type Telltale = 'collision' | 'lane' | 'side' | 'rear' | 'steer' | 'park'
const SIGNS: [Telltale, FunctionName[]][] = [
  ['collision', ['aeb', 'fcw', 'eba']], ['lane', ['lka', 'ldw']], ['side', ['bsw', 'lca', 'dow']], ['rear', ['rcta', 'rear_aeb', 'rcw']], ['steer', ['aes']], ['park', ['pdc']],
]

const GEARS: [string, RegExp][] = [
  ['R', /\b(r\d?|reverse|rev|rear|backwards?|rueckwaerts\w*|rückwärts\w*)\b/], ['N', /\b(n|neutral|leerlauf)\b/], ['P', /\b(p|park|parking|parksperre)\b/], ['D', /\b(d|drive|forward|vorwaerts\w*|vorwärts\w*)\b/],
]
/** As short as on a real dashboard. The text is that of the number, or the number itself. */
export function gearOf(text: string, backwards: boolean): string {
  if (backwards) return 'R'
  const t = text.trim()
  if (/^(d|m|s)?\d{1,2}$/i.test(t)) return t.toUpperCase()
  const words = t.replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[_\W]+/g, ' ').toLowerCase()
  if (/\b(invalid|sna|error|fault|not|no|between)\b/.test(words)) return ''
  const found = GEARS.filter(([, known]) => known.test(words))
  if (found.length) return found.length === 1 ? found[0]![0] : ''
  const number = /\b(\d{1,2})\b/.exec(words)
  return number ? number[1]! : t.length < 3 ? t.toUpperCase() : ''
}

/** How many bars the distance to the car ahead has. Cars send it as a level, or in seconds. */
export function gapBars(text: string): number | null {
  const [, number, unit] = /(\d+(?:[.,]\d+)?)\s*(s\b)?/i.exec(text) ?? []
  const n = Number(number?.replace(',', '.'))
  if (!n) return null
  return Math.min(Math.max(unit || !Number.isInteger(n) ? Math.round((n - 0.6) / 0.4) : n, 1), 5)
}

const factOf = (does: Does | undefined, name: string) => does?.facts.find(([x]) => x === name)?.[1] ?? ''
function accOf(does: Does | undefined): Acc {
  const state = !does || ['Off', 'Not available', ''].includes(does.status) ? 'off' : does.tone === 'fault' ? 'fault' : does.tone === 'active' || does.tone === 'warning' || does.tone === 'strong' ? 'active' : does.status === 'Driver overrides' ? 'paused' : 'ready'
  const speed = factOf(does, 'Set speed')
  return { state, speed: speed.startsWith('0 ') ? '' : speed, gap: gapBars(factOf(does, 'Time gap')), distance: factOf(does, 'Distance to target') }
}

/** What stands in the red box, in the words of a car. */
const MESSAGES: Partial<Record<FunctionName, string>> = {
  acc: 'Take over', fcw: 'Collision warning', aeb: 'Emergency braking', eba: 'Brake assist', aes: 'Emergency steering', ldw: 'Leaving the lane', lka: 'Leaving the lane', bsw: 'Blind spot', lca: 'Car from behind',
  rcta: 'Cross traffic', rcw: 'Collision warning, rear', rear_aeb: 'Emergency braking', dow: 'Do not open the door', pdc: 'Close to an obstacle',
}
function messageOf(functions: Does[]): Cluster['message'] {
  const now = happens(functions)
  const does = now.find((x) => x.status === 'Brakes') ?? now.find((x) => x.tone === 'strong') ?? now.find((x) => x.tone === 'warning') ?? now.find((x) => x.tone === 'fault')
  if (!does) return null
  if (does.tone === 'fault') return { text: `Check ${does.short}`, strong: false }
  const side = / (left|right)$/.exec(does.status)?.[1]
  return { text: `${MESSAGES[does.key]}${side ? `, ${side}` : ''}`, strong: does.tone === 'strong' }
}

const UNITS: [RegExp, number][] = [[/^(m\/s\^?[2²]|m\/s\/s)$/i, 1], [/^g$/i, 9.80665]]
/** What the car measures itself, in m/s². Less than 0 while it gets slower, also backwards. null: not known, or not in a unit of an acceleration */
export function measured(value: unknown, unit: string, adjust: Adjust | undefined, backwards: boolean): number | null {
  const known = UNITS.find(([x]) => x.test((adjust?.unit || unit).trim()))
  if (typeof value !== 'number' || !known) return null
  return (value * (adjust?.factor ?? 1) + (adjust?.offset ?? 0)) * known[1] * (backwards ? -1 : 1)
}
/** From the speed 0.2 s around it, because a single step of the signal says little. */
export function accelerationAt({ t_ns, speed }: Pick<VehicleData, 't_ns' | 'speed'>, at: number): number | null {
  if (speed?.[at] == null) return null
  let [from, to] = [at, at]
  while (from > 0 && speed[from - 1] != null && t_ns[at]! - t_ns[from]! < 1e8) from--
  while (to < t_ns.length - 1 && speed[to + 1] != null && t_ns[to]! - t_ns[at]! < 1e8) to++
  const seconds = (t_ns[to]! - t_ns[from]!) / 1e9
  return seconds > 0 && seconds < 3 ? (Math.abs(speed[to]!) - Math.abs(speed[from]!)) / seconds : null
}

const KINDS: Record<string, Cluster['others'][number]['kind']> = { Car: 'car', Truck: 'truck', Motorcycle: 'bike', Bicycle: 'bike', Pedestrian: 'person' }
const BUMPER = 3.65 // m, the front of the own car
const [CLOSE, FAR, ASIDE] = [-7, 120, 9] // m around the car that are drawn

/** The others on the road, and which one the cruise control follows. */
function othersOf(groups: Seen[][], distance: number | null, follows: boolean): Cluster['others'] {
  const all = groups.flatMap((group) => {
    const o = group.find((x) => KINDS[x.name]) ?? group[0] // not every sensor sends the type
    if (!o || o.x < CLOSE || o.x > FAR || Math.abs(o.y) > ASIDE || (o.x > -1 && o.x < 4 && Math.abs(o.y) < 1)) return []
    const turned = o.round ? 0 : Math.abs(Math.sin(o.heading ?? 0))
    const back = o.x - (o.round ? 0 : ((1 - turned) * o.length + turned * o.width) / 2) // the side that one sees
    return [{ kind: KINDS[o.name] ?? 'other' as const, x: back, y: o.y, width: turned * o.length + (1 - turned) * o.width, height: o.height, oncoming: o.oncoming, pale: o.predicted, target: false }]
  })
  if (follows) {
    const ahead = all.filter((o) => o.x > BUMPER && Math.abs(o.y) < 2.2 && o.kind !== 'person')
    const off = (o: { x: number }) => Math.abs(o.x - BUMPER - (distance ?? 0))
    const target = ahead.sort((a, b) => off(a) - off(b))[0]
    if (target && (distance === null || off(target) < 10)) target.target = true
    else if (distance !== null) all.push({ kind: 'car', x: BUMPER + distance, y: 0, width: 1.8, height: 1.5, oncoming: false, pale: false, target: true })
  }
  return all.sort((a, b) => b.x - a.x)
}

const LAMP_ORDER: CarLamp[] = ['low_beam', 'high_beam', 'fog_front', 'fog_rear', 'left', 'right']
const WORST: Tone[] = ['strong', 'warning', 'fault', 'active']

export function clusterOf({ data, pose, ratio, gear, acceleration = null, scene, known }: { data: VehicleData; pose: Pose | null; ratio: number; gear: string; acceleration?: number | null; scene: Scene | null; known: FunctionName[] }): Cluster {
  const functions = scene?.functions ?? []
  const does = (key: FunctionName) => functions.find((x) => x.key === key)
  const acc = scene && known.includes('acc') ? accOf(does('acc')) : null
  const metres = parseFloat(factOf(does('acc'), 'Distance to target'))
  const alerts = alertsOf(functions)
  return {
    speed: pose?.speed == null ? null : Math.abs(pose.speed) * 3.6,
    acceleration: pose && (acceleration ?? accelerationAt(data, pose.index)),
    limit: scene?.limits[0]?.text ?? '',
    gear: pose ? gearOf(gear, pose.backwards) : '',
    steering: pose && data.wheel?.[pose.index] != null ? (pose.wheel * ratio * 180) / Math.PI : null,
    brake: pose && data.braking ? pose.braking : null,
    lamps: LAMP_ORDER.filter((x) => data.lamps[x]).map((name) => ({ name, on: pose?.lamps.includes(name) ?? false })),
    acc,
    signs: SIGNS.flatMap(([sign, keys]) => {
      const here = keys.filter((x) => known.includes(x))
      if (!here.length) return []
      const worst = WORST.flatMap((tone) => here.filter((x) => does(x)?.tone === tone))[0]
      return [{ sign, name: FUNCTIONS[worst ?? here[0]!].short, tone: (worst && does(worst)?.tone) || 'quiet' }]
    }),
    message: messageOf(functions),
    alerts,
    keepsLane: does('lka')?.tone === 'active',
    others: scene ? othersOf(scene.groups, metres > 0 ? metres : null, acc?.state === 'active') : [],
    lines: (scene?.lines ?? []).filter((x) => x.edge === null).map(({ points, dashed, side }) => ({ points, dashed, own: side === 'left' || side === 'right' ? side : null })),
    way: pose?.way ?? 0,
  }
}

const LAMP_NAMES: Record<CarLamp, string> = { low_beam: 'low beam', high_beam: 'high beam', fog_front: 'front fog light', fog_rear: 'rear fog light', left: 'left turn signal', right: 'right turn signal' }
export const ACC_NAMES: Record<Acc['state'], string> = { active: 'active', paused: 'paused by the driver', ready: 'ready', off: 'off', fault: 'has a fault' }
/** The same for those who cannot see the drawing. */
export const clusterText = ({ speed, limit, gear, steering, brake, lamps, acc, message }: Cluster) => ['Dashboard', speed === null ? 'speed not known' : `${Math.round(speed)} km/h`, limit && `speed limit ${limit}`, gear && `gear ${gear}`,
  acc && `ACC ${ACC_NAMES[acc.state]}${acc.speed && acc.state !== 'off' ? ` with ${acc.speed}` : ''}`, steering !== null && `steering wheel ${steeringText(steering)}`, brake && 'brake pressed', ...lamps.filter((x) => x.on).map((x) => LAMP_NAMES[x.name]), message?.text].filter(Boolean).join(', ')
export function steeringText(degrees: number): string {
  const n = Math.round(Math.abs(degrees))
  return n ? `${n}° ${degrees > 0 ? 'left' : 'right'}` : '0°'
}
