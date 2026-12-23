import type { DecodedValue } from '../../api/types'

export interface Difference { name: string; unit: string; first: DecodedValue | null; second: DecodedValue | null; same: boolean; difference: number | null }

/** Signals of two frames side by side. A signal can be in one of them only: another message, or another page of a multiplexed one. */
export function differences(first: DecodedValue[], second: DecodedValue[]): Difference[] {
  const names = [...new Set([...first, ...second].map((v) => v.name))]
  return names.map((name) => {
    const a = first.find((v) => v.name === name) ?? null
    const b = second.find((v) => v.name === name) ?? null
    const same = !!a && !!b && a.raw === b.raw && a.value === b.value
    const states = a?.text != null || b?.text != null // "Gear_4 − Gear_3" has no meaning
    return { name, unit: (a ?? b)!.unit, first: a, second: b, same, difference: a && b && !same && !states ? b.value - a.value : null }
  })
}
