import { describe, expect, it } from 'vitest'
import type { BusChannel, BusHealth, BusMessage, BusPdu, ControllerState, Faults, Group } from '../../api/types'
import { checksOf, findingsOf, gapCount, guessRate, highest, isShortened, lengthText, loadOf, type Finding, markAt, marksOf, matches, messagesOf, rateText, resetBus, setLimit, signalOf, timingText, useBus } from './bus'
import { csvText, findingsTable, messagesTable } from './busTable'
import fixture from './findings.fixture.json'
import { sortBy } from './sorting'

const MS = 1e6
const none: Faults = { frames: 0, count: 0, list: [] }
const once = (start_ns: number, count = 1): Faults => ({ frames: count, count: 1, list: [{ start_ns, end_ns: start_ns + 1, count }] })
const errors = (start_ns: number, count: number, types: [string, number][] = [], ids: [number, number, string?][] = []): BusChannel['errors'] => ({
  frames: count, count: 1,
  list: [{ start_ns, end_ns: start_ns, count, types: types.map(([type, n]) => ({ type, count: n })), ids: ids.map(([can_id, n, name]) => ({ can_id, extended: false, count: n, name: name ?? null })) }],
})
const channel = (c: Partial<BusChannel>): BusChannel =>
  ({ channel: 1, frames: 1, timing: { nominal: null, data: null, other_frames: 0 }, measured: 0, busy_ns: null, slow_bits: [0], fast_bits: null, silence_count: 0, silences: [], errors: { ...none, list: [] }, states: { count: 0, list: [] }, never_sent: null, ...c })
const message = (m: Partial<BusMessage>): BusMessage =>
  ({ channel: 1, can_id: 0x100, extended: false, name: null, count: 100, first_ns: 0, last_ns: 9e9, cycle_ns: 10 * MS, jitter_ns: 0, lengths: [], expected: null, shortest_ns: 1, longest: null, gap_counts: [0, 0, 0], gaps: [], starts_late: false, stops_early: false, counters: [], checksums: [], dead_counters: [], unknown_counters: [], unknown_checksums: [], bad_formulas: [], misfits: [], invalid: [], ...m })
const bus = (channels: BusChannel[], messages: BusMessage[] = [], pdus: BusPdu[] = []): BusHealth => ({ status: 'ready', duration_ns: 10e9, window_ns: 1e9, limits: [1, 2, 10], channels, messages, pdus })

