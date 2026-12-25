import { describe, expect, it } from 'vitest'
import type { Database, DatabaseChange, DatabaseMessageHead, Importance, MessageDifference, SignalDifference } from '../../api/types'
import { busesOf } from '../trace/databases'
import { combine, commonBus, countLevels, differencesTable, keyOf, LEVELS, linePath, linesOf, listRows, messageId, partner, partnerNames, percent, repeatedText, replaced, summary, valueText, verdict, withLevels } from './compare'
import { currentNode, hasNode, messagesOf, nodesOf, nodeText, ofNode, perNode } from './nodes'

const head = (more: Partial<DatabaseMessageHead> = {}): DatabaseMessageHead => ({ number: 0, name: 'Motion', id: 0x100, extended: false, containers: [], ...more })
const change = (what: string, before: DatabaseChange['before'], after: DatabaseChange['after'], level: Importance = 'check', note: string | null = null): DatabaseChange => ({ what, before, after, level, note })
const signal = (before: string | null, after: string | null, changes: DatabaseChange[] = [], more: Partial<SignalDifference> = {}): SignalDifference =>
  ({ status: !before ? 'added' : after ? 'changed' : 'removed', before, after, changes, level: changes[0]?.level ?? 'check', sure: true, receivers: [], moved: null, ...more })
const difference = (more: Partial<MessageDifference>): MessageDifference => ({ status: 'changed', before: head(), after: head(), changes: [], signals: [], level: 'check', sure: true, notes: [], senders: [], receivers: [], by_hand: false, alike: null, ...more })
const all = new Set(LEVELS)

const moved = difference({
  level: 'breaks',
  after: head({ id: 0x101 }),
  changes: [change('id', 0x100, 0x101, 'breaks'), change('comment', null, 'New', 'harmless')],
  signals: [
    signal('Yaw', 'YawRate', [change('name', 'Yaw', 'YawRate'), change('byte_order', 'little_endian', 'big_endian', 'breaks', 'The old file reads other bits.')], { sure: false }),
    signal('Speed', 'Speed', [change('maximum', 250, null, 'harmless')]),
    signal(null, 'State', [], { moved: 'Brake' }),
  ],
})

describe('differences of two files', () => {
  it('are lines with the words of the user', () => {
    expect(linesOf(moved, 0).map((x) => [x.signal, x.what, x.before, x.after])).toEqual([
      [null, 'ID', '0x100', '0x101'], [null, 'Comment', '–', 'New'],
      ['YawRate', 'Name', 'Yaw', 'YawRate'], ['YawRate', 'Byte order', 'Intel', 'Motorola'],
      ['Speed', 'Maximum', '250', '–'], ['State', 'Added signal', '–', 'State'],
    ])
    expect(linesOf(moved, 0).at(-1)!.note).toBe('It was in Brake.')
    expect(summary(moved)).toBe('ID, Comment, 3 signals')
  })

  it('can leave out what is not important', () => {
    const [left] = withLevels([moved], new Set(['breaks', 'check']))
    expect(left!.changes.map((c) => c.what)).toEqual(['id'])
    expect(left!.signals.map((s) => s.after)).toEqual(['YawRate', 'State'])
    const [checks] = withLevels([moved], new Set(['check']))
    expect(checks).toMatchObject({ level: 'check', changes: [], signals: [{ after: 'YawRate', changes: [{ what: 'name' }] }, { after: 'State' }] })
    const sender = difference({ level: 'harmless', changes: [change('senders', 'A', 'B', 'harmless')] })
    expect(withLevels([sender], new Set(['breaks', 'check']))).toEqual([])
    expect(withLevels([difference({ status: 'added', before: null })], new Set(['check']))).toHaveLength(1)
  })

  it('have the most important ones first', () => {
    const harmless = difference({ level: 'harmless', changes: [change('comment', 'A', 'B', 'harmless')] }), added = difference({ status: 'added', before: null })
    expect(withLevels([harmless, added, moved], all).map((d) => d.level)).toEqual(['breaks', 'check', 'harmless'])
  })

  it('can be saved as a table', () => {
    const rows = differencesTable([{ ...moved, alike: 0.816 }, difference({ status: 'removed', after: null, level: 'breaks', notes: ['Its ID now belongs to Door.'] })], 0, [], (r) => ({ by: r.d?.status === 'removed' ? 'Ann' : null, comments: null }))
    expect(rows[1]).toEqual(['0x101', 'Motion', 'Changed', 'Breaks decoding', null, 'ID', '0x100', '0x101', null, '82%', null, null])
    expect(rows[4]).toEqual(['0x101', 'Motion', 'Probably renamed', 'Breaks decoding', 'YawRate', 'Byte order', 'Intel', 'Motorola', 'The old file reads other bits.', '82%', null, null])
    expect(rows.at(-1)).toEqual(['0x100', 'Motion', 'Removed', 'Breaks decoding', null, 'Removed message', 'Motion', '–', 'Its ID now belongs to Door.', null, 'Ann', null])
    expect(new Set(rows.map((r) => r.length))).toEqual(new Set([12]))
  })
})

