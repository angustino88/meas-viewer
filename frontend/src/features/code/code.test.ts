import { beforeEach, expect, it, vi } from 'vitest'
import type { AiState, Analysis, CodeChange, CodeLink, CodeVersion, LogicCheck, Rule, Setters, SetterState } from '../../api/types'
import { reportPage } from '../assistant/report'
import { batches, byProject, changeSays, guess, isAbout, howKnown, importCode, importRepository, namesOf, placeIn, withCode, left, linkOf, nameIn, ruleSays, signalsIn, versionsBefore, stopImport, usable, useImporting, whyNoCode, whyUnknown } from './code'

const { api } = vi.hoisted(() => ({ api: { beginCode: vi.fn(), sendCode: vi.fn(), loadCode: vi.fn(), finishCode: vi.fn() } }))
vi.mock('../../api/client', () => ({ api, ApiError: Error }))
beforeEach(() => { useImporting.setState({ now: null }); for (const f of Object.values(api)) f.mockReset() })

const file = (path: string, size = 10) => {
  const f = new File(['x'.repeat(Math.min(size, 10))], path.split('/').at(-1)!)
  return Object.defineProperties(f, { webkitRelativePath: { value: path }, size: { value: size } })
}

it('sends only source files, and no secrets', () => {
  const x = usable(['p/a.c', 'p/B.HPP', 'p/Makefile', 'p/.git/config.txt', 'p/a.o', 'p/logo.png', 'p/.env', 'p/cfg/secrets.json', 'p/secret_key.c'].map((p) => file(p)).concat(file('p/table.c', 3e6)))
  expect(x.files.map((f) => f.webkitRelativePath)).toEqual(['p/a.c', 'p/B.HPP', 'p/Makefile', 'p/secret_key.c'])
  expect([x.others, x.secret, x.large]).toEqual([3, 2, 1])
})

it('sends some files together', () => {
  expect(batches([]).length).toBe(0)
  expect(batches(Array.from({ length: 450 }, () => file('a.c'))).map((b) => b.length)).toEqual([200, 200, 50])
  expect(batches([file('a.c', 5e6), file('b.c', 2e6), file('c.c', 2e6), file('d.c', 1)]).map((b) => b.length)).toEqual([2, 2])
})

it('suggests the project and its version', () => {
  const of = (path: string) => guess([file(path)])
  expect(of('brake-ecu-2.4.1/a.c')).toEqual({ project: 'brake-ecu', version: '2.4.1' })
  expect(of('Brake_v3/a.c')).toEqual({ project: 'Brake', version: '3' })
  expect(of('brake/a.c')).toEqual({ project: 'brake', version: '' })
  expect(guess([new File([], 'assist-1.0.zip')])).toEqual({ project: 'assist', version: '1.0' })
})

it('imports all files, or says why not', async () => {
  api.beginCode.mockResolvedValue({ id: 'v' })
  api.finishCode.mockResolvedValue({ id: 'v' })
  const files = Array.from({ length: 201 }, (_, i) => file(`p/${i}.c`))
  expect(await importCode('w', files, { project: 'P', version: '1' })).toEqual({ id: 'v' })
  expect(api.sendCode.mock.calls.map((c) => c[1].length)).toEqual([200, 1])
  expect(api.sendCode.mock.calls[0]![1][0].path).toBe('p/0.c')
  expect(useImporting.getState().now).toMatchObject({ sent: 201, running: false, error: null })
  api.beginCode.mockRejectedValue(new Error('P 1 is there already.'))
  expect(await importCode('w', files, { project: 'P', version: '1' })).toBeNull()
  expect(useImporting.getState().now!.error).toBe('P 1 is there already.')
  api.beginCode.mockResolvedValue({ id: 'v' })
  api.sendCode.mockImplementation(async () => { stopImport(); throw new Error('stopped') })
  expect(await importCode('w', files, { project: 'P', version: '1' })).toBeNull()
  expect(useImporting.getState().now).toBeNull()
})

it('says when the assistant may not read code', () => {
  const ai = (more: object) => ({ available: true, source_code: 'server', uses: 'server', shared: { kind: 'server', host: 'ai.example.com', model: 'm' }, own: null, ...more }) as AiState
  expect(whyNoCode(ai({}))).toBe('')
  expect(whyNoCode(ai({ source_code: 'off' }))).toContain('administrator')
  expect(whyNoCode(ai({ uses: 'own' }))).toContain('a personal token')
  expect(whyNoCode(ai({ uses: 'team' }))).toContain('token of your team')
  expect(whyNoCode(ai({ uses: 'own', source_code: 'all' }))).toBe('')
  expect(whyNoCode(undefined)).toContain('needs an AI')
})

