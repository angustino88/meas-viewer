import { beforeEach, expect, it, vi } from 'vitest'
import type { DiagnosticRow, Diagnostics, Dtc, DtcEntry, NamesLayer } from '../../api/types'
import { csvText } from './busTable'
import { bytesText, choicesOf, chosenDtcs, chosenExchanges, diagnosticsTable, dtcCounts, dtcRows, dtcsTable, ecusOf, exchangesOf, historyOf, lastText, layerNotice, layerOf, LINKS, linksOf, MESSAGE_LIST, namesText, pairsOf, resetDiagnostics, resultCounts, resultText, sourcesText, useDiagnostics } from './diagnostics'

vi.mock('../../api/client', () => ({ api: {}, ApiError: Error }))
beforeEach(resetDiagnostics)

const id = (can_id: number, channel = 1) => ({ channel, can_id, extended: can_id > 0x7ff })
const row = (request_id: number | null, response_id: number | null, sid: number, more: Partial<DiagnosticRow> = {}): DiagnosticRow => ({
  request_id, response_id, sid, service: 'Service', asked: '', answered: '', asked_data: null, asked_length: null, answered_data: null, answered_length: null, numbers: '', state: 'positive', start_ns: 1e9, end_ns: 2e9, after_ns: 5e6, pending: 0, problem: null, refused: null, ...more,
})
const BITS = ['testFailed', 'testFailedThisOperationCycle', 'pendingDTC', 'confirmedDTC', 'testNotCompletedSinceLastClear', 'testFailedSinceLastClear', 'testNotCompletedThisOperationCycle', 'warningIndicatorRequested']
const entry = (at: number, kind: DtcEntry['kind'], status: number | null = null, group: string | null = null): DtcEntry => ({ row: at, at_ns: at * 1e9, kind, status, group })
const dtc = (ecu: number, number: number, text: string, more: Partial<Dtc> = {}): Dtc => ({
  ecu, memory: null, number, text, name: '', first_status: 0x28, changes: 0, clears: 0, cleared_ns: null, back_ns: null, fault: true, unasked: 0, records: [], left_out: 0, history: [entry(1, 'read', 0x28)], ...more,
})
const data: Diagnostics = {
  status_bits: BITS, more_dtcs: false,
  dtcs: [
    dtc(1, 0x030100, 'P0301-00', { name: 'Cylinder 1 misfire', first_status: 0x2f, changes: 2, clears: 1, cleared_ns: 3e9, back_ns: 5e9, history: [entry(1, 'read', 0x2f), entry(2, 'missing', 1), entry(3, 'cleared'), entry(4, 'missing', 0xff), entry(5, 'read', 0x26), entry(6, 'read', 0x2b)] }),
    dtc(1, 0xc10000, 'U0100-00', { clears: 1, cleared_ns: 3e9, history: [entry(1, 'read', 0x28), entry(3, 'cleared'), entry(4, 'group', null, 'emissions')] }),
    dtc(3, 0x030100, 'P0301-00', { unasked: 2 }),
    dtc(3, 0x030100, 'P0301-00', { memory: '0x18', fault: false, first_status: 0x50, history: [entry(1, 'read', 0x50)] }),
  ],
  status: 'ready', until_ns: null, encrypted: false,
  ids: [id(0x7df), id(0x7e8), id(0x7e0), id(0x77c), id(0x712), id(0x18da10f1, 2)],
  links: [[0, 1], [0, 3], [2, 1], [4, 3], [5, null]],
  rows: [
    row(0, 1, 0x10, { asked: 'defaultSession' }),
    row(2, 1, 0x19, { service: 'ReadDTCInformation', asked: 'reportDTCByStatusMask', answered: '2 DTCs: P0301-00, U0100-00', pending: 2, asked_data: '190208', asked_length: 3, answered_data: '5902FF', answered_length: 11 }),
    row(4, 3, 0x22, { state: 'negative', answered: '0x31 requestOutOfRange' }),
    row(4, null, 0x22, { state: 'none', after_ns: null }),
    row(0, null, 0x3e, { state: 'silent', after_ns: null }),
    row(null, 3, 0x22, { state: 'alone', after_ns: null, answered: 'VIN = “A, B”', numbers: '0xF190' }),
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
  expect(chosen({ search: 'f190' })).toEqual([5]) // The list shows only its name.
  expect(chosen({ ecu: '1-77C' })).toEqual([2, 3, 5])
  expect(chosen({ result: 'negative' })).toEqual([2])
  expect(chosen({ result: 'none' })).toEqual([3, 6])
  expect(chosen({ result: 'problem' })).toEqual([5])
})