describe('repeated changes', () => {
  const sender = change('senders', 'ESP', 'ESP2', 'harmless')
  const many = (n: number, make: (i: number) => Partial<MessageDifference>) => Array.from({ length: n }, (_, i) => difference({ before: head({ number: i }), after: head({ number: i, name: `M${i}` }), ...make(i) }))

  it('are one row, and messages with nothing else are not listed', () => {
    const list = many(6, (i) => ({ changes: i ? [sender] : [sender, change('cycle_ms', 10, 20)] }))
    const { repeated, rest } = combine(list)
    expect(repeated.map((x) => [repeatedText(x), x.messages, x.members.length, x.level])).toEqual([['Sender: ESP → ESP2', 6, 6, 'harmless']])
    expect(rest).toEqual([{ ...list[0], changes: [change('cycle_ms', 10, 20)] }]) // only what is its own
  })

  it('need enough messages, and say nothing about places', () => {
    expect(combine(many(4, () => ({ changes: [sender] })))).toMatchObject({ repeated: [], rest: { length: 4 } })
    expect(combine(many(9, () => ({ signals: [signal('A', 'A', [change('start', 0, 8, 'breaks')])] }))).rest).toHaveLength(9)
  })

  it('find a new prefix of many names', () => {
    const { repeated, rest } = combine(many(5, (i) => ({ signals: ['Speed', 'State'].map((x) => signal(`ESP_${x}${i}`, `ESP2_${x}${i}`, [change('name', `ESP_${x}${i}`, `ESP2_${x}${i}`)])) })))
    expect(repeated).toMatchObject([{ messages: 5, before: 'ESP', after: 'ESP2', ofSignals: true, members: { length: 10 } }])
    expect(rest).toEqual([])
    expect(replaced('Speed', 'X1_Speed')).toEqual(['', 'X1_'])
    expect(replaced('WheelSpeedFL', 'WheelSpdFL')).toEqual(['Speed', 'Spd'])
    expect(replaced('Yaw', 'Speed')).toEqual(['Yaw', 'Speed'])
    expect(replaced('AA', 'AAA')[1].length).toBeGreaterThan(0)
  })

  it('leave out what is not sure, new or gone', () => {
    const list = [...many(5, () => ({ changes: [sender] })), ...many(2, () => ({ sure: false, changes: [sender] })), ...many(1, () => ({ changes: [sender], signals: [signal('A', null)] }))]
    expect(combine(list).repeated[0]!.messages).toBe(6)
    expect(combine(list).rest).toEqual([...list.slice(5, 7), { ...list[7], changes: [] }])
  })
})

it('says which file fits to a recording', () => {
  const side = (signs: number) => ({ identifiers: 1, frames: 1, signs })
  expect(verdict({ fits: 'after', before: side(0), after: side(3) }, ['a.dbc', 'b.dbc'])).toBe('b.dbc fits better.')
  expect(verdict({ fits: null, before: side(2), after: side(3) }, ['a', 'b'])).toContain('not clear')
  expect(verdict({ fits: null, before: side(0), after: side(0) }, ['a', 'b'])).toContain('equally well')
})

