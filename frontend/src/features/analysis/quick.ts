import type { SignalInfo } from '../../api/types'
import { nameFor } from './formula'

export interface QuickNumber { key: string; label: string; start?: string; seconds?: true }
export interface QuickFormula {
  id: string
  title: string
  hint: string
  finds: boolean // 1 where something is wrong, so that it can be searched for
  signals: string[] // what they are, "Signal" when there is nothing to say about them
  numbers: QuickNumber[]
  fits?: RegExp[] // the units of these signals
  /** `s` are the names of the signals in the formula, `n` the numbers. */
  formula: (s: string[], n: Record<string, number>, units: string[]) => string
  name: (s: string[]) => string
  unit?: (units: string[]) => string
}

const LONGER: QuickNumber = { key: 'time', label: 'Longer than', start: '0.1', seconds: true }

/** Factors to m/s and to km, for the units that a speed usually has. Without a known one it is km/h. */
function speed(unit: string): { toMs: string; toKm: string } {
  if (/^m\s*\/\s*s(ec)?$/i.test(unit)) return { toMs: '', toKm: ' / 1000' }
  if (/^(mph|mi\s*\/\s*h)$/i.test(unit)) return { toMs: ' * 0.44704', toKm: ' * 1.609344 / 3600' }
  return { toMs: ' / 3.6', toKm: ' / 3600' }
}

/** Formulas that are needed often. Only a signal and a few numbers have to be filled in. */
export const QUICK: QuickFormula[] = [
  {
    id: 'counter', title: 'Counter wrong', finds: true, signals: ['Counter'], numbers: [{ key: 'low', label: 'Counts from' }, { key: 'high', label: 'up to' }],
    hint: '1 where the counter does not go up by one, also after a lost frame.',
    formula: ([x], { low, high }) => `delta(${x}) % ${high! - low! + 1} != 1`, name: ([x]) => `${x}_wrong`,
  },
  {
    id: 'timeout', title: 'Timeout', finds: true, signals: ['Signal'], numbers: [LONGER],
    hint: '1 at the first sample after a gap that was too long.',
    formula: ([x], { time }) => `cycle_time(${x}) > ${time}`, name: ([x]) => `${x}_timeout`,
  },
  {
    id: 'stuck', title: 'Value stands still', finds: true, signals: ['Signal'], numbers: [{ ...LONGER, start: '1' }],
    hint: '1 while the signal is still sent, but its value has not changed for too long.',
    formula: ([x], { time }) => `true_for(delta(${x}) == 0) > ${time}`, name: ([x]) => `${x}_stuck`,
  },
  {
    id: 'state', title: 'Too long at a value', finds: true, signals: ['Signal'], numbers: [{ key: 'value', label: 'Value' }, LONGER],
    hint: '1 when the signal has had this value or state for too long.',
    formula: ([x], { value, time }) => `true_for(${x} == ${value}) > ${time}`, name: ([x]) => `${x}_too_long`,
  },
  {
    id: 'limits', title: 'Outside limits', finds: true, signals: ['Signal'], numbers: [{ key: 'low', label: 'Lowest' }, { key: 'high', label: 'Highest' }],
    hint: '1 where the signal is below the lowest or above the highest value.',
    formula: ([x], { low, high }) => `${x} < ${low} or ${x} > ${high}`, name: ([x]) => `${x}_outside`,
  },
  {
    id: 'jump', title: 'Jump', finds: true, signals: ['Signal'], numbers: [{ key: 'step', label: 'By more than' }],
    hint: '1 where the signal changes by more than this from one sample to the next.',
    formula: ([x], { step }) => `abs(delta(${x})) > ${step}`, name: ([x]) => `${x}_jump`,
  },
  {
    id: 'differ', title: 'Two signals differ', finds: true, signals: ['Signal', 'Compare with'], numbers: [{ key: 'step', label: 'By more than' }],
    hint: '1 where the two signals are too far apart.',
    formula: ([a, b], { step }) => `abs(${a} - ${b}) > ${step}`, name: ([a, b]) => `${a}_${b}_differ`,
  },
  {
    id: 'slope', title: 'Change per second', finds: false, signals: ['Signal'], numbers: [], hint: 'How fast the signal rises or falls.',
    formula: ([x]) => `derivative(${x})`, name: ([x]) => `${x}_change`, unit: ([u]) => (u ? `${u}/s` : '1/s'),
  },
  {
    id: 'smooth', title: 'Smooth', finds: false, signals: ['Signal'], numbers: [{ key: 'time', label: 'Mean over', start: '0.5', seconds: true }],
    hint: 'Less noise, without delay.',
    formula: ([x], { time }) => `mean(${x}, ${time})`, name: ([x]) => `${x}_smooth`, unit: ([u]) => u!,
  },
  {
    id: 'difference', title: 'Difference', finds: false, signals: ['Signal', 'minus'], numbers: [], hint: 'The first signal minus the second one.',
    formula: ([a, b]) => `${a} - ${b}`, name: ([a, b]) => `${a}_minus_${b}`, unit: ([u]) => u!,
  },
  {
    id: 'count', title: 'How often', finds: false, signals: ['Signal'], numbers: [{ key: 'value', label: 'Value' }],
    hint: 'Counts how many times the signal has changed to this value or state.',
    formula: ([x], { value }) => `count_true(${x} == ${value})`, name: ([x]) => `${x}_count`,
  },
  {
    id: 'acceleration', title: 'Acceleration', finds: false, signals: ['Speed'], numbers: [], hint: 'From a speed in km/h, m/s or mph, by its unit. Without a unit, it is taken as km/h.',
    formula: ([v], _, [u]) => `derivative(${v})${speed(u!).toMs}`, name: () => 'Acceleration', unit: () => 'm/s2',
  },
  {
    id: 'distance', title: 'Distance', finds: false, signals: ['Speed'], numbers: [], hint: 'From a speed in km/h, m/s or mph, by its unit. Without a unit, it is taken as km/h.',
    formula: ([v], _, [u]) => `integral(${v})${speed(u!).toKm}`, name: () => 'Distance', unit: () => 'km',
  },
  {
    id: 'power', title: 'Engine power', finds: false, signals: ['Speed in rpm', 'Torque in Nm'], numbers: [], fits: [/^(rpm|u\/min|1\/min|min-1|min\^-1)$/i, /^n\W?m$/i], hint: 'Speed times torque, in kW.',
    formula: ([n, m]) => `${n} * ${m} / 9549`, name: () => 'Power', unit: () => 'kW',
  },
  {
    id: 'electric', title: 'Electrical power', finds: false, signals: ['Voltage in V', 'Current in A'], numbers: [], fits: [/^v$/i, /^a$/i], hint: 'Voltage times current, in kW.',
    formula: ([u, i]) => `${u} * ${i} / 1000`, name: () => 'ElectricalPower', unit: () => 'kW',
  },
]