const check = (more: Partial<LogicCheck>): LogicCheck => ({ path: 'Aeb/Aeb.c', line: 14, end: 14, function: '', code: 'return AesState != SECRET;', formula: 'AES_Status != 2', state: 'false', why: '', signals: ['a'], values: [{ signal: 'a', name: 'AES_Status', value: '2 (Active)' }], at_ns: 58.2e9, ranges: [], ...more })

it('leaves the code out of a saved report', () => {
  const steps = [
    { id: 'E1', title: 'Read the code', why: '', detail: '', state: 'done', text: '14: return SECRET;', signals: [], ranges: [], sources: [], recordings: [], places: [{ path: 'Aeb/Aeb.c', line: 14, end: 20, function: '' }] },
    { id: 'E2', title: 'Check the logic', why: '', detail: '', state: 'done', text: '`SECRET`', signals: [], ranges: [], sources: [], recordings: [], places: [], logic: [check({})] },
  ]
  const x = {
    id: 'x', question: 'Why?', by: 'Ann', created_at: '2026-12-01T10:00:00Z', tags: [], where: '', outcome: 'open', cause: null, ruled_out: {}, code: { id: 'v', project: 'Assist', version: '1 <b>', hidden: '' }, steps,
    result: { summary: 'S', advice: [], offers: [], open: [], logic: [check({}), check({ state: 'unknown', formula: '', why: 'Inhibit_b', values: [] })], causes: [{ title: 'AES', why: '', likelihood: 'high', evidence: ['E2'], area: 'design', places: [{ path: 'Aeb/Aeb.c', line: 14 }] }] },
  } as unknown as Analysis
  const page = reportPage(x, { id: 'm', filename: 'a.blf', format: 'blf', start_time_ns: null, duration_ns: 1e9 }, [])
  expect(page).not.toContain('SECRET')
  for (const text of ['Assist 1 &lt;b&gt;', 'Works as designed</span> Aeb/Aeb.c:14', 'AES_Status != 2', 'AES_Status: 2 (Active)', 'The recording does not have Inhibit_b.', 'Places: Aeb/Aeb.c:14']) expect(page).toContain(text)
})

const setters = (states: SetterState[], more = 0): Setters => ({ name: 'Fcw_State', value: 'ACTIVE', at_ns: 65.1e9, more, places: states.map((state, i) => ({ path: 'Fcw/Fcw.c', line: 10 + i, end: 10 + i, function: 'Fcw_<Side>', code: 'Fcw_State = SECRET;', sets: 'SECRET', state, why: '', checks: state === 'out' ? [check({})] : [] })) })

it('says how many places are left', () => {
  expect(left(setters(['can', 'out', 'other']))).toBe('2 places can set it. Only one can have done it.')
  expect(left(setters(['unknown', 'out']))).toContain('Only one is left, but not all of its conditions')
  expect(left(setters(['can', 'unknown', 'unchecked']))).toContain('3 remain')
  expect(left(setters(['out']))).toMatch(/^1 place can set it. None of them matches/)
  expect(left(setters(['can'], 9))).toBe('10 places can set it. 9 of them were not checked, so this list is incomplete.')
})

it('shows all places in a saved report, without the code', () => {
  const x = {
    id: 'x', question: 'Which place?', by: 'Ann', created_at: '2026-12-01T10:00:00Z', tags: [], where: '', outcome: 'open', cause: null, ruled_out: {}, code: { id: 'v', project: 'Assist', version: '1', hidden: '' }, steps: [],
    result: { summary: 'S', advice: [], offers: [], open: [], logic: [], causes: [], setters: setters(['can', 'out', 'other']) },
  } as unknown as Analysis
  const page = reportPage(x, { id: 'm', filename: 'a.blf', format: 'blf', start_time_ns: null, duration_ns: 1e9 }, [])
  expect(page).not.toContain('SECRET')
  for (const text of ['Origin of the value', 'Fcw_State = ACTIVE', 'Can have set it', 'Ruled out', 'Another value', 'Fcw/Fcw.c:11', 'Fcw_&lt;Side&gt;', 'False: AES_Status != 2. AES_Status: 2 (Active)']) expect(page).toContain(text)
})

const rule = (more: Partial<Rule>): Rule => ({ state: 'differs', origin: 'requirement', seen: 'FCW_Status == 5', match: 'all', checks: [{ path: 'Fcw/Fcw.c', line: 10, end: 10, function: '', code: 'SECRET', formula: 'Radar_Fail == 1', why: '', signals: ['r'] }, { path: 'Fcw/Fcw.c', line: 11, end: 11, function: '', code: 'SECRET', formula: '', why: 'Inhibit_b', signals: [] }], delay_ns: 1e8, same_ns: 114e9, different_ns: 6e9, unknown_ns: 4e6, expected: 0, recorded: 1, short: 0, total: 1, differences: [{ start_ns: 60e9, end_ns: 66e9, kind: 'more', values: [{ signal: 'r', name: 'Radar_Fail', value: '1' }] }], ...more })

