import type { Frame, TraceFilter } from '../../api/types'
import { withoutCycle } from '../../shared/buses'
import { useLayout } from '../workspace/shortcuts'
import { keyOf } from './messages'

/** What a row in fixed position stands for. The frame in it changes with the time. */
export const rowOf = (r: Frame) => [r.channel, withoutCycle(r.channel, r.can_id), r.extended, r.rx, r.error, r.page, ...(r.pdu ? [r.name] : [])].join('/')

/** Rows that stay at the top in fixed position: the key of the message, as the server reads it, and the row. */
export interface Pin { message: string; row: string }

export function pinOf(row: Frame): Pin | null {
  const message = keyOf(row)
  return message === null ? null : { message, row: rowOf(row) }
}
export const isPinned = (pins: Pin[], row: Frame) => pins.some((p) => p.row === rowOf(row))

export function togglePin(row: Frame) {
  const pin = pinOf(row)
  if (!pin) return
  const { pins } = useLayout.getState()
  useLayout.setState({ pins: isPinned(pins, row) ? pins.filter((p) => p.row !== pin.row) : [...pins, pin] })
}

/** Of a message: the channel and the identifier, see `keyOf`. */
export const KEY = /^\d+-[0-9A-F]+x?$/
export const isPins = (saved: unknown): saved is Pin[] =>
  Array.isArray(saved) && saved.every((p: Partial<Pin> | null) => typeof p?.message === 'string' && KEY.test(p.message) && typeof p.row === 'string')

/** The filter that finds the pinned rows, whatever the trace shows. */
export const pinFilter = (none: TraceFilter, pins: Pin[]): TraceFilter => ({ ...none, messages: { hide: false, keys: [...new Set(pins.map((p) => p.message))].sort() } })

/** The pinned rows in the order in which they were pinned, and then the others. */
export function withPins(rows: Frame[], found: Frame[], pins: Pin[]): { top: Frame[]; rest: Frame[] } {
  if (!pins.length) return { top: [], rest: rows }
  const top = pins.flatMap((p) => found.find((r) => rowOf(r) === p.row) ?? [])
  return { top, rest: rows.filter((r) => !isPinned(pins, r)) }
}
