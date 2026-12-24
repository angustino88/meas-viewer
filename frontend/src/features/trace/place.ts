import type { DecodedValue, Frame } from '../../api/types'
import { withoutCycle } from '../../shared/buses'

/** A signal whose place is shown in the data of its message. */
export interface Place { message: string; signal: string; bits: DecodedValue['place'] }

/** Frames in which a signal is at the same place. In a container that depends on the PDUs that are in it. */
export const messageOf = (r: Frame) => {
  const inside = r.pdu ? [r.name] : (r.pdus ?? []).map((p) => `${p.header}@${p.first}`)
  return [r.channel, withoutCycle(r.channel, r.can_id), r.extended, r.page, ...inside].join('/')
}

export const placeIn = (row: Frame, place: Place | null) => (place && !row.error && place.message === messageOf(row) ? place.bits : undefined)

/** The two hex digits of a byte are four bits each. true: the signal has at least one bit of this digit. */
export function digitsOf(bits: DecodedValue['place']): Record<number, [boolean, boolean]> {
  const result: Record<number, [boolean, boolean]> = {}
  for (const [byte, low, count] of bits) {
    const digits = (result[byte] ??= [false, false])
    if (low + count > 4) digits[0] = true
    if (low < 4) digits[1] = true
  }
  return result
}

const range = (low: number, high: number) => (low === high ? `${low}` : `${low}–${high}`)

/** "byte 0–1", or "byte 3, bit 0–3" when it is only a part of it. Bytes count from 0, and bit 0 is the lowest. */
export function placeText(bits: DecodedValue['place']): string {
  const sorted = [...bits].sort((a, b) => a[0] - b[0])
  const whole = sorted.every(([, , count]) => count === 8)
  if (whole) return `byte ${range(sorted[0]![0], sorted.at(-1)![0])}`
  const parts: string[] = []
  for (let i = 0; i < sorted.length; i++) {
    const [byte, low, count] = sorted[i]!
    let end = byte
    if (count === 8) while (sorted[i + 1]?.[2] === 8) end = sorted[++i]![0]
    parts.push(count === 8 ? `byte ${range(byte, end)}` : `byte ${byte} bit ${range(low, low + count - 1)}`)
  }
  return parts.join(', ')
}
