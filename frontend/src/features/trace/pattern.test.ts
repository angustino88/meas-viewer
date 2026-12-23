import { describe, expect, it } from 'vitest'
import { foundBytes, readPattern } from './pattern'

const at = (data: string, pattern: string) => foundBytes(data, pattern).flatMap((x, i) => (x ? [i] : []))

describe('bytes to look for', () => {
  it('reads bytes however they are written', () => {
    for (const typed of ['8B 30', '8b30', ' 0x8B, 0x30 ', '8B-30']) expect(readPattern(typed)).toEqual({ text: '8B30', error: null })
    expect(readPattern('8B ?? 3?').text).toBe('8B??3?')
    expect(readPattern('8 1').text).toBe('0801')
    expect(readPattern('02: 8B').text).toBe('2:8B')
    expect(readPattern('0x').error).not.toBeNull()
    expect(readPattern('  ')).toEqual({ text: '', error: null })
  })

  it('explains what cannot be read', () => {
    for (const typed of ['speed', '8B3', '2:', ':8B', '1:2:3', '?', '100: 8B', 'FF '.repeat(65)]) expect(readPattern(typed).error, typed).toContain('hex')
  })

  it('finds all places in the data', () => {
    expect(at('8B 30 00 8B 30', '8B30')).toEqual([0, 1, 3, 4])
    expect(at('00 00 00', '0000')).toEqual([0, 1, 2]) // they overlap
    expect(at('18 B3 00', '8B30')).toEqual([]) // only whole bytes
    expect(at('8B 11 30 8C', '8?')).toEqual([0, 3])
    expect(at('8B 8B 8B', '1:8B')).toEqual([1])
    expect(at('8B', '1:8B')).toEqual([])
    expect(at('8B', '')).toEqual([])
    expect(foundBytes('', '8B')).toEqual([])
  })
})
