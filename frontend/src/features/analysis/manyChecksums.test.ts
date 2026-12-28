import { expect, it } from 'vitest'
import type { ChecksumFit } from '../../api/types'
import type { Check } from './bus'
import { chosenFor, fitsOf, needsOf, rowsOf, valueFor, withMany, withoutMany } from './manyChecksums'

const check = (message: string, signal: string, can_id: number, other: Partial<Check> = {}): Check => ({
  channel: 1, id: '', message, signal, kind: 'checksum', how: '', state: 'unknown', result: '', first: null, messages: [],
  checksum: { channel: other.channel ?? 1, can_id, extended: false, pdu: false, message, signal, given: false, from_file: false, algorithm: '', formula: null, values: {}, first: null, last: null },
  ...other,
}) as Check
const fit = (frames: number, right: number, fits: boolean, other: Partial<ChecksumFit> = {}): ChecksumFit => ({ needs: [], problem: null, frames, right, fits, ...other })
const use = (message: string, signal: string, algorithm = 'Old') => ({ message, signal, algorithm, values: {}, first: null, last: null })
const now = (values: Record<string, string> = {}) => ({ algorithm: 'New', values, first: 1, last: null })

const rows = rowsOf([
  check('EEC1 (SA 0x00)', 'CRC', 1), { ...check('Speed', 'Counter', 2), kind: 'counter', checksum: null }, check('EEC1 (SA 0x03)', 'CRC', 3, { channel: 2 }),
  check('Door', 'CRC', 4), check('Door', 'CRC_2', 4),
])

it('has one row for a message on several channels or from several senders', () => {
  expect(rows.map((r) => [r.message, r.signal, r.places.map((p) => p.can_id), r.channels])).toEqual([
    ['EEC1', 'CRC', [1, 3], [1, 2]], ['Door', 'CRC', [4], [1]], ['Door', 'CRC_2', [4], [1]],
  ])
  const pdu = check('Seat', 'CRC', 5)
  expect(rowsOf([{ ...pdu, checksum: { ...pdu.checksum!, pdu: true } }])[0]!.places[0]!.pdu).toBe('Seat')
})

it('puts the results of all places of a message together', () => {
  const found = fitsOf(rows, [fit(500, 500, true), fit(500, 2, false), fit(500, 499, true), fit(0, 0, false, { problem: 'Why' })])
  expect(found).toEqual([
    { frames: 1000, right: 502, fits: false, problem: null }, { frames: 500, right: 499, fits: true, problem: null }, { frames: 0, right: 0, fits: false, problem: 'Why' },
  ])
  expect(fitsOf(rows, [fit(500, 500, true), fit(0, 0, false, { problem: 'Why' }), fit(0, 0, false), fit(0, 0, false)])[0]!.fits).toBe(true)
})

it('asks for each name of the algorithm once', () => {
  const needs = (counter: string | null) => fit(1, 1, true, { needs: [{ name: 'DataID', signal: null }, { name: 'Counter', signal: counter }] })
  expect(needsOf([needs('A'), needs('A')])[1]).toEqual({ name: 'Counter', signal: 'A' })
  expect(needsOf([needs('A'), needs('B'), needs('A')])[1]!.signal).toBe('of each message')
  expect(needsOf([needs('A'), needs(null), needs('A')])[1]!.signal).toBeNull()
  expect(needsOf(undefined)).toEqual([])
})

it('reads the value for one message as the backend does', () => {
  const table = 'Message\tID\nDoor\t0x12\nEEC1; 0x0A, 1Fh\ndoor 3'
  expect([valueFor(table, 'DOOR'), valueFor(table, 'EEC1'), valueFor(table, 'Seat')]).toEqual(['0x12', '0x0A, 1Fh', ''])
  expect([valueFor(' 0x12 ', 'Door'), valueFor('1, 2\n3', 'Door'), valueFor('AliveCounter', 'Door'), valueFor('', 'Door')]).toEqual(['0x12', '1, 2\n3', 'AliveCounter', ''])
})

it('applies an algorithm to the selected messages only, before the choices with a wildcard', () => {
  const uses = [use('*', 'CRC*'), use('door', 'crc'), use('Seat', 'CRC')]
  const next = withMany(uses, rows.slice(0, 2), now({ DataID: 'EEC1 5\nX 6', Mask: '7' }))
  expect(next.map((u) => [u.message, u.signal, u.algorithm, u.values])).toEqual([
    ['EEC1', 'CRC', 'New', { DataID: '5', Mask: '7' }], ['Door', 'CRC', 'New', { Mask: '7' }], ['*', 'CRC*', 'Old', {}], ['Seat', 'CRC', 'Old', {}],
  ])
  expect(next[0]).toMatchObject({ first: 1, last: null })
  expect([chosenFor(uses, rows[0]!), chosenFor(uses, rows[1]!)]).toEqual([null, uses[1]])
  expect(withoutMany(next, rows)).toEqual([uses[0], uses[2]])
})
