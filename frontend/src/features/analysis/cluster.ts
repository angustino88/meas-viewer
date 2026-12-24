import type { Adjust, CarLamp, Door, Instrument, Telltale, VehicleData } from '../../api/types'
import { type Alert, alertsOf, type Does, happens, type Tone } from './functions'
import type { Line, Scene, Seen } from './surroundings'
import { DOORS, type Pose } from './vehicle'
import { FUNCTIONS, type FunctionName } from './vehicleInputs'

/** The instruments of the car at one moment. null and '' are not known, and what no signal tells is not there. */
export interface Cluster {
  speed: number | null // km/h, always positive
  acceleration: number | null // m/s². Less than 0 while it gets slower, also backwards
  limit: string
  gear: string
  steering: number | null // degrees, to the left
  brake: boolean | null
  pressure?: number | null // bar, in the brakes. Not there: no signal is chosen
  foot?: number | null // bar, from the pedal
  turns?: number | null // deg/s, how fast the steering wheel is turned, always positive
  lamps: { name: CarLamp; on: boolean }[]
  dial: 'engine' | 'power' | 'acceleration' // what the right one shows
  engine: number | null // rpm
  power: number | null // kW, less than 0 while it charges
  store: { kind: 'fuel' | 'battery'; level: number | null; low: boolean } | null // in %
  other: { kind: 'fuel' | 'battery'; level: number | null } | null // a plug-in hybrid has both
  heat: { kind: 'coolant' | 'battery'; degrees: number | null; hot: boolean } | null
  range?: number | null // km. Not there: no signal is chosen
  outside?: number | null // degC
  odometer?: number | null // km
  clock: Clock | null
  telltales: { name: Telltale; on: boolean }[]
  acc: Acc | null
  signs: { sign: Sign; name: string; tone: Tone }[]
  open: Door[] // which doors, as far as single signals tell it
  message: { text: string; strong: boolean; open?: Door[] } | null // of what a function warns now
  alerts: Alert[]
  keepsLane: boolean // the lane keeping assist steers
  others: { kind: 'car' | 'truck' | 'bike' | 'person' | 'other'; x: number; y: number; width: number; height: number; oncoming: boolean; pale: boolean; target: boolean }[] // the farthest first
  lines: { points: Line['points']; dashed: boolean; own: 'left' | 'right' | null }[]
  way: number
}
export interface Clock { date: string; time: string }
/** gap: how many bars. tau: the time gap that the driver has set, or its level. now: the time gap at this moment, in seconds.
 * ready: it waits with its set speed. paused: the driver drives faster than it wants. */
