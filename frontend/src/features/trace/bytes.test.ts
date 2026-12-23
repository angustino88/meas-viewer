import { describe, expect, it } from 'vitest'
import { byteCount, dataRuns, dataWidth, dlcCode } from './bytes'

const hex = (n: number) => Array.from({ length: n }, (_, i) => i.toString(16).toUpperCase().padStart(2, '0')).join(' ')
const text = (data: string, previous?: string) => dataRuns(data, previous).map((r) => r.text).join('')

describe('data of a frame', () => {
  it('knows the DLC code of CAN FD lengths', () => {
    expect([8, 12, 48, 64].map((n) => dlcCode(n, true))).toEqual([8, 9, 14, 15])
    expect(dlcCode(8, false)).toBe(8)
    expect(dlcCode(13, true)).toBe(13) // not a length of CAN FD: shown as it is
  })

  it('keeps every byte of a CAN FD frame', () => {
    expect(text(hex(64)).split(/ +/)).toEqual(hex(64).split(' '))
    expect(text(hex(9))).toBe('00 01 02 03 04 05 06 07  08')
    expect(dataRuns('')).toEqual([])
  })

  it('knows how wide the data is', () => {
    for (const n of [0, 1, 8, 9, 48, 64]) {
      expect(byteCount(n ? hex(n) : '')).toBe(n)
      expect(dataWidth(n)).toBe(text(n ? hex(n) : '').length)
    }
  })

  it('marks bytes that changed', () => {
    expect(dataRuns('00 11 22 33', '00 10 20 33')).toEqual([
      { text: '00', changed: false }, { text: ' 11 22', changed: true }, { text: ' 33', changed: false },
    ])
    expect(dataRuns('00 11', '00')).toEqual([{ text: '00', changed: false }, { text: ' 11', changed: true }])
    expect(dataRuns('00 11')).toEqual([{ text: '00 11', changed: false }]) // nothing to compare with
  })

  it('marks bytes that were found, without the gaps around them', () => {
    expect(dataRuns('00 11 22 33', null, [false, true, true, false])).toEqual([
      { text: '00 ', changed: false }, { text: '11 22', changed: false, found: true }, { text: ' 33', changed: false },
    ])
    const both = dataRuns(hex(9), hex(9).replace('08', 'FF'), [true, ...Array<boolean>(6).fill(false), true, true])
    expect(both.map((r) => r.text)).toEqual(['00', ' 01 02 03 04 05 06 ', '07', '  08'])
    expect(both.map((r) => r.text).join('')).toBe(text(hex(9)))
  })
})
