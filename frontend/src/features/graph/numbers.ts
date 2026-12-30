import { drawn } from '../workspace/data'
import type { useWorkspace } from '../workspace/store'
import { type SignalStyle, writeValue } from '../workspace/style'

type State = ReturnType<typeof useWorkspace.getState>

/** Decimal, hexadecimal or binary numbers. How many decimals there are belongs to the first one. */
export type Base = 'dec' | 'hex' | 'bin'
export const BASES: Record<Base, string> = { dec: 'Decimal', hex: 'Hexadecimal', bin: 'Binary' }
export const baseOf = (format: SignalStyle['format']): Base => (format === 'hex' || format === 'bin' ? format : 'dec')

/** The signals that a choice in the toolbar changes: the selected ones, or all */
export const targets = (s: Pick<State, 'selected' | 'signals' | 'panes'>) => (s.selected.length ? s.selected : s.panes.flatMap((p) => p.signals)).filter((id) => s.signals[id])

/** What all of them have, or null */
export function commonBase(s: Pick<State, 'selected' | 'signals' | 'panes'>): Base | null {
  const [first, ...others] = new Set(targets(s).map((id) => baseOf(s.signals[id]!.style.format)))
  return first && !others.length ? first : null
}

export function setBase(s: State, base: Base) {
  // Back to decimal numbers, a signal that already has some keeps its number of decimals.
  const ids = targets(s).filter((id) => baseOf(s.signals[id]!.style.format) !== base)
  if (ids.length) s.setStyle(ids, { format: base === 'dec' ? 'auto' : base })
}

const ORDER: Base[] = ['dec', 'hex', 'bin']
/** For the key: the next one. Different ones all become hexadecimal first. */
export function nextBase(s: State) {
  const now = commonBase(s)
  setBase(s, now ? ORDER[(ORDER.indexOf(now) + 1) % ORDER.length]! : 'hex')
}

type Values = { values: (number | null)[] }
const known = new WeakMap<Values, { whole: boolean; most: number }>()
/** Whether all values are whole numbers, and the longest one of them */
export function numbersIn(data: Values) {
  let found = known.get(data)
  if (!found) {
    found = { whole: true, most: 0 }
    for (const v of data.values) {
      if (v === null) continue
      if (!Number.isSafeInteger(v)) found.whole = false
      if (Math.abs(v) > Math.abs(found.most)) found.most = v
    }
    known.set(data, found)
  }
  return found
}

/** What an axis writes. Decimal as soon as one of its signals is, or has values between the whole numbers. */
export function axisBase(signals: { style: Pick<SignalStyle, 'format'> }[], data: (Values | undefined)[]): Base {
  const base = baseOf(signals[0]?.style.format ?? 'auto')
  return signals.every((s) => baseOf(s.style.format) === base) && data.every((d) => !d || numbersIn(d).whole) ? base : 'dec'
}

/** Steps of an axis that are round in hexadecimal and binary numbers */
export const POWERS = Array.from({ length: 53 }, (_, i) => 2 ** i)

/** A number on an axis. A binary one that is too long for it is hexadecimal, because a part of it would be wrong. */
export function axisNumber(v: number, base: Exclude<Base, 'dec'>, fits: (text: string) => boolean): string {
  const text = writeValue(v, base)
  return base === 'bin' && !fits(text) ? writeValue(v, 'hex') : text
}

/** The longest number that the legend and the axis have to show for a signal, or nothing if it is decimal */
export function longestNumber(id: string, { format }: Pick<SignalStyle, 'format'>, atProbes: (number | string | null)[]): string {
  if (baseOf(format) === 'dec') return ''
  const data = drawn.get(id)
  return [data ? numbersIn(data).most : 0, ...atProbes].map((v) => writeValue(v, format)).reduce((a, b) => (b.length > a.length ? b : a), '')
}