it('lists what is unusual in the order of time', () => {
  const list = findingsOf(bus(
    [channel({ silences: [{ start_ns: 5e9, end_ns: 6e9 }], errors: errors(2e9, 1) })],
    [
      message({ name: 'Engine', gaps: [{ start_ns: 1e9, end_ns: 1e9 + 20 * MS, missing: 1 }, { start_ns: 3e9, end_ns: 3e9 + 140 * MS, missing: 13 }] }),
      message({ can_id: 0x200, stops_early: true, last_ns: 4e9 }),
      message({ can_id: 0x300, starts_late: true, first_ns: 2e9 }),
      message({ can_id: 0x400, cycle_ns: null }),
    ],
  ), 2)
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

it('names the type and the message of error frames', () => {
  const text = (...x: Parameters<typeof errors>) => findingsOf(bus([channel({ errors: errors(...x) })]), 2)[0]!.text
  expect(text(0, 21, [['Stuff error', 15], ['ACK error', 6]], [[0x200, 21, 'EEC1']])).toBe('21 error frames: 15 × Stuff error, 6 × ACK error, ID 0x200 EEC1')
  expect(text(0, 5, [['ACK error', 5]], [[0x200, 3], [0x100, 2]])).toBe('5 error frames: ACK error, 3 × ID 0x200')
  expect(text(0, 1)).toBe('1 error frame')
})

it('names the state of the controller, and only the code when it is not known', () => {
  const text = (s: Partial<ControllerState>) => {
    const state: ControllerState = { start_ns: 0, end_ns: 1, state: 'unknown', count: 1, tx_errors: null, rx_errors: null, code: null, chip_state: null, ...s }
    return findingsOf(bus([channel({ states: { count: 1, list: [state] } })]), 2)[0]!.text
  }
  expect(text({ state: 'bus_off' })).toBe('Bus off')
  expect(text({ state: 'passive', tx_errors: 132, rx_errors: 0 })).toBe('Error passive, TxErr 132, RxErr 0')
  expect(text({ state: 'passive', tx_errors: 132, rx_errors: 0, code: 103, chip_state: 2 })).toBe('Error passive, TxErr 132, RxErr 0, driver code 103, state 2')
  expect(text({ tx_errors: 0, rx_errors: 0, code: 104, count: 2 })).toBe('Unknown state: driver code 104, TxErr 0, RxErr 0, 2 times')
  expect(text({ tx_errors: 0, rx_errors: 0, code: 0 })).toBe('Unknown state: driver code 0, TxErr 0, RxErr 0')
})

it('lists wrong counters, checksums and values', () => {
  const at = (start_ns: number) => ({ start_ns, end_ns: start_ns + 1 })
  const signal = { unit: 'deg', min: -780, max: 780, frames: 1, always: false, count: 1 }
  const list = findingsOf(bus([], [message({
    cycle_ns: null, dead_counters: ['Alive2'],
    counters: [{ signal: 'Alive1', byte: 1, bit: 0, length: 4, low: 0, high: 14, per: null, unchecked: 0, stuck: once(1, 5), jumps: once(2), lost: none, gaps: none }],
    checksums: [
      { signal: 'HeadCRC', byte: 0, size: 2, name: 'CRC-16 0x1021', formula: null, given: false, from_file: false, values: {}, first: null, last: null, checked: 100, per: null, unchecked: 0, wrong: once(3) },
      { signal: 'BatteryCRC', byte: 16, size: 2, name: 'CRC-16 0x1021', formula: null, given: false, from_file: false, values: {}, first: null, last: null, checked: 100, per: null, unchecked: 0, wrong: once(3, 2) },
    ],
    invalid: [
      { ...signal, signal: 'Angle', list: [{ ...at(4), value: 900.0000000001, reason: 'range', text: null }] },
      { ...signal, signal: 'State', list: [{ ...at(5), value: 3, reason: 'named', text: 'Invalid' }] },
      { ...signal, signal: 'Speed', list: [{ ...at(6), value: 1, reason: 'not available', text: null }, { ...at(7), value: 1, reason: 'error', text: null }] },
      { ...signal, signal: 'Unused', always: true, count: 1, list: [] },
    ],
  })]), 2)
  expect(list.map((f) => [f.kind, f.text])).toEqual([
    ['counter', 'Alive2 never changes'],
    ['invalid', 'Never valid: Unused'],
    ['counter', 'Alive1 stands still in 5 frames'],
    ['counter', 'Alive1 jumps'],
    ['checksum', 'HeadCRC is wrong in 1 frame'],
    ['checksum', 'BatteryCRC is wrong in 2 frames'],
    ['invalid', 'Angle is 900 deg, allowed -780 to 780 deg'],
    ['invalid', 'State is "Invalid"'],
    ['invalid', 'Speed is not available'],
    ['invalid', 'Speed reports an error'],
  ])
  expect(isShortened(bus([], [message({ invalid: [{ ...signal, signal: 'Unused', always: true, list: [] }] })]), 2)).toBe(false)
  expect(isShortened(bus([], [message({ checksums: [{ signal: 'CRC', byte: 0, size: 1, name: '', formula: null, given: false, from_file: false, values: {}, first: null, last: null, checked: 100, per: null, unchecked: 0, wrong: { ...none, count: 1 } }] })]), 2)).toBe(true)
})

it('says when the list is shortened', () => {
  const one = bus([channel({})], [message({ gap_counts: [5, 1, 0], gaps: [{ start_ns: 0, end_ns: 1, missing: 2 }] })])
  expect(isShortened(one, 2)).toBe(false)
  expect(isShortened(one, 1)).toBe(true)
  expect(isShortened(bus([channel({ errors: { frames: 3, count: 3, list: [] } })]), 2)).toBe(true)
})

it('reports gaps from the chosen number of missing frames', () => {
  const m = message({ gap_counts: [2, 1, 0], gaps: [{ start_ns: 0, end_ns: 1, missing: 1 }, { start_ns: 5, end_ns: 9, missing: 3 }] })
  const texts = (limit: number) => findingsOf(bus([], [m]), limit).map((f) => f.text)
  expect(texts(1)).toEqual(['1 frame missing, sent every 10 ms', '3 frames missing, sent every 10 ms'])
  expect(texts(2)).toEqual(['3 frames missing, sent every 10 ms'])
  expect(texts(10)).toEqual([])
  expect([1, 2, 10].map((n) => gapCount(m, bus([]), n))).toEqual([2, 1, 0])
  setLimit(10)
  resetBus() // another file
  expect(useBus.getState().limit).toBe(10)
})

it('says where the bit rate and the lengths are from', () => {
  expect([500, 83.333, 1000, 2000, 6666.67].map(rateText)).toEqual(['500 kbit/s', '83.3 kbit/s', '1 Mbit/s', '2 Mbit/s', '6.67 Mbit/s'])
  expect(timingText({ rate: 500, sample_point: 70, clock_mhz: 80, prescaler: 2, quanta: 80 })).toBe('From the log. Clock 80 MHz, prescaler 2, 80 time quanta per bit, sample point 70%')
  expect(timingText({ rate: 500, sample_point: null, clock_mhz: null, prescaler: null, quanta: null })).toMatch(/^Calculated/)
  expect(lengthText([channel({ frames: 2, measured: 2 })])).toBe('The logger has measured the length of every frame.')
  expect(lengthText([channel({ frames: 2, measured: 2 }), channel({ frames: 3 })])).toMatch(/2 of 5 frames/)
  expect(lengthText([channel({ frames: 3 })])).toMatch(/estimated/)
})

it('computes the bus load', () => {
  const times = { window_ns: 1e9, duration_ns: 2.1e9 }
  // 100,000 bits at 500 kbit/s are 200 ms. The last 0.1 s is too short for a peak.
  expect(loadOf(channel({ slow_bits: [100_000, 250_000, 50_000] }), times, 500, 2000)).toEqual({ percent: [20, 50], peak: 50, peakAt: 1, average: expect.closeTo(38.1, 1) })
  // A longer one is drawn, but a few frames more or less must not make it the peak.
  expect(loadOf(channel({ slow_bits: [100_000, 99_000] }), { window_ns: 1e9, duration_ns: 1.9e9 }, 500, 2000)).toMatchObject({ percent: [20, 22], peak: 20, peakAt: 0 })
  expect(loadOf(channel({ slow_bits: [100_000], fast_bits: [400_000] }), { window_ns: 1e9, duration_ns: 1e9 }, 500, 2000).percent).toEqual([40])
  // 100 ms were measured, and the bits are those of the other frames.
  expect(loadOf(channel({ busy_ns: [100e6], slow_bits: [100_000] }), { window_ns: 1e9, duration_ns: 1e9 }, 500, 2000).percent[0]).toBeCloseTo(30)
  expect(guessRate(channel({ slow_bits: Array(10).fill(600_000) }), bus([]), 2000)).toBe(1000)
  expect(guessRate(channel({ slow_bits: Array(10).fill(100_000) }), bus([]), 2000)).toBe(500)
})

it('keeps every peak when it draws fewer points', () => {
  expect(highest([1, 9, 2, 3, 4], 3)).toEqual([9, 3, 4])
  expect(highest([1, 2], 3)).toEqual([1, 2])
})

it('lists every counter and checksum, also the right ones', () => {
  const place = { byte: 0, bit: 0, length: 4, low: 0, high: 14, per: null, unchecked: 0 }
  const list = checksOf(bus([], [message({
    name: 'Lane',
    counters: [{ signal: 'A_AliveCtr', ...place, stuck: none, jumps: none, lost: none, gaps: none }, { signal: 'B_AliveCtr', ...place, stuck: once(5e9, 3), jumps: once(2e9), lost: none, gaps: none }],
    dead_counters: ['C_AliveCtr'],
    unknown_counters: [{ signal: 'D_AliveCtr', reason: 'few' }],
    checksums: [{ signal: 'A_CRC', byte: 0, size: 1, name: 'CRC-8 0x1D', formula: null, given: false, from_file: false, values: {}, first: null, last: null, checked: 100, per: 'Page', unchecked: 2, wrong: none }, { signal: 'B_CRC', byte: 1, size: 1, name: 'Mine', formula: 'sum(data)', given: true, from_file: false, values: { DataID: '1' }, first: null, last: 6, checked: 9, per: null, unchecked: 0, wrong: once(1e9, 9) }],
    bad_formulas: [{ signal: 'C_CRC', reason: 'There is no byte 9.', from_file: false }],
  })]))
  expect(list.find((c) => c.signal === 'B_CRC')!.checksum).toMatchObject({ channel: 1, can_id: 0x100, message: 'Lane', formula: 'sum(data)', given: true, from_file: false, algorithm: 'Mine', values: { DataID: '1' }, last: 6 })
  expect(list.map((c) => [c.signal, c.how, c.result, c.first?.start_ns])).toEqual([
    ['B_AliveCtr', '0 to 14', 'Wrong in 4 frames', 2e9],
    ['C_AliveCtr', '', 'Never changes', 0],
    ['B_CRC', 'Mine', 'Wrong in all 9 frames: check the algorithm and its Data ID', 1e9],
    ['D_AliveCtr', '', 'Cannot be checked: there are too few frames with it', undefined],
    ['C_CRC', 'Own choice', 'Cannot be checked: There is no byte 9.', undefined],
    ['A_AliveCtr', '0 to 14', 'OK', undefined],
    ['A_CRC', 'CRC-8 0x1D, per Page', 'OK, not checked for 2 values of Page', undefined],
  ])
})

it('reports a counter that is only wrong where frames are missing', () => {
  const place = { byte: 0, bit: 0, length: 8, low: 0, high: 255, per: null, unchecked: 0, stuck: none, jumps: none }
  const lossy = { frames: 2, count: 2, list: [...once(7e9).list, ...once(8e9).list] }
  const data = bus([], [message({ name: 'VFC_ObjectHdr', counters: [{ signal: 'A_AliveCtr', ...place, lost: lossy, gaps: none }, { signal: 'B_AliveCtr', ...place, lost: none, gaps: once(3e9) }] })])
  // Also when only longer gaps in time are listed.
  expect(findingsOf(data, 10).map((f) => [f.start_ns, f.text])).toEqual([
    [3e9, 'B_AliveCtr continues with another value after a gap in time'],
    [7e9, 'A_AliveCtr skips a value: frames were lost'],
    [8e9, 'A_AliveCtr skips a value: frames were lost'],
  ])
  expect(checksOf(data).map((c) => [c.state, c.result])).toEqual([['lost', 'Frames lost at 2 places'], ['lost', 'Another value after a gap at 1 place']])
})

it('lists the PDUs in containers with their own faults', () => {
  const data = fixture.bus as unknown as BusHealth
  const found = findingsOf(data, 2).filter((f) => f.pdu)
  expect(found.map((f) => [f.id, f.name, f.kind, f.text])).toEqual([
    ['0x300, 0x301', 'SeatPdu', 'dbc', 'SeatCRC is not calculated as specified in the ARXML file: E2E P01 with DataID 0x0123'],
    ['0x300', 'MotorPdu', 'checksum', 'MotorCheck is wrong in 3 frames'],
    ['0x300', 'MotorPdu', 'counter', 'MotorSequence skips a value: PDUs were lost'],
  ])
  expect(found[0]!.messages).toHaveLength(2) // the trace shows both containers

  const checks = checksOf(data).filter((c) => c.pdu)
  expect(checks.map((c) => [c.message, c.signal, c.how, c.result])).toEqual([
    ['MotorPdu', 'MotorCheck', 'E2E P01 (ARXML)', 'Wrong in 3 frames'],
    ['MotorPdu', 'MotorSequence', '0 to 14', 'PDUs lost at 1 place'],
    ['SeatPdu', 'SeatCRC', 'CRC-8 0x1D', 'OK. The ARXML file specifies E2E P01 with DataID 0x0123, which does not fit'],
  ])
  expect(checks[0]!.checksum).toMatchObject({ pdu: true, can_id: 0x300, message: 'MotorPdu', from_file: true, given: false, values: { DataID: '0x0A17' } })

  // The container in which a PDU is has its own row, without the findings of the PDU.
  const rows = messagesOf(data, findingsOf(data, 2)).filter((r) => r.id.startsWith('0x300'))
  expect(rows.map((r) => [r.name, r.findings, r.pdu?.count])).toEqual([['Diagnostics', 1, undefined], ['MotorPdu', 2, 1999], ['SeatPdu', 1, 400]])
  expect(messagesTable(rows, data, { limit: 2 })[2]!.slice(1, 8)).toEqual(['0x300', 'MotorPdu', 2, 1999, 10, null, null])

  const groups = [{ kind: 'decoded', name: 'MotorPdu', source: 'CAN 1 container', sample_count: 5, signals: [{ id: 'x', name: 'MotorCheck', kind: 'numeric' }] }] as unknown as Group[]
  expect(signalOf(1, 'MotorPdu', 'MotorCheck', groups, true)?.signal.id).toBe('x')
  expect(signalOf(1, 'MotorPdu', 'MotorCheck', groups)).toBeNull()
})

it('finds the signal of a finding in the list, to draw it', () => {
  const group = (name: string, source: string, signals: string[], more: Partial<Group> = {}) =>
    ({ name, source, kind: 'decoded', sample_count: 5, signals: signals.map((x) => ({ id: `${name}/${source}/${x}`, name: x, kind: 'numeric' })), ...more }) as Group
  const groups = [group('Lane', 'CAN 1', ['AliveCtr']), group('Lane', 'CAN 2', ['Speed']), group('Lane', 'CAN 2', ['AliveCtr']), group('Never', 'CAN 1', ['CRC'], { sample_count: 0 })]
  expect(signalOf(2, 'Lane', 'AliveCtr', groups)?.signal.id).toBe('Lane/CAN 2/AliveCtr')
  expect(signalOf(3, 'Lane', 'AliveCtr', groups)).toBeNull()
  expect(signalOf(1, 'Never', 'CRC', groups)).toBeNull()
  const list = findingsOf(bus([], [message({ name: 'Lane', dead_counters: ['AliveCtr'], stops_early: true })]), 2)
  expect(list.map((f) => f.signal)).toEqual(['AliveCtr', undefined])
})

describe('compared with the DBC', () => {
  const says = (e: Partial<NonNullable<BusMessage['expected']>>) => ({ cycle_ns: null, fast_ns: null, fixed: false, length: 8, ...e })
  const texts = (m: Partial<BusMessage>, c: Partial<BusChannel> = {}) => findingsOf(bus([channel(c)], [message({ name: 'A', ...m })]), 2).map((f) => f.text)

  it('finds another cycle time', () => {
    expect(texts({ expected: says({ cycle_ns: 50 * MS, fixed: true }) })).toEqual(['Sent every 10 ms, the database specifies 50 ms'])
    expect(texts({ expected: says({ cycle_ns: 10.5 * MS }) })).toEqual([])
    expect(texts({ expected: says({ cycle_ns: 50 * MS, fast_ns: 10 * MS }) })).toEqual([]) // allowed while it is active
  })

  it('finds a message without its cycle, if it had the time for some', () => {
    const slow = (cycle_ns: number, fixed = true) => ({ cycle_ns: null, expected: says({ cycle_ns, fixed }) })
    expect(texts(slow(100 * MS))).toEqual(['Not sent in a fixed cycle, the database specifies every 100 ms'])
    expect(texts(slow(100 * MS, false))).toEqual([]) // sent with an event
    expect(texts(slow(2e9))).toEqual([]) // 10 s are only five cycles
    expect(texts(slow(500 * MS), { silences: [{ start_ns: 1e9, end_ns: 9e9 }] })).toEqual(['No frames from any message'])
  })

  it('finds frames of another length', () => {
    const lengths = [{ bytes: 6, count: 3, first_ns: 2e9 }, { bytes: 8, count: 97, first_ns: 0 }]
    const [found] = findingsOf(bus([], [message({ name: 'A', lengths, expected: says({}) })]), 2)
    expect(found).toMatchObject({ start_ns: 2e9, kind: 'dbc', text: '6 bytes in 3 frames, the database specifies 8', messages: ['1-100'] })
    expect(texts({ lengths: [{ bytes: 32, count: 9, first_ns: 0 }], expected: says({ length: 27 }) })).toEqual([]) // filled up in CAN FD
    expect(texts({ lengths, expected: says({ length: null }) })).toEqual([])
  })

  it('names what is only in the DBC, and only in the recording', () => {
    const never = (name: string, fixed = true) => ({ can_id: 0x600, extended: false, name, cycle_ns: 500 * MS, fast_ns: null, fixed })
    const data = bus([channel({ never_sent: [never('Climate'), never('Rare', false)] })], [message({ name: null }), message({ can_id: 0x3a1, name: null, first_ns: 1e9 }), message({ name: 'A' })])
    const list = findingsOf(data, 2)
    expect(list.map((f) => [f.text, f.messages])).toEqual([['Never sent: Climate (every 500 ms)', []], ['Not in the database: 0x100, 0x3A1', ['1-100', '1-3A1']]])
    const many = findingsOf(bus([channel({ never_sent: [] })], Array.from({ length: 9 }, (_, i) => message({ can_id: i, name: null }))), 2)
    expect(many[0]!.text).toBe('Not in the database: 0x000, 0x001, 0x002, 0x003, 0x004 and 4 more')
    // Without a DBC there is nothing to compare with.
    expect(findingsOf(bus([channel({})], [message({ name: null })]), 2)).toEqual([])
    // The list of messages has all of them.
    expect(messagesOf(data, list).map((r) => [r.name, r.m?.count ?? 'never'])).toEqual([[null, 100], [null, 100], ['A', 100], ['Climate', 'never'], ['Rare', 'never']])
  })
})

it('finds as much as the automatic checks of the server', () => {
  const count = (limit: number) => {
    const found: Record<string, number> = {}
    for (const { kind } of findingsOf(fixture.bus as unknown as BusHealth, limit)) found[kind] = (found[kind] ?? 0) + 1
    return found
  }
  expect(Object.keys(fixture.counts)).toEqual(fixture.bus.limits.map(String))
  for (const [limit, counts] of Object.entries(fixture.counts)) expect(count(Number(limit))).toEqual(counts)
})

it('counts the findings of each message', () => {
  const data = bus([], [message({ name: 'A', stops_early: true, dead_counters: ['X'] }), message({ channel: 2, name: 'A' })])
  expect(messagesOf(data, findingsOf(data, 2)).map((r) => r.findings)).toEqual([2, 0])
})

it('sorts rows, and those without a value are last', () => {
  const rows = [{ x: 2 }, { x: null }, { x: 10 }]
  expect(sortBy(rows, (r) => r.x, true).map((r) => r.x)).toEqual([10, 2, null])
  expect(sortBy(rows, (r) => r.x, false).map((r) => r.x)).toEqual([2, 10, null])
})

it('writes a list as a file for Excel', () => {
  const data = bus([], [message({ name: 'A', stops_early: true, last_ns: 4e9, expected: { cycle_ns: 10 * MS, fast_ns: null, fixed: true, length: 8 } })])
  const list = findingsOf(data, 2)
  expect(csvText(findingsTable(list)).split('\r\n')).toEqual([
    '\uFEFFStart (s),End (s),Duration (ms),Channel,ID,Message,Signal,Kind,Finding',
    '4.000000,10.000000,6000,1,0x100,A,,Timing,"No more frames until the end, sent every 10 ms"', '',
  ])
  expect(messagesTable(messagesOf(data, list), data, { limit: 2 })[1]).toEqual([1, '0x100', 'A', 1, 100, 10, 10, 0, 1e-6, null, 0])
  expect(csvText([['a "b"', null]])).toBe('\uFEFF"a ""b""",\r\n')
})

it('shows where in the recording the findings are', () => {
  const at = (start_ns: number, end_ns = start_ns) => ({ start_ns, end_ns, kind: 'timing' }) as Finding
  const marks = marksOf([at(0, 100), at(20, 60), at(40), at(90)], 100)
  expect(marks.map((m) => [m.from, m.to])).toEqual([[0.2, 0.6], [0.4, 0.4], [0.9, 0.9]]) // not the one about all of it
  expect(marksOf([at(1)], 0)).toEqual([])
  expect(markAt(marks, 0.3, 0.02)).toBe(0)
  expect(markAt(marks, 0.4, 0.02)).toBe(1) // the short one inside of the long one
  expect(markAt(marks, 0.89, 0.02)).toBe(2)
  expect(markAt(marks, 0.75, 0.02)).toBeNull()
})