it('says what the comparison with the whole recording means', () => {
  expect(ruleSays(rule({}))).toBe('The recording does not follow the rule once, for 6.0 s in total.')
  expect(ruleSays(rule({ total: 3, same_ns: 1e9, unknown_ns: 2e9 }))).toBe('The recording does not follow the rule 3 times, for 6.0 s in total. That is most of the time, so a condition is probably missing. Unknown for 2.0 s, because required data was not recorded.')
  expect(ruleSays(rule({ state: 'fits' }))).toBe('The recording always follows the rule.')
  expect(ruleSays(rule({ state: 'untested' }))).toContain('does not allow a conclusion about the software')
  expect(ruleSays(rule({ state: 'unknown' }))).toContain('cannot be compared')
})

it('shows the comparison in a saved report, without the code', () => {
  const x = {
    id: 'x', question: 'Always?', by: 'Ann', created_at: '2026-12-01T10:00:00Z', tags: [], where: '', outcome: 'open', cause: null, ruled_out: {}, code: { id: 'v', project: 'Assist', version: '1', hidden: '' }, steps: [],
    result: { summary: 'S', advice: [], offers: [], open: [], logic: [], causes: [], rule: rule({}) },
  } as unknown as Analysis
  const page = reportPage(x, { id: 'm', filename: 'a.blf', format: 'blf', start_time_ns: null, duration_ns: 1e9 }, [])
  expect(page).not.toContain('SECRET')
  for (const text of ['Rule and recording', 'The requirement', 'and Inhibit_b, not recorded', 'FCW_Status == 5', 'Against the rule', 'Radar_Fail: 1', 'Fcw/Fcw.c:11']) expect(page).toContain(text)
})

it('knows which signal a variable is at a place', () => {
  const link = (more: Partial<CodeLink>): CodeLink => ({ id: null, name: 'Ttc', path: '', function: '', signal: 's', signal_name: 'S', group: '', how: 'code', place: 'Com.c:3', by: '', ...more })
  const everywhere = link({ signal_name: 'A' }), file = link({ path: 'Fcw.c', signal_name: 'B' }), inside = link({ path: 'Fcw.c', function: 'F', signal_name: 'C' })
  const all = [everywhere, file, inside]
  expect([['Fcw.c', 'F'], ['Fcw.c', 'G'], ['Aeb.c', 'F']].map(([path, f]) => linkOf(all, 'Ttc', path!, f!)?.signal_name)).toEqual(['C', 'B', 'A'])
  expect(linkOf(all, 'ttc', 'Fcw.c', 'F')).toBeUndefined()
  // What people say counts more, also when it is about more of the code.
  expect(linkOf([...all, link({ how: 'people', signal_name: 'D' })], 'Ttc', 'Fcw.c', 'F')?.signal_name).toBe('D')
  expect(['people', 'code', 'name'].map((how) => howKnown(link({ how: how as CodeLink['how'], by: 'Ann' })))).toEqual(['Confirmed by Ann', 'Defined in the code, at Com.c:3', 'The recording has a signal with this name'])
})

it('puts the version right before first', () => {
  const x = (version: string, project = 'A', day = '01') => ({ id: `${project}${version}`, home: { id: 'w', name: 'W' }, project, version, created_at: `2026-01-${day}T00:00:00Z` }) as CodeVersion
  const all = [x('2.10'), x('2.9', 'A', '05'), x('2.11'), x('1.0'), x('2.10', 'B')]
  expect(versionsBefore(all[0]!, all).map((o) => o.version)).toEqual(['2.9', '1.0', '2.11'])
  expect(versionsBefore(all[4]!, all)).toEqual([])
  const elsewhere = { ...x('2.8'), id: 'other', home: { id: 'v', name: 'V' } }
  expect(versionsBefore(elsewhere, [...all, elsewhere])).toEqual([])
  expect(byProject([...all, elsewhere]).map((g) => g.length)).toEqual([4, 1, 1])
  expect([nameIn(elsewhere, 'v'), nameIn(elsewhere, 'w')]).toEqual(['A 2.8', 'A 2.8, from V'])
  const words = [x('new', 'C', '02'), x('old', 'C', '01')]
  expect(versionsBefore(words[0]!, words).map((o) => o.version)).toEqual(['old'])
})

