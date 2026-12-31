import { describe, expect, it } from 'vitest'
import {
  formatBytes, formatCanId, formatDelta, formatSeconds, formatValue, formatWait, formatWhen, parseSeconds, shorten } from './format'

describe('time', () => {
  it('keeps every nanosecond', () => {
    expect(formatSeconds(12_000_200_033)).toBe('12.000200033')
    expect(formatSeconds(86_400_000_000_001)).toBe('86400.000000001')
    expect(formatSeconds(-5)).toBe('-0.000000005')
    expect(formatSeconds(1_999_999_999, 3)).toBe('1.999')
  })
  it('reads what it writes', () => {
    for (const ns of [0, 1, 12_000_200_033, 86_400_000_000_001]) {
      expect(parseSeconds(formatSeconds(ns))).toBe(ns)
    }
  })
  it('accepts normal user input and rejects the rest', () => {
    expect(parseSeconds('12')).toBe(12e9)
    expect(parseSeconds(' 1,5 s ')).toBe(1.5e9)
    expect(parseSeconds('.5')).toBe(5e8)
    for (const bad of ['', 'abc', '.', '-1', '1.2.3']) expect(parseSeconds(bad)).toBeNull()
  })
  it('chooses a unit for differences', () => {
    expect(formatDelta(125)).toBe('125 ns')
    expect(formatDelta(-1_500)).toBe('-1.5 µs')
    expect(formatDelta(10_000_001)).toBe('10.000001 ms')
    expect(formatDelta(5_000_000_125)).toBe('5.000000125 s')
  })
})

it('formats values, sizes and identifiers', () => {
  expect(formatValue(null)).toBe('–')
  expect(formatValue(0.1 + 0.2)).toBe('0.3')
  expect(formatValue(1e-7)).toBe('1.00000e-7')
  expect(formatValue('18446744073709551615')).toBe('18446744073709551615')
  expect(formatBytes(8e9)).toBe('8.0 GB')
  expect(formatBytes(999_900)).toBe('1.0 MB')
  expect(formatCanId(0x100, false)).toBe('0x100')
  expect(formatCanId(0xcf00400, true)).toBe('0x0CF00400')
})

it('writes waiting times without false precision', () => {
  expect([0, 12, 54, 58, 89, 3599, 3600, 3900].map(formatWait)).toEqual(['5 s', '15 s', '55 s', '1 min', '1 min', '1 h', '1 h', '1 h 5 min'])
})

it('reads negative seconds only where they make sense', () => {
  expect(parseSeconds('-1.5', true)).toBe(-1_500_000_000)
  expect(parseSeconds(' − 0,25 s', true)).toBe(-250_000_000)
  expect(parseSeconds('-', true)).toBeNull()
  expect(parseSeconds('-1.5')).toBeNull()
})

it('shortens a text only as much as needed', () => {
  const measure = (s: string) => s.length * 10
  expect(shorten('EngineSpeed', 110, measure)).toBe('EngineSpeed')
  expect(shorten('EngineSpeed', 65, measure)).toBe('Engin…')
  expect(shorten('EngineSpeed', 12, measure)).toBe('')
})

it('says the day and the time of an answer', () => {
  expect(formatWhen('2026-12-31T04:05:59')).toBe('31 Dec 2026, 04:05') // without a zone, it is the one of the reader
})
