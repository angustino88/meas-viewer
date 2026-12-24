import type { ContainedPdu, DecodedValue } from '../../api/types'
import { pduName } from './row'

export interface Difference { name: string; unit: string; first: DecodedValue | null; second: DecodedValue | null; same: boolean; difference: number | null }

/** By name. In a container, with the name of its PDU, and a number when it is in the frame more than once. */
function named(values: DecodedValue[], pdus: ContainedPdu[] | null): Map<string, DecodedValue> {
  const parts = pdus?.map(pduName) ?? []
  return new Map(values.map((v) => {
    if (v.pdu === null) return [v.name, v]
    const pdu = parts[v.pdu]!
    const before = parts.slice(0, v.pdu).filter((x) => x === pdu).length
    return [`${pdu}${before ? ` (${before + 1})` : ''}: ${v.name}`, v]
  }))
}

/** Signals of two frames side by side. A signal can be in one of them only: another message, or another page of a multiplexed one. */
export function differences(first: DecodedValue[], second: DecodedValue[], pdusOfFirst: ContainedPdu[] | null = null, pdusOfSecond: ContainedPdu[] | null = null): Difference[] {
  const [left, right] = [named(first, pdusOfFirst), named(second, pdusOfSecond)]
  return [...new Set([...left.keys(), ...right.keys()])].map((name) => {
    const a = left.get(name) ?? null
    const b = right.get(name) ?? null
    const same = !!a && !!b && a.raw === b.raw && a.value === b.value
    const states = a?.text != null || b?.text != null // "Gear_4 − Gear_3" has no meaning
    return { name, unit: (a ?? b)!.unit, first: a, second: b, same, difference: a && b && !same && !states ? b.value - a.value : null }
  })
}