it('counts the results with the other filters', () => {
  const counts = (patch: object) => resultCounts(all, { ...useDiagnostics.getInitialState(), ...patch })
  expect(counts({})).toEqual({ all: 6, negative: 1, none: 2, problem: 1 })
  expect(counts({ result: 'negative' })).toEqual(counts({})) // the others can still be chosen
  expect(counts({ ecu: '1-77C' })).toEqual({ all: 3, negative: 1, none: 1, problem: 1 })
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
  expect(lines[1]).toBe('1.000000,1,0x7E0,0x7E8,0x19,ReadDTCInformation,reportDTCByStatusMask,positive,"2 DTCs: P0301-00, U0100-00",5,2,,19 02 08,3,59 02 FF …,11')
  expect(lines[2]).toBe('1.000000,1,,0x77C,0x22,Service,,without a request,"VIN = “A, B”",,0,,,,,')
})

it('shows the bytes of a message', () => {
  expect(bytesText('22F190', 3)).toBe('22 F1 90')
  expect(bytesText('62F1', 20)).toBe('62 F1 …')
  expect(bytesText(null, null)).toBe('')
})

it('hides columns, but not those that every row needs', () => {
  const { read, set, use, usual } = MESSAGE_LIST.choice
  expect(usual).toEqual(expect.arrayContaining(['request-data', 'response-data']))
  expect(read(null)).toEqual(usual)
  set(['response-data', 'request-data'])
  expect(use.getState().shown).toEqual(['trace', 'start', 'request-data', 'response-data'])
  set(usual)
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

const codes = dtcRows(data)

it('filters the DTCs', () => {
  const chosen = (patch: object) => chosenDtcs(codes, { ...useDiagnostics.getInitialState(), ...patch }).map((d) => d.index)
  expect(chosen({})).toEqual([0, 1, 2, 3])
  expect(chosen({ search: 'p0301 77c' })).toEqual([2, 3])
  expect(chosen({ search: '0xC10000' })).toEqual([1])
  expect(chosen({ ecu: '1-7E8' })).toEqual([0, 1])
  expect(chosen({ dtcs: 'fault' })).toEqual([0, 1, 2])
  expect(chosen({ dtcs: 'failed' })).toEqual([0])
  expect(chosen({ dtcs: 'confirmed' })).toEqual([0, 2]) // a cleared one is not
  expect(chosen({ dtcs: 'changed' })).toEqual([0])
  expect(chosen({ dtcs: 'cleared' })).toEqual([0, 1])
  expect(dtcCounts(codes, { search: '', ecu: null })).toMatchObject({ all: 4, fault: 3, failed: 1, confirmed: 2, changed: 1, cleared: 2 })
  expect(dtcCounts(codes, { search: '', ecu: '1-7E8' })).toMatchObject({ all: 2, fault: 2 })
  expect(chosen({ dtcs: 'back' })).toEqual([0])
})

it('says what is known about a DTC at the end', () => {
  expect(codes.map((d) => d.ecuText)).toEqual(['0x7E8', '0x7E8', '0x77C', '0x77C, memory 0x18'])
  expect(codes.map((d) => lastText(d, BITS, true))).toEqual([
    '0x2B testFailed, confirmedDTC', 'cleared', '0x28 confirmedDTC, later not asked for', '0x50 testNotCompletedSinceLastClear, testNotCompletedThisOperationCycle',
  ])
})

it('tells the history of a DTC', () => {
  expect(historyOf(codes[0]!, BITS).map((e) => e.text)).toEqual([
    '0x2F testFailed, testFailedThisOperationCycle, pendingDTC, confirmedDTC, testFailedSinceLastClear',
    'Not reported any more, when asked for: testFailed',
    'Cleared (service 0x14)',
    'Not reported any more, although all DTCs were asked for',
    '0x26 testFailedThisOperationCycle, pendingDTC, testFailedSinceLastClear',
    '0x2B now set: testFailed, confirmedDTC; not set any more: pendingDTC',
  ])
  expect(historyOf(codes[1]!, BITS)[2]!.text).toBe('The group “emissions” was cleared. It is not known whether this DTC was one of them.')
  // What came before the second line is not here, so nothing is said about a difference.
  const cut = dtc(1, 1, 'P0000-01', { left_out: 3, history: [entry(1, 'read', 0x28), entry(9, 'read', 0x29), entry(10, 'read', 0x28)] })
  expect(historyOf(cut, BITS).map((e) => e.text).slice(1)).toEqual(['0x29 testFailed, confirmedDTC, testFailedSinceLastClear', '0x28 not set any more: testFailed'])
})

it('writes the DTCs as a table', () => {
  const lines = csvText(dtcsTable(codes, BITS)).trim().split('\r\n')
  expect(lines[1]).toBe('1,0x7E8,,P0301-00,0x030100,Cylinder 1 misfire,1.000000,0x2F,testFailed testFailedThisOperationCycle pendingDTC confirmedDTC testFailedSinceLastClear,6.000000,0x2B,testFailed testFailedThisOperationCycle confirmedDTC testFailedSinceLastClear,2,1,3.000000,5.000000')
  expect(lines[2]).toContain(',3.000000,cleared,,0,1,3.000000,')
})

it('finds a DTC by its name', () => {
  const all = { ...useDiagnostics.getInitialState(), search: 'misfire cylinder' }
  expect(chosenDtcs(codes, all).map((d) => d.text)).toEqual(['P0301-00'])
})

it('says what a file with names is about', () => {
  expect(namesText({ dids: 1, dtcs: 0, ecus: [], layers: [] })).toBe('1 DID')
  expect(namesText({ dids: 6, dtcs: 1, ecus: [0x77c, 0x7e8], layers: [] })).toBe('6 DIDs, 1 DTC, with some only for 0x77C, 0x7E8')
  expect(namesText({ dids: 0, dtcs: 2, ecus: [1, 2, 3, 4], layers: [] })).toBe('2 DTCs, with some only for 0x1, 0x2, 0x3 and 1 more')
  expect(namesText({ dids: 9, dtcs: 0, ecus: [1], layers: [layer('A', [1]), layer('B', []), layer('A1', [1], 'A')] })).toBe('9 DIDs, 2 ECUs, 1 variant')
})

const layer = (name: string, ids: number[], base = ''): NamesLayer => ({ name, title: name, ids, base, dids: 1, dtcs: 0 })

it('finds the ECU in a file only when it is certain', () => {
  const ecus = ecusOf(data)
  // 0x18DA10F1 has never answered.
  expect(ecus.map((x) => [x.name, x.ids])).toEqual([['0x77C', [0x77c, 0x7df, 0x712]], ['0x7E8', [0x7e8, 0x7df, 0x7e0]]])
  const engine = ecus[1]!
  const file = [layer('Engine', [0x7e0, 0x7e8]), layer('Petrol', [0x7e0, 0x7e8], 'Engine'), layer('Diesel', [0x7e0, 0x7e8], 'Engine')]
  expect(layerOf(file, engine)?.name).toBe('Engine')
  expect(layerOf(file, ecus[0]!)).toBeNull()
  expect(layerOf(file.slice(1), engine)).toBeNull()
  expect(layerOf(file.slice(2), engine)?.name).toBe('Diesel')
  expect(layerOf([...file, layer('Copy', [0x7e8])], engine)).toBeNull()
  // The user has to know when there is something to choose.
  expect(layerNotice(file, engine, undefined)).toContain('2 variants')
  expect(layerNotice(file, engine, 'Diesel')).toBe('')
  expect(layerNotice(file, ecus[0]!, undefined)).toBe('')
  expect(layerNotice(file.slice(1), engine, undefined)).toContain('Several')
  expect(layerNotice([layer('X', [])], engine, undefined)).toContain('does not say')
})

it('says from where names are', () => {
  expect(sourcesText([{ file: 'a.pdx', layer: 'Diesel' }, { file: 'b.csv', layer: '' }])).toBe('a.pdx (Diesel), b.csv')
})

const packed = (can_id: number) => ({ channel: 5001, can_id, extended: false })
const ethernet: Diagnostics = {
  ...data, dtcs: [dtc(1, 0x030100, 'P0301-00')],
  // To the engine, the engine, to all, the brakes, to one that is not there, and an address that needs all 32 bits
  ids: [packed(0x0e801001), packed(0x10010000), packed(0x0e80e400), packed(0x10020000), packed(0x0e801003), packed(0xf0000000), id(0x7e8)],
  links: [[0, 1], [2, 1], [2, 3], [4, null], [null, 5], [null, 6]],
  rows: [
    row(0, 1, 0x22), row(2, 3, 0x10), row(4, null, 0x22, { state: 'refused', refused: 'Target unreachable' }),
    row(2, null, 0x3e, { state: 'silent' }), row(null, 5, 0x22, { state: 'alone' }),
  ],
}

it('shows the addresses of diagnostics over Ethernet', () => {
  const rows = exchangesOf(ethernet)
  expect(rows.map((r) => r.ids)).toEqual(['0x0E80 → 0x1001', '0x0E80 → 0xE400, 0x1002', '0x0E80 → 0x1003', '0x0E80 → 0xE400', '– → 0xF000'])
  expect(rows[1]!.sides).toEqual(['0x0E80 to 0xE400', '0x1002'])
  expect(rows[0]!.messages).toEqual(['3001-63458']) // all frames of TCP 13400
  expect(choicesOf(rows).ecus.map((x) => x.name)).toEqual(['0x1001', '0x1002', '0x1003', '0xE400', '0xF000'])
  expect(resultText(rows[2]!)).toBe('Not delivered: Target unreachable')
  expect(chosenExchanges(rows, { ...useDiagnostics.getInitialState(), result: 'none' }).map((r) => r.row)).toEqual([2])
  expect(csvText(diagnosticsTable(rows.slice(2, 3), ethernet.ids))).toContain('DoIP 1,0x0E80 to 0x1003,,0x22,Service,,not delivered: Target unreachable')
  expect(dtcRows(ethernet)[0]!.ecuText).toBe('0x1001')
  expect(pairsOf(ethernet)).toEqual([{ channel: '1', request: '', response: '0x7E8' }])
})

it('does not mix up addresses and CAN identifiers', () => {
  const ecus = ecusOf({ ...ethernet, ids: [...ethernet.ids.slice(0, 6), id(0x1001)] })
  expect(ecus.map((x) => x.name)).toEqual(['0x1001', '0x1001', '0x1002', '0xF000'])
  const layer = (name: string, ...ids: number[]): NamesLayer => ({ name, title: name, ids, base: '', dids: 1, dtcs: 0 })
  const layers = [layer('can', 0x1001), layer('ip', 2 ** 32 + 0x1001)]
  expect(ecus.slice(0, 2).map((x) => layerOf(layers, x)?.name)).toEqual(['can', 'ip'])
  expect(layerNotice(layers.slice(0, 1), ecus[1]!, undefined)).toContain('does not say all identifiers')
  expect(namesText({ dids: 1, dtcs: 0, ecus: [2 ** 32 + 0x1001], layers: [] })).toContain('0x1001')
})
