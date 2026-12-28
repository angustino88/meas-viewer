import { beforeEach, expect, it, vi } from 'vitest'
import type { AiState, Analysis, LogicCheck, Setters, SetterState } from '../../api/types'
import { reportPage } from '../assistant/report'
import { batches, guess, importCode, left, stopImport, usable, useImporting, whyNoCode, whyUnknown } from './code'

const { api } = vi.hoisted(() => ({ api: { beginCode: vi.fn(), sendCode: vi.fn(), finishCode: vi.fn() } }))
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
  const ai = (more: object) => ({ available: true, source_code: 'server', own: null, ...more }) as AiState
  expect(whyNoCode(ai({}))).toBe('')
  expect(whyNoCode(ai({ source_code: 'off' }))).toContain('administrator')
  expect(whyNoCode(ai({ own: { used: true } }))).toContain('own token')
  expect(whyNoCode(ai({ own: { used: true }, source_code: 'all' }))).toBe('')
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
  for (const text of ['Assist 1 &lt;b&gt;', 'Works as designed: Aeb/Aeb.c:14', 'AES_Status != 2', 'AES_Status: 2 (Active)', 'The recording does not have Inhibit_b.', 'Places: Aeb/Aeb.c:14']) expect(page).toContain(text)
})

const setters = (states: SetterState[], more = 0): Setters => ({ name: 'Fcw_State', value: 'ACTIVE', at_ns: 65.1e9, more, places: states.map((state, i) => ({ path: 'Fcw/Fcw.c', line: 10 + i, end: 10 + i, function: 'Fcw_<Side>', code: 'Fcw_State = SECRET;', sets: 'SECRET', state, why: '', checks: state === 'out' ? [check({})] : [] })) })

it('says how many places are left', () => {
  expect(left(setters(['can', 'out', 'other']))).toBe('2 places can set it. Only one can have done it.')
  expect(left(setters(['unknown', 'out']))).toContain('Only one is left, but not all of its conditions')
  expect(left(setters(['can', 'unknown', 'unchecked']))).toContain('3 are left')
  expect(left(setters(['out']))).toMatch(/^1 place can set it. None of them fits/)
  expect(left(setters(['can'], 9))).toBe('10 places can set it. 9 of them were not looked at, so this is not complete.')
})

it('shows all places in a saved report, without the code', () => {
  const x = {
    id: 'x', question: 'Which place?', by: 'Ann', created_at: '2026-12-01T10:00:00Z', tags: [], where: '', outcome: 'open', cause: null, ruled_out: {}, code: { id: 'v', project: 'Assist', version: '1', hidden: '' }, steps: [],
    result: { summary: 'S', advice: [], offers: [], open: [], logic: [], causes: [], setters: setters(['can', 'out', 'other']) },
  } as unknown as Analysis
  const page = reportPage(x, { id: 'm', filename: 'a.blf', format: 'blf', start_time_ns: null, duration_ns: 1e9 }, [])
  expect(page).not.toContain('SECRET')
  for (const text of ['Who has set it', 'Fcw_State = ACTIVE', 'Can have set it', 'Ruled out', 'Another value', 'Fcw/Fcw.c:11', 'Fcw_&lt;Side&gt;', 'False: AES_Status != 2. AES_Status: 2 (Active)']) expect(page).toContain(text)
})

it('says why a condition is not known', () => {
  expect(whyUnknown(check({}))).toBe('')
  expect(whyUnknown(check({ state: 'unclear' }))).toContain('before or after')
  expect(whyUnknown(check({ state: 'unknown', why: 'AEB_TTC has no samples in this recording' }))).toBe('AEB_TTC has no samples in this recording')
})
