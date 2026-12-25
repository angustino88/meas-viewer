import type { DatabaseSignal } from '../../api/types'

type Place = Pick<DatabaseSignal, 'name' | 'start' | 'length' | 'byte_order' | 'multiplexer'>

/** The numbers of its bits, eight for each byte, the least significant one of a byte first. */
export function bitsOf({ start, length, byte_order }: Pick<Place, 'start' | 'length' | 'byte_order'>): number[] {
  if (byte_order === 'little_endian') return Array.from({ length }, (_, i) => start + i)
  // Motorola: from the most significant bit down, and on at the top of the next byte.
  const bits: number[] = []
  for (let bit = start; bits.length < length; bit = bit % 8 ? bit - 1 : bit + 15) bits.push(bit)
  return bits
}

/** Neighboring bits of one byte with the same signals. Column 0 is bit 7. */
export interface Part { from: number; bits: number; signals: string[]; named: boolean }
/** One byte, or some that no signal uses. */
export type Row = { byte: number; parts: Part[] } | { byte: number; to: number }

/** Fewer empty bytes are drawn one by one. */
const LEAST_EMPTY = 3

export function rowsOf(signals: Place[], bytes: number): Row[] {
  const used = new Map<number, string[]>()
  for (const s of signals) for (const bit of bitsOf(s)) used.set(bit, [...(used.get(bit) ?? []), s.name])
  const count = Math.max(bytes, ...[...used.keys()].map((bit) => Math.floor(bit / 8) + 1), 0)
  /** The name is written once, where the signal has the most space. */
  const widest = new Map<string, Part>()
  const rows: { byte: number; parts: Part[] }[] = []
  for (let byte = 0; byte < count; byte++) {
    const parts: Part[] = []
    for (let column = 0; column < 8; column++) {
      const here = used.get(8 * byte + 7 - column) ?? []
      const last = parts.at(-1)
      if (last && last.signals.join('\n') === here.join('\n')) last.bits++
      else parts.push({ from: column, bits: 1, signals: here, named: false })
    }
    for (const part of parts) {
      const name = part.signals.join('\n')
      if (name && part.bits > (widest.get(name)?.bits ?? 0)) widest.set(name, part)
    }
    rows.push({ byte, parts })
  }
  for (const part of widest.values()) part.named = true
  const result: Row[] = []
  for (let i = 0; i < rows.length; i++) {
    let end = i
    while (end < rows.length && !rows[end]!.parts.some((p) => p.signals.length)) end++
    if (end - i >= LEAST_EMPTY) { result.push({ byte: i, to: end - 1 }); i = end - 1 } else result.push(rows[i]!)
  }
  return result
}

/** The number of a multiplexer with which a signal is sent, as in the file. Null: it is always there. */
const pageOf = (s: Place) => (s.multiplexer?.includes(' = ') ? s.multiplexer.replace(/, multiplexer$/, '') : null)

/** Signals that take turns at the same place cannot be drawn together. */
export const pagesOf = (signals: Place[]): string[] => [...new Set(signals.map(pageOf).filter((x) => x !== null))]

/** Those that are sent together with this page: also its own multiplexer, which can be in a page too. */
export function onPage<T extends Place>(signals: T[], page: string | null): T[] {
  const pages = new Set<string>()
  for (let next = page; next && !pages.has(next);) {
    pages.add(next)
    const parent = signals.find((s) => s.name === next!.split(' = ')[0])
    next = parent ? pageOf(parent) : null
  }
  return signals.filter((s) => { const own = pageOf(s); return own === null || pages.has(own) })
}