/** Puts signals that were chosen in any order where their unit belongs. */
export function arrange({ fits }: QuickFormula, signals: (SignalInfo | null)[]): (SignalInfo | null)[] {
  if (!fits) return signals
  const found = fits.map((unit) => signals.find((s) => s && unit.test(s.unit.trim())) ?? null)
  const rest = signals.filter((s) => s && !found.includes(s))
  return found.map((s) => s ?? rest.shift() ?? null)
}

export interface Filled { name: string; unit: string; formula: string; inputs: Record<string, string> }

/** The finished formula, or what is still missing. */
export function fill(quick: QuickFormula, signals: (SignalInfo | null)[], numbers: Record<string, string>): Filled | string {
  const inputs: Record<string, string> = {}
  const names: string[] = []
  const units: string[] = []
  for (const [i, label] of quick.signals.entries()) {
    const signal = signals[i]
    if (!signal) return label === 'Signal' ? 'Choose a signal.' : `Choose a signal for “${label}”.`
    const name = nameFor(signal, inputs)
    inputs[name] = signal.id
    names.push(name)
    units.push(signal.unit.trim())
  }
  const values: Record<string, number> = {}
  for (const { key, label, seconds } of quick.numbers) {
    const text = (numbers[key] ?? '').trim().replace(',', '.')
    const value = text ? Number(text) : NaN
    if (!Number.isFinite(value) || (seconds && value <= 0)) return `Enter a number for “${label}”.`
    values[key] = value
  }
  if ('low' in values && values.low! >= values.high!) return 'The first limit must be lower than the second one.'
  return { name: quick.name(names), unit: quick.unit?.(units) ?? '', formula: quick.formula(names, values, units), inputs }
}

/** A name that no computed signal has yet. */
export function freeName(name: string, taken: Set<string>): string {
  let free = name
  for (let n = 2; taken.has(free); n++) free = `${name}_${n}`
  return free
}