export interface Acc { state: 'active' | 'paused' | 'ready' | 'off' | 'fault'; speed: string; gap: number | null; tau: string; distance: string; now: number | null }
/** Functions with the same symbol, as in a car. */
export type Sign = 'collision' | 'lane' | 'side' | 'rear' | 'steer' | 'park'
const SIGNS: [Sign, FunctionName[]][] = [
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
/** The time gap that is set: "1.8 s", or "Level 3" when the car sends only a number. */
export function tauText(text: string): string {
  const t = text.trim()
  if (!t || /^0([.,]0+)?(\s*s)?$/.test(t)) return ''
  return /^\d+$/.test(t) ? `Level ${t}` : t
}
function accOf(does: Does | undefined, speedNow: number | null): Acc {
  const state = !does || ['Off', 'Not available', ''].includes(does.status) ? 'off' : does.tone === 'fault' ? 'fault' : does.tone === 'active' || does.tone === 'warning' || does.tone === 'strong' ? 'active' : does.status === 'Driver overrides' ? 'paused' : 'ready'
  const [speed, tau, distance] = [factOf(does, 'Set speed'), tauText(factOf(does, 'Set time gap')), factOf(does, 'Distance to target')]
  const metres = parseFloat(distance)
  return { state, speed: speed.startsWith('0 ') ? '' : speed, gap: gapBars(tau), tau, distance,
    now: metres > 0 && speedNow !== null && speedNow > 1 ? metres / speedNow : null } // as ISO 15622 says it: the clearance through the own speed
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

/** A door that is open while the car drives comes before all but a strong warning. */
const worse = (warning: Cluster['message'], door: Cluster['message']) => (door?.strong && !warning?.strong ? door : warning ?? door)
const DOOR_NAMES: Record<Door, string> = { door_fl: 'front left', door_fr: 'front right', door_rl: 'rear left', door_rr: 'rear right', trunk: 'trunk', hood: 'hood' }
const MOVES = 3 // km/h. An open door is normal while the car stands, and dangerous while it drives
/** What is open, in one line: "Door open, rear right", "2 doors open", "Door and trunk open". */
export function doorMessage(open: Door[], any: boolean, moves: boolean): Cluster['message'] {
  const doors = open.filter((x) => x.startsWith('door'))
  if (doors.length === 1 && open.length === 1) return { text: `Door open, ${DOOR_NAMES[doors[0]!]}`, strong: moves, open }
  const words = [doors.length > 1 ? `${doors.length} doors` : doors.length && 'door', ...open.filter((x) => !x.startsWith('door'))].filter(Boolean) as string[]
  if (!words.length) return any ? { text: 'Door open', strong: moves, open } : null
  const text = `${words.length > 2 ? `${words.slice(0, -1).join(', ')} and ${words.at(-1)}` : words.join(' and ')} open`
  return { text: text[0]!.toUpperCase() + text.slice(1), strong: moves, open }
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

/** When the recording was made, and P1 in it. CAN logs have the time of the PC, which is written like UTC. */
const FORMATS = [undefined, 'UTC'].map((timeZone) => [new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeZone }), new Intl.DateTimeFormat('en-GB', { timeStyle: 'medium', timeZone })] as const)
export function clockAt(start: string | null, t_ns: number, local: boolean): Clock | null {
  if (!start) return null
  const now = new Date(Number(BigInt(start) / 1_000_000n) + Math.floor(t_ns / 1e6))
  const [date, time] = FORMATS[local ? 0 : 1]!
  return { date: date.format(now), time: time.format(now) }
}

const LOW = 10 // %, from which the battery lamp is lit in the cars of Hyundai and Kia
const HOT = 120 // degC. Coolant is under pressure, so it does not boil at 100
const TESTED = { fuel: 25, coolant: 100 } // All lamps are lit for a moment after the start, which says nothing about a full tank or a cold engine
const OF_AN_ENGINE = new Set<Telltale>(['check_engine', 'oil_pressure', 'coolant_hot', 'fuel_low'])
const OF_A_BATTERY = new Set<Telltale>(['ready', 'power_limited', 'ev_system'])
const TELLTALES: Telltale[] = ['ready', 'parking_brake', 'brake_system', 'seat_belt', 'airbag', 'door_open', 'oil_pressure', 'coolant_hot', 'charging', 'check_engine', 'abs', 'esc', 'tyre_pressure', 'fuel_low', 'power_limited', 'ev_system']
/** Everything that has a gauge. An electric car shows its power and its battery where others show the engine speed and the fuel. */
function gaugesOf({ instruments, telltales }: VehicleData, pose: Pose | null) {
  const has = (name: Instrument) => !!instruments?.[name]
  const at = (name: Instrument) => (pose && instruments?.[name]?.[pose.index]) ?? null
  const lit = (name: Telltale) => (pose && telltales?.[name]?.[pose.index]) ?? null
  const kinds = (has('power') ? ['battery', 'fuel'] as const : ['fuel', 'battery'] as const).filter((x) => has(`${x}_level`))
  const [store, other] = kinds.map((kind) => {
    const level = at(`${kind}_level`)
    const lamp = kind === 'fuel' ? lit('fuel_low') : null
    return { kind, level, low: lamp === null ? level !== null && level < LOW : lamp && (level ?? 0) < TESTED.fuel }
  })
  const heat = has('coolant_temperature') ? 'coolant' as const : has('battery_temperature') ? 'battery' as const : null
  // Many cars send the lamps of all their versions. Those that are not in this one are left out, unless one is ever lit.
  const [engine, electric] = [has('engine_speed') || has('fuel_level'), has('power') || has('battery_level')]
  const inside = (x: Telltale) => !(electric && !engine && OF_AN_ENGINE.has(x)) && !(engine && !electric && OF_A_BATTERY.has(x))
  const degrees = heat && at(`${heat}_temperature`)
  return {
    dial: has('power') ? 'power' as const : has('engine_speed') ? 'engine' as const : 'acceleration' as const,
    engine: at('engine_speed'), power: at('power'), store: store ?? null, other: other ?? null,
    heat: heat && { kind: heat, degrees, hot: heat === 'coolant' && ((!!lit('coolant_hot') && (degrees ?? HOT) > TESTED.coolant) || (degrees !== null && degrees >= HOT)) },
    ...(has('brake_pressure') && { pressure: at('brake_pressure') }), ...(has('pedal_pressure') && { foot: at('pedal_pressure') }),
    ...(has('steering_speed') && { turns: at('steering_speed') === null ? null : Math.abs(at('steering_speed')!) }),
    ...(has('range') && { range: at('range') }), ...(has('outside_temperature') && { outside: at('outside_temperature') }), ...(has('odometer') && { odometer: at('odometer') }),
    // One lamp for all doors, also when each of them has its own signal
    telltales: TELLTALES.filter((x) => (x === 'door_open' && DOORS.some((d) => telltales?.[d])) || (telltales?.[x] && (inside(x) || telltales[x].includes(true)))).map((name) => ({ name, on: (lit(name) ?? false) || (name === 'door_open' && !!pose?.open.length) })),
  }
}

const LAMP_ORDER: CarLamp[] = ['low_beam', 'high_beam', 'fog_front', 'fog_rear', 'left', 'right']
const WORST: Tone[] = ['strong', 'warning', 'fault', 'active']

export function clusterOf({ data, pose, ratio, gear, acceleration = null, clock = null, scene, known }: { data: VehicleData; pose: Pose | null; ratio: number; gear: string; acceleration?: number | null; clock?: Clock | null; scene: Scene | null; known: FunctionName[] }): Cluster {
  const functions = scene?.functions ?? []
  const does = (key: FunctionName) => functions.find((x) => x.key === key)
  const acc = scene && known.includes('acc') ? accOf(does('acc'), pose?.speed == null ? null : Math.abs(pose.speed)) : null
  const metres = parseFloat(factOf(does('acc'), 'Distance to target'))
  const alerts = alertsOf(functions)
  return {
    speed: pose?.speed == null ? null : Math.abs(pose.speed) * 3.6,
    acceleration: pose && (acceleration ?? accelerationAt(data, pose.index)),
    limit: scene?.limits[0]?.text ?? '',
    gear: pose ? gearOf(gear, pose.backwards) : '',
    steering: pose && data.wheel?.[pose.index] != null ? (pose.wheel * ratio * 180) / Math.PI : null,
    brake: pose && (data.braking || data.lamps.brake_light) ? pose.braking : null,
    lamps: LAMP_ORDER.filter((x) => data.lamps[x]).map((name) => ({ name, on: pose?.lamps.includes(name) ?? false })),
    ...gaugesOf(data, pose),
    clock,
    acc,
    signs: SIGNS.flatMap(([sign, keys]) => {
      const here = keys.filter((x) => known.includes(x))
      if (!here.length) return []
      const worst = WORST.flatMap((tone) => here.filter((x) => does(x)?.tone === tone))[0]
      return [{ sign, name: FUNCTIONS[worst ?? here[0]!].short, tone: (worst && does(worst)?.tone) || 'quiet' }]
    }),
    open: pose?.open ?? [],
    message: worse(messageOf(functions), doorMessage(pose?.open ?? [], !!(pose && data.telltales?.door_open?.[pose.index]), Math.abs(pose?.speed ?? 0) * 3.6 > MOVES)),
    alerts,
    keepsLane: does('lka')?.tone === 'active',
    others: scene ? othersOf(scene.groups, metres > 0 ? metres : null, acc?.state === 'active') : [],
    lines: (scene?.lines ?? []).filter((x) => x.edge === null).map(({ points, dashed, side }) => ({ points, dashed, own: side === 'left' || side === 'right' ? side : null })),
    way: pose?.way ?? 0,
  }
}

const LAMP_NAMES: Record<CarLamp, string> = { low_beam: 'low beam', high_beam: 'high beam', fog_front: 'front fog light', fog_rear: 'rear fog light', brake_light: 'brake light', left: 'left turn signal', right: 'right turn signal' }
export const TELLTALE_NAMES: Record<Telltale, string> = {
  ready: 'ready to drive', parking_brake: 'parking brake', brake_system: 'brake warning', seat_belt: 'seat belt not fastened', airbag: 'airbag warning', door_open: 'door open', oil_pressure: 'oil pressure warning', coolant_hot: 'coolant warning',
  charging: '12 V battery warning', check_engine: 'engine warning', abs: 'ABS warning', esc: 'ESC warning', tyre_pressure: 'tyre pressure warning', fuel_low: 'low fuel', power_limited: 'power limited', ev_system: 'electric system warning',
}
/** 24 025, which is read more easily than 24025. */
export const grouped = (n: number) => String(Math.round(n)).replace(/\B(?=(\d{3})+$)/g, '\u2009')
export const ACC_NAMES: Record<Acc['state'], string> = { active: 'active', paused: 'paused by the driver', ready: 'ready', off: 'off', fault: 'has a fault' }
/** The same for those who cannot see the drawing. */
export const clusterText = ({ speed, limit, gear, steering, brake, pressure, foot, turns, lamps, acc, message, dial, engine, power, store, heat, range, outside, odometer, clock, telltales }: Cluster) => ['Dashboard', speed === null ? 'speed not known' : `${Math.round(speed)} km/h`, limit && `speed limit ${limit}`, gear && `gear ${gear}`,
  acc && `ACC ${ACC_NAMES[acc.state]}${acc.speed && acc.state !== 'off' ? ` with ${acc.speed}` : ''}${acc.tau && acc.state !== 'off' ? `, set time gap ${acc.tau}` : ''}${acc.now !== null ? `, now ${acc.now.toFixed(1)} s` : ''}`, steering !== null && `steering wheel ${steeringText(steering)}`, turns != null && turns >= TURNING && `turned with ${Math.round(turns)} degrees per second`, brake && 'brake pressed',
  brake && pressure != null && `brake pressure ${Math.round(pressure)} bar`, brake && foot != null && `${Math.round(foot)} bar from the pedal`, ...lamps.filter((x) => x.on).map((x) => LAMP_NAMES[x.name]), message?.text,
  dial !== 'acceleration' && engine !== null && `engine ${Math.round(engine)} rpm`, power !== null && `motor ${Math.round(power)} kW`, store && store.level !== null && `${store.kind} ${Math.round(store.level)} %`, heat && heat.degrees !== null && `${heat.kind} ${Math.round(heat.degrees)} °C`,
  range != null && `range ${Math.round(range)} km`, outside != null && `outside ${Math.round(outside)} °C`, odometer != null && `mileage ${Math.round(odometer)} km`, clock && `${clock.date} ${clock.time}`, ...telltales.filter((x) => x.on).map((x) => TELLTALE_NAMES[x.name])].filter(Boolean).join(', ')
export const TURNING = 10 // deg/s. Below it the driver only holds the wheel
export function steeringText(degrees: number): string {
  const n = Math.round(Math.abs(degrees))
  return n ? `${n}° ${degrees > 0 ? 'left' : 'right'}` : '0°'
}