it('says what has changed', () => {
  const change = (more: Partial<CodeChange>): CodeChange => ({ kind: 'changed', what: 'function', name: 'Fcw_HasFault', path: 'Fcw.c', line: 8, old_path: 'Fcw.c', old_line: 7, value: '', old_value: '', added: 1, removed: 5, names: ['Sensors', 'RadarFailed'], ...more })
  expect(changeSays(change({}))).toBe('Function, +1 −5 lines · Fcw.c:8')
  expect(changeSays(change({ what: 'constant', value: '3', old_value: '2.7' }))).toBe('2.7 → 3 · Fcw.c:8')
  expect(changeSays(change({ kind: 'removed', path: '', line: 0, added: 0, removed: 1 }))).toBe('Function, −1 line · Fcw.c:7')
  expect(changeSays(change({ what: 'file', removed: 0 }))).toBe('Outside of functions, +1 line · Fcw.c:8')
  const link = { id: null, name: 'RadarFailed', path: '', function: '', signal: 's', signal_name: 'Radar_Fail', group: '', how: 'code', place: '', by: '' } as CodeLink
  expect(signalsIn(change({}), [link])).toEqual(['Radar_Fail'])
  expect(signalsIn(change({}), [{ ...link, signal: null }])).toEqual([])
  expect(signalsIn(change({ kind: 'removed', path: '' }), [{ ...link, path: 'Fcw.c' }])).toEqual(['Radar_Fail'])
  expect(['', 'radar', 'fcw.c hasfault', 'radar_fail', 'other'].map((t) => isAbout(change({}), ['Radar_Fail'], t))).toEqual([true, true, true, true, false])
})

it('says why a condition is not known', () => {
  expect(whyUnknown(check({}))).toBe('')
  expect(whyUnknown(check({ state: 'unclear' }))).toContain('before or after')
  expect(whyUnknown(check({ state: 'unknown', why: 'AEB_TTC has no samples in this recording' }))).toBe('AEB_TTC has no samples in this recording')
})

it('imports files of a repository, or says why not', async () => {
  const from = { address: 'https://bitbucket.org/a/b', commit: 'c', files: ['x/a.c'], top: 'x', token: 't', tokens: [{ address: 'https://bitbucket.org/c/d', token: 'u' }] }
  api.beginCode.mockResolvedValue({ id: 'v' })
  api.finishCode.mockResolvedValue({ id: 'v' })
  expect(await importRepository('w', from, { project: 'P', version: '1' })).toEqual({ id: 'v' })
  expect(api.loadCode.mock.calls[0]!.slice(0, 2)).toEqual(['v', from])
  expect(useImporting.getState().now).toMatchObject({ from: 'Bitbucket', running: false, error: null })
  api.finishCode.mockClear()
  api.loadCode.mockRejectedValue(new Error('This is too large.'))
  expect(await importRepository('w', from, { project: 'P', version: '1' })).toBeNull()
  expect(api.loadCode).toHaveBeenCalledTimes(2) // once each
  expect(useImporting.getState().now!.error).toBe('This is too large.')
  expect(api.finishCode).not.toHaveBeenCalled()
})

it('keeps one version of each project for a question', () => {
  const v = (id: string, project: string, version = '1', home = 'w') => ({ id, project, version, home: { id: home, name: home } }) as CodeVersion
  const [a1, a2, b, c, other] = [v('a1', 'A'), v('a2', 'A', '2'), v('b', 'B'), v('c', 'C'), v('x', 'A', '1', 'elsewhere')]
  const all = [a1, a2, b, c, other]
  expect(withCode([], a1, all)).toEqual(['a1'])
  expect(withCode(['a1'], b, all)).toEqual(['a1', 'b'])
  expect(withCode(['a1', 'b'], a2, all), 'another version takes its place').toEqual(['a2', 'b'])
  expect(withCode(['a1', 'b'], c, all, 'a1')).toEqual(['c', 'b'])
  expect(withCode(['a1', 'b'], b, all, 'a1'), 'never twice').toEqual(['b'])
  expect(withCode(['a1'], other, all), 'the same name in another workspace is something else').toEqual(['a1', 'x'])
  expect(withCode(['gone', 'a1'], b, all)).toEqual(['a1', 'b'])
  expect(withCode(['a1'], b, []), 'the list is not known yet').toEqual(['a1', 'b'])
  expect(withCode(['1', '2', '3', '4', '5'], b, []), 'no more than the server takes').toHaveLength(5)
})

it('finds the version that a place is in', () => {
  const one = { id: 'a', project: 'Assist', version: '1', hidden: '' }
  expect(placeIn(one, 'Fcw/Fcw.c')).toEqual({ id: 'a', name: 'Assist 1', path: 'Fcw/Fcw.c' })
  const more = { ...one, folder: 'Assist', others: [{ id: 'b', project: 'Body control', version: '7', folder: 'Body_control' }] }
  expect(namesOf(more)).toBe('Assist 1, Body control 7')
  expect(placeIn(more, 'Body_control/Fcw/Fcw.c')).toEqual({ id: 'b', name: 'Body control 7', path: 'Fcw/Fcw.c' })
  expect(placeIn(more, 'Assist/Fcw/Fcw.c').path).toBe('Fcw/Fcw.c')
})
