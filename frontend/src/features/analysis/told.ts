import type { SurroundingsData } from '../../api/types'

type Values = Partial<Record<string, (number | null)[] | string>>
/** What the sensors say about one thing at one time. */
export interface Told {
  /** Between two moments it moves on evenly, unless it is suddenly somewhere else. */
  number: (value: string, jump?: number) => number | null
  /** One of its states. '' is not known. */
  text: (value: string) => string
  /** What this text means, as the server knows it: "Kerbstone" is "curb". '' is not known. */
  means: (value: string) => string
  /** null: not known */
  flag: (value: string) => boolean | null
}

const last = (t_ns: number[], t: number) => {
  let low = 0
  let high = t_ns.length - 1
  while (low < high) {
    const middle = (low + high + 1) >> 1
    if (t_ns[middle]! <= t) low = middle
    else high = middle - 1
  }
  return low
}

export function reader(data: SurroundingsData, t: number) {
  const i = last(data.t_ns, t)
  const step = data.t_ns[i + 1] === undefined ? 0 : (t - data.t_ns[i]!) / (data.t_ns[i + 1]! - data.t_ns[i]!)
  const part = Math.min(Math.max(step, 0), 1)
  return (from: object): Told => {
    const values = from as Values
    const number = (value: string, jump = 0) => {
      const v = values[value]
      if (!v || typeof v === 'string') return null
      const [a, b] = [v[i] ?? null, v[i + 1] ?? null]
      return a === null || b === null || Math.abs(b - a) > jump ? a : a + (b - a) * part
    }
    return {
      number, text: (value) => { const n = number(value); return n === null ? '' : data.texts[n] ?? '' },
      means: (value) => { const n = number(value); return n === null ? '' : data.means[n] ?? '' },
      flag: (value) => { const n = number(value); return n === null ? null : n > 0 },
    }
  }
}

export type Fact = [label: string, text: string]
export const metres = (m: number) => `${Math.abs(m) < 9.95 ? m.toFixed(1) : Math.round(m)} m`
export const percent = (share: number) => `${Math.round(share * 100)} %`
export const signed = (v: number, digits = 1) => (v < 0 ? '−' : '') + Math.abs(v).toFixed(digits)
const both = (told: Told, name: string, digits: number, unit: string) => {
  const [x, y] = [told.number(`${name}_x`), told.number(`${name}_y`)]
  return [x !== null && `${signed(x, digits)} ${unit} ahead`, y !== null && `${signed(y, digits)} ${unit} to the side`].filter(Boolean).join(', ')
}
const one = (told: Told, value: string, write: (v: number) => string) => { const v = told.number(value); return v === null ? '' : write(v) }
const yes = (told: Told, value: string) => { const v = told.flag(value); return v === null ? '' : v ? 'yes' : 'no' }
const errors = (told: Told, name: string, digits: number, unit: string) => {
  const [x, y] = [told.number(`${name}_x_error`), told.number(`${name}_y_error`)]
  return [x !== null && `±${x.toFixed(digits)} ${unit} ahead`, y !== null && `±${y.toFixed(digits)} ${unit} to the side`].filter(Boolean).join(', ')
}
const degrees = (v: number) => signed((v * 180) / Math.PI)
const sure = (v: number) => percent(v)
const seconds = (v: number) => `${v.toFixed(1)} s`
export const known = (facts: Fact[]) => facts.filter(([, text]) => text)

/** Everything about an object that is not in the picture. */
export const factsOfObject = (told: Told): Fact[] => known([
  ['ID', one(told, 'id', String)],
  ['Existence', one(told, 'existence', sure)], ['Type is right', one(told, 'confidence', sure)], ['Is an obstacle', one(told, 'obstacle', sure)],
  ['State', told.text('state')], ['Movement', told.text('movement')], ['Its way', told.text('direction')], ['Selected', yes(told, 'selected')],
  ['Acceleration', both(told, 'acceleration', 1, 'm/s²')], ['Yaw rate', one(told, 'yaw_rate', (v) => `${degrees(v)} °/s`)],
  ['TTC', one(told, 'ttc', seconds)], ['TTM', one(told, 'ttm', seconds)], ['Zone', told.text('zone')], ['Lane', told.text('lane')], ['Hidden', told.text('occlusion')],
  ['Measured to', told.text('point')], ['Exact to', errors(told, 'distance', 2, 'm')], ['Speed exact to', errors(told, 'speed', 2, 'm/s')], ['Acceleration exact to', errors(told, 'acceleration', 2, 'm/s²')],
  ['RCS', one(told, 'rcs', (v) => `${signed(v)} dBsm`)], ['Known for', one(told, 'age', seconds) || one(told, 'cycles', (v) => `${v} cycles`)],
])
export const factsOfLine = (told: Told): Fact[] => known([
  ['Type', told.text('type')], ['Color', told.text('color')], ['Confidence', one(told, 'confidence', sure)], ['Quality', told.text('quality')], ['Width of the line', one(told, 'marking_width', (v) => `${v.toFixed(2)} m`)],
  ['Width of the lane', one(told, 'lane_width', metres)], ['Is crossed', yes(told, 'crossing')], ['Leaves to', told.text('departure')], ['TLC', one(told, 'tlc', seconds)], ['ID', one(told, 'id', String)],
])
export const factsOfSign = (told: Told): Fact[] => known([
  ['Existence', one(told, 'existence', sure)], ['Confidence', one(told, 'confidence', sure)], ['Sign below', told.text('more')], ['For the lane', told.text('lane')], ['Country', told.text('country')], ['Is passed', yes(told, 'passed')],
])
export const factsOfLight = (told: Told): Fact[] => known([
  ['Existence', one(told, 'existence', sure)], ['Confidence', one(told, 'confidence', sure)], ['Arrow', told.text('arrow')], ['Type', told.text('type')], ['For the lane', told.text('lane')], ['Is for the car', yes(told, 'relevant')],
])
export const factsOfRoad = (told: Told): Fact[] => known([
  ['Width', one(told, 'width', metres)], ['Curvature', one(told, 'curvature', (v) => (Math.abs(v) < 1e-5 ? 'straight' : `${Math.round(1 / Math.abs(v))} m radius to the ${v > 0 ? 'left' : 'right'}`))], ['Direction', one(told, 'heading', (v) => `${degrees(v)}°`)],
])
export const factsOfHealth = (told: Told): Fact[] => known([
  ['State', told.text('status')], ['Objects', told.text('objects')], ['Lanes', told.text('lanes')], ['Turned by', one(told, 'yaw', (v) => `${signed(v, 2)}°`)], ['Tilted by', one(told, 'pitch', (v) => `${signed(v, 2)}°`)],
])
/** What is wrong with a sensor, so that what it sees cannot be trusted. */
export const problemsOf = (told: Told): string[] => ([
  ['failed', 'has failed'], ['blind', 'is blind'], ['hot', 'is too hot'], ['misaligned', 'looks too far to the side'], ['misaligned_up', 'looks too far up or down'], ['starting', 'is starting'], ['dropped', 'sees more objects than it can send'],
] as const).flatMap(([value, text]) => (told.flag(value) ? [text] : []))