it('shows IDs as the trace does', () => {
  expect(messageId(0, head({ extended: true }))).toBe('0x00000100')
  expect(messageId(1, head({ id: 0x2d }))).toBe('0x2D')
  expect(messageId(2, head({ id: (23 << 9) | (3 << 7) | 1 }))).toBe('23 A+B [1]')
  expect(messageId(0, head({ id: 0xa01, containers: ['Frame'] }))).toBe('0xA01')
  expect(messageId(0, head({ id: null, containers: ['Frame'] }))).toBe('–')
})

it('keeps all digits of a number', () => {
  expect(valueText('factor', 0.123456789012)).toBe('0.123456789012')
  expect(valueText('fd', false)).toBe('No')
})

it('finds the bus that belongs to the one of the other file', () => {
  const file = (id: string, ...clusters: [string, number][]) => ({ id, filename: id, message_count: 1, clusters: clusters.map(([name, bus]) => ({ name, bus, messages: 1 })) }) as unknown as Database
  const old = file('old', ['Body', 0], ['Motor', 0], ['Doors', 1]), next = file('new', ['Doors', 1], ['Chassis', 0], ['Motor', 0]), dbc = file('dbc')
  const [body, motor, doors] = busesOf([old])
  expect(partner(next, motor!)).toMatchObject({ id: 'new', cluster: 'Motor' })
  expect(partner(next, body!)).toMatchObject({ cluster: 'Chassis' })
  expect(partner(dbc, body!)).toMatchObject({ id: 'dbc', cluster: '' })
  expect(partner(dbc, doors!)).toBeNull()
  expect(partner(old, body!)).toMatchObject({ cluster: 'Motor' }) // another bus of the same file
  expect(partner(old, null)).toMatchObject({ cluster: 'Body' })
})

describe('the overview and the list', () => {
  const many = Array.from({ length: 6 }, (_, i) => difference({
    before: head({ number: i, name: `M${i}` }), after: head({ number: i, name: `M${i}` }), level: i ? 'harmless' : 'breaks',
    changes: [change('senders', 'ESP', 'ESP2', 'harmless'), ...(i ? [] : [change('id', 1, 2, 'breaks')])],
  }))

  it('count a message for each kind of change that it has', () => {
    expect(countLevels(many)).toEqual({ breaks: 1, check: 0, harmless: 6 })
  })

  it('have the most important first, and a repeated change once', () => {
    expect(listRows(many, true).map((r) => [r.level, r.group ? r.group.messages : keyOf(r.d)])).toEqual([['breaks', 'M0/0'], ['harmless', 6]])
    expect(listRows(many, false)).toHaveLength(6)
    expect(new Set(listRows(many, false).map((r) => r.key)).size).toBe(6)
  })

  it('know which signals belong together', () => {
    expect(partnerNames(moved).get('YawRate')).toBe('Yaw')
    expect(partnerNames(moved).has('State')).toBe(false)
  })
})

it('draws gaps where a value is missing, and a dot for one alone', () => {
  const path = (values: (number | null)[]) => linePath(values, (i) => i, (v) => v)
  expect(path([1, 2, null, 3, null])).toBe('M0.0 1.0L1.0 2.0M3.0 3.0h0')
  expect(path([null])).toBe('')
})

it('does not round a share to nothing or to everything', () => {
  expect([0.0001, 0.316, 0.999, 1].map(percent)).toEqual(['Less than 1%', '32%', 'More than 99%', '100%'])
})

it('finds what two files have in common', () => {
  const file = (id: string, ...buses: number[]): Database => ({ id, filename: id, message_count: 1, has_j1939: false, created_at: '', clusters: buses.map((bus) => ({ name: `B${bus}`, bus, messages: 1 })) })
  expect(commonBus(file('a', 1, 0), file('b'))).toMatchObject({ first: { cluster: 'B0' }, second: { id: 'b' }, overview: false })
  expect(commonBus(file('a', 1, 0), file('b', 0, 1))?.overview).toBe(true)
  expect(commonBus(file('a', 1), file('b'))).toBeNull()
})

