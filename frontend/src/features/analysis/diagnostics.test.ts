import { beforeEach, expect, it, vi } from 'vitest'
import type { DiagnosticRow, Diagnostics } from '../../api/types'
import { csvText } from './busTable'
import { choicesOf, chosenExchanges, diagnosticsTable, exchangesOf, LINKS, linksOf, pairsOf, resetDiagnostics, resultText, useDiagnostics } from './diagnostics'

vi.mock('../../api/client', () => ({ api: {}, ApiError: Error }))
beforeEach(resetDiagnostics)

const id = (can_id: number, channel = 1) => ({ channel, can_id, extended: can_id > 0x7ff })
const row = (request_id: number | null, response_id: number | null, sid: number, more: Partial<DiagnosticRow> = {}): DiagnosticRow => ({
  request_id, response_id, sid, service: 'Service', asked: '', answered: '', state: 'positive', start_ns: 1e9, end_ns: 2e9, after_ns: 5e6, pending: 0, problem: null, ...more,
})
const data: Diagnostics = {
  status: 'ready', until_ns: null,
  ids: [id(0x7df), id(0x7e8), id(0x7e0), id(0x77c), id(0x712), id(0x18da10f1, 2)],
  links: [[0, 1], [0, 3], [2, 1], [4, 3], [5, null]],
  rows: [
    row(0, 1, 0x10, { asked: 'defaultSession' }),
    row(2, 1, 0x19, { service: 'ReadDTCInformation', asked: 'reportDTCByStatusMask', answered: '2 DTCs: P0301-00, U0100-00', pending: 2 }),
    row(4, 3, 0x22, { state: 'negative', answered: '0x31 requestOutOfRange' }),
    row(4, null, 0x22, { state: 'none', after_ns: null }),
    row(0, null, 0x3e, { state: 'silent', after_ns: null }),
    row(null, 3, 0x22, { state: 'alone', after_ns: null, answered: 'VIN = “A, B”' }),
    row(5, null, 0x22, { state: 'none', after_ns: null }),
  ],
}
const all = exchangesOf(data)

it('knows the ECU of a row', () => {
  expect(all.map((r) => r.ids)).toEqual(['0x7DF → 0x7E8', '0x7E0 → 0x7E8', '0x712 → 0x77C', '0x712 → –', '0x7DF → –', '– → 0x77C', '0x18DA10F1 → –'])
  // Without an answer it is the ECU that was asked, but a request to all has several.
  expect(all.map((r) => r.ecu.can_id)).toEqual([0x7e8, 0x7e8, 0x77c, 0x77c, 0x7df, 0x77c, 0x18da10f1])
  expect(all[3]!.messages).toEqual(['1-712', '1-77C'])
  expect(all[6]!.messages).toEqual(['2-18DA10F1x'])
})

it('filters the list', () => {
  const chosen = (patch: object) => chosenExchanges(all, { ...useDiagnostics.getInitialState(), ...patch }).map((r) => r.row)
  expect(chosen({})).toEqual([0, 1, 2, 3, 5, 6])
  expect(chosen({ present: true })).toHaveLength(7)
  expect(chosen({ service: 0x3e })).toEqual([4])
  expect(chosen({ search: 'p0301' })).toEqual([1])
  expect(chosen({ search: '0x22 77c' })).toEqual([2, 5])
  expect(chosen({ ecu: '1-77C' })).toEqual([2, 3, 5])
  expect(chosen({ result: 'negative' })).toEqual([2])
  expect(chosen({ result: 'none' })).toEqual([3, 6])
  expect(chosen({ result: 'problem' })).toEqual([5])
})

it('offers the services and ECUs that are there', () => {
  const { services, ecus } = choicesOf(all)
  expect(services.map((x) => x.name)).toEqual(['0x10 Service', '0x19 ReadDTCInformation', '0x22 Service', '0x3E Service'])
  expect(ecus.map((x) => x.name)).toEqual(['CAN 1, 0x77C', 'CAN 1, 0x7DF', 'CAN 1, 0x7E8', 'CAN 2, 0x18DA10F1'])
})

it('says the result in words', () => {
  expect(resultText(row(0, 1, 0x14))).toBe('OK')
  expect(resultText(row(0, 1, 0x14, { state: 'pending', pending: 3 }))).toBe('Only “pending”, 3 times')
  expect(all.slice(3, 5).map(resultText)).toEqual(['No answer', 'No answer wanted'])
})

it('writes a table for another program', () => {
  const lines = csvText(diagnosticsTable([all[1]!, all[5]!], data.ids)).trim().split('\r\n')
  expect(lines[1]).toBe('1.000000,1,0x7E0,0x7E8,0x19,ReadDTCInformation,reportDTCByStatusMask,positive,"2 DTCs: P0301-00, U0100-00",5,2,')
  expect(lines[2]).toBe('1.000000,1,,0x77C,0x22,Service,,without a request,"VIN = “A, B”",,0,')
})

it('reads the identifiers of the user', () => {
  const found = linksOf(pairsOf(data))
  expect(found).toEqual({ links: '1-7DF.1-7E8,1-7DF.1-77C,1-7E0.1-7E8,1-712.1-77C,2-18DA10F1x.' })
  expect(LINKS.test((found as { links: string }).links)).toBe(true)
  const one = (request: string, response = '') => linksOf([{ channel: '3', request, response }])
  expect(one(' 7e0 ', '0x7E8')).toEqual({ links: '3-7E0.3-7E8' })
  expect(one('100x')).toEqual({ links: '3-100x.' })
  for (const wrong of [one(''), one('7E0', '7E0'), one('7E0 7E8'), one('FFF'), one('20000000')]) expect(wrong).toHaveProperty('error')
})
