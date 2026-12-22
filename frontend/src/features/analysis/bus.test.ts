import { expect, it } from 'vitest'
import type { BusChannel, BusHealth, BusMessage } from '../../api/types'
import { findingsOf, guessRate, highest, isShortened, loadOf, matches } from './bus'

const MS = 1e6
const channel = (c: Partial<BusChannel>): BusChannel =>
  ({ channel: 1, frames: 1, slow_bits: [0], fast_bits: null, silence_count: 0, silences: [], errors: 0, burst_count: 0, bursts: [], ...c })
const message = (m: Partial<BusMessage>): BusMessage =>
  ({ channel: 1, can_id: 0x100, extended: false, name: null, count: 100, first_ns: 0, last_ns: 9e9, cycle_ns: 10 * MS, jitter_ns: 0, shortest_ns: 1, longest: null, gap_count: 0, gaps: [], starts_late: false, stops_early: false, ...m })
const bus = (channels: BusChannel[], messages: BusMessage[] = []): BusHealth => ({ status: 'ready', duration_ns: 10e9, window_ns: 1e9, channels, messages })

it('lists what is unusual in the order of time', () => {
  const list = findingsOf(bus(
    [channel({ silences: [{ start_ns: 5e9, end_ns: 6e9 }], bursts: [{ start_ns: 2e9, end_ns: 2e9, count: 1 }] })],
    [
      message({ name: 'Engine', gaps: [{ start_ns: 3e9, end_ns: 3e9 + 140 * MS }], gap_count: 1 }),
      message({ can_id: 0x200, stops_early: true, last_ns: 4e9 }),
      message({ can_id: 0x300, starts_late: true, first_ns: 2e9 }),
      message({ can_id: 0x400, cycle_ns: null }),
    ],
  ))
  expect(list.map((f) => [f.id, f.text])).toEqual([
    ['0x300', 'First frame only at 2.000 s, sent every 10 ms'],
    ['', '1 error frame'],
    ['0x100', '13 frames missing, sent every 10 ms'],
    ['0x200', 'No more frames until the end, sent every 10 ms'],
    ['', 'No frames from any message'],
  ])
  expect(list.filter((f) => matches(f, { search: 'eng', channel: null }))).toHaveLength(1)
  expect(list.filter((f) => matches(f, { search: '0x2', channel: 2 }))).toHaveLength(0)
})

it('says when the list is shortened', () => {
  expect(isShortened(bus([channel({})], [message({ gap_count: 1, gaps: [{ start_ns: 0, end_ns: 1 }] })]))).toBe(false)
  expect(isShortened(bus([channel({ burst_count: 3 })]))).toBe(true)
})

it('computes the bus load', () => {
  const times = { window_ns: 1e9, duration_ns: 2.1e9 }
  // 100,000 bits at 500 kbit/s are 200 ms. The last 0.1 s is too short for a peak.
  expect(loadOf(channel({ slow_bits: [100_000, 250_000, 50_000] }), times, 500, 2000)).toEqual({ percent: [20, 50], peak: 50, peakAt: 1, average: expect.closeTo(38.1, 1) })
  // A longer one is drawn, but a few frames more or less must not make it the peak.
  expect(loadOf(channel({ slow_bits: [100_000, 99_000] }), { window_ns: 1e9, duration_ns: 1.9e9 }, 500, 2000)).toMatchObject({ percent: [20, 22], peak: 20, peakAt: 0 })
  expect(loadOf(channel({ slow_bits: [100_000], fast_bits: [400_000] }), { window_ns: 1e9, duration_ns: 1e9 }, 500, 2000).percent).toEqual([40])
  expect(guessRate(channel({ slow_bits: Array(10).fill(600_000) }), bus([]), 2000)).toBe(1000)
  expect(guessRate(channel({ slow_bits: Array(10).fill(100_000) }), bus([]), 2000)).toBe(500)
})

it('keeps every peak when it draws fewer points', () => {
  expect(highest([1, 9, 2, 3, 4], 3)).toEqual([9, 3, 4])
  expect(highest([1, 2], 3)).toEqual([1, 2])
})