describe('one node', () => {
  const list = [
    difference({ senders: ['ESP'], receivers: ['ADAS', 'GPS'], level: 'breaks', signals: [
      signal('Speed', 'Speed', [change('factor', 1, 2, 'breaks')], { receivers: ['ADAS'] }), signal('Gear', 'Gear', [change('comment', 'a', 'b', 'harmless')], { receivers: ['GPS'] })] }),
    difference({ after: head({ name: 'Lane', number: 1 }), senders: ['CAMERA'], receivers: ['ADAS', 'GPS'], signals: [signal('Offset', 'Offset', [change('unit', 'm', 'cm')], { receivers: ['ADAS'] })] }),
    difference({ status: 'removed', after: null, before: head({ name: 'Old', number: 2 }), senders: ['GPS'], receivers: ['ESP'], level: 'breaks' }),
  ]
  const see = (name: string, role: 'any' | 'sends' | 'receives' = 'any') => ofNode(list, { name, role })

  it('sees all of what it sends, and of the rest only the signals that it receives', () => {
    expect(see('ESP').map((d) => d.signals.length)).toEqual([2, 0])
    expect(see('ESP', 'sends')).toEqual([list[0]])
    const [status, old, ...more] = see('GPS')
    expect(more).toEqual([]) // it receives Lane, but not the signal that has changed
    expect(status).toMatchObject({ level: 'harmless', signals: [{ after: 'Gear' }] })
    expect(old).toBe(list[2])
    expect(see('GPS', 'receives')).toHaveLength(1)
    expect(see('Nobody')).toEqual([])
    expect(ofNode(list, null)).toBe(list)
  })

  it('has the same number in the list of all nodes', () => {
    const counts = perNode(list)
    for (const name of ['ESP', 'ADAS', 'GPS', 'CAMERA']) expect(counts.get(name)).toBe(see(name).length)
  })

  it('is found in one file too', () => {
    const row = { ...head(), length: 8, cycle_ms: null, senders: 'ESP, ESP2', receivers: ['GPS'], signals: [] }
    expect(hasNode(row, { name: 'ESP2', role: 'sends' })).toBe(true)
    expect(hasNode(row, { name: 'ESP', role: 'receives' })).toBe(false)
    expect(hasNode(row, { name: 'GPS', role: 'any' })).toBe(true)
    expect([...nodesOf([row, { ...row, senders: '' }])]).toEqual([['ESP', 1], ['ESP2', 1], ['GPS', 2]])
    expect(messagesOf([{ name: 'ESP', before: null, sure: true, messages: 5, senders: 3, receivers: 2 }], { name: 'ESP', role: 'sends' })).toBe(3)
  })

  it('is found by its old name too', () => {
    const count = { messages: 1, senders: 1, receivers: 0 }
    const nodes = [{ name: 'GNSS', before: 'GPS', sure: true, ...count }, { name: 'Door', before: 'TSG', sure: false, ...count }, { name: 'ESP', before: null, sure: true, ...count }]
    expect(currentNode(nodes, { name: 'GPS', role: 'sends' })).toEqual({ name: 'GNSS', role: 'sends' })
    for (const name of ['GNSS', 'ESP', 'Nobody']) expect(currentNode(nodes, { name, role: 'any' })).toEqual({ name, role: 'any' })
    expect(currentNode(nodes, null)).toBeNull()
    expect(nodes.map((x) => nodeText(nodes, x.name))).toEqual(['GNSS (was GPS)', 'Door (probably was TSG)', 'ESP'])
  })
})

it('keeps the same message of the old and of the new file apart', () => {
  const keys = [difference({}), difference({ status: 'removed', after: null })].map(keyOf)
  expect(new Set(keys).size).toBe(2)
})
