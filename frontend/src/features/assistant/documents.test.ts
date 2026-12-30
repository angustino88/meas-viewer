import { beforeEach, expect, it, vi } from 'vitest'
import type { KnowledgeEntry, KnowledgeKind } from '../../api/types'
import { byDomain, choices, closeSending, filtered, foldersOf, sendDocuments, stopSending, tagsIn, usable, useSending } from './documents'

const { api, ApiError } = vi.hoisted(() => ({
  api: { addDocument: vi.fn(), knownDocuments: vi.fn() },
  ApiError: class extends Error { constructor(public status: number, message: string) { super(message) } },
}))
vi.mock('../../api/client', () => ({ api, ApiError, putBytes: vi.fn() }))
vi.mock('../../api/queryClient', () => ({ queryClient: { invalidateQueries: () => Promise.resolve() } }))

const file = (path: string, size = 3) => {
  const x = new File([new Uint8Array(size)], path.split('/').at(-1)!)
  Object.defineProperty(x, 'webkitRelativePath', { value: path.includes('/') ? path : '' })
  return x
}
const now = () => useSending.getState().now!

beforeEach(() => { closeSending(); vi.resetAllMocks(); api.addDocument.mockResolvedValue({ new: true }); api.knownDocuments.mockResolvedValue([]) })

it('takes what can be read, and no open Office files', () => {
  const { documents, others } = usable(['A.PDF', 'b.docx', '~$b.docx', 'c.xlsx', '~$c.xlsx', 'c.xls', '.hidden.md', 'd.md'].map((x) => file(x)))
  expect([documents.map((x) => x.name), others]).toEqual([['A.PDF', 'b.docx', 'c.xlsx', 'd.md'], 4])
})

it('knows the folders inside of the chosen one', () => {
  expect(foldersOf(file('Specs/ID.4/Release 3, final/a.pdf'))).toEqual(['ID.4', 'Release 3  final'])
  expect(foldersOf(file('Specs/a.pdf'))).toEqual([])
  expect(foldersOf(file('a.pdf'))).toEqual([])
})

it('sends all, and goes on after a file that is refused', async () => {
  api.addDocument.mockImplementation((_, f: File) => (f.name === 'b.pdf' ? Promise.reject(new ApiError(400, 'Broken')) : Promise.resolve({ new: f.name !== 'c.pdf' })))
  await sendDocuments('w', ['S/x/a.pdf', 'S/b.pdf', 'S/c.pdf', 'S/d.pdf'].map((x) => file(x)), ['T'], true)
  expect(now()).toMatchObject({ files: 4, sent: 2, known: 1, failed: [{ name: 'b.pdf', why: 'Broken' }], stopped: null, running: false })
  expect(api.addDocument.mock.calls.map(([, f, tags, domain]) => [(f as File).name, tags, domain])).toContainEqual(['a.pdf', ['T', 'x'], null])
})

it('does not send a large file that is there already', async () => {
  api.knownDocuments.mockImplementation((_, sums) => Promise.resolve(sums))
  await sendDocuments('w', [file('a.pdf', 1_100_000)], [], false)
  expect(now()).toMatchObject({ sent: 0, known: 1 })
  expect(api.addDocument).not.toHaveBeenCalled()
})

it('stops when there is no more room', async () => {
  api.addDocument.mockRejectedValue(new ApiError(409, 'Delete one first.'))
  await sendDocuments('w', Array.from({ length: 50 }, (_, i) => file(`${i}.txt`)), [], false)
  expect(now()).toMatchObject({ sent: 0, failed: [], stopped: 'Delete one first.', running: false })
  expect(api.addDocument.mock.calls.length).toBeLessThanOrEqual(3)
})

it('can be stopped', async () => {
  api.addDocument.mockImplementation(() => new Promise((resolve) => { setTimeout(() => resolve({ new: true }), 5) }))
  const all = sendDocuments('w', Array.from({ length: 50 }, (_, i) => file(`${i}.txt`)), [], false)
  await vi.waitFor(() => expect(now().sent).toBeGreaterThan(0))
  stopSending()
  await all
  expect(now().sent).toBeLessThan(50)
  expect(now()).toMatchObject({ stopped: 'You have stopped it.', running: false })
})

it('filters by tags, however they are written', () => {
  const entries = [{ id: 'a', tags: ['ID.4'], outdated: true, state: 'ready' }, { id: 'b', tags: ['id.4', 'R10'], outdated: false, state: 'failed' }, { id: 'c', tags: ['R9'], outdated: false, state: 'ready' }] as KnowledgeEntry[]
  expect(tagsIn(entries)).toEqual([{ tag: 'ID.4', count: 2 }, { tag: 'R9', count: 1 }, { tag: 'R10', count: 1 }])
  expect(choices(entries, ['R10'])).toEqual([{ tag: 'id.4', count: 1 }, { tag: 'R10', count: 1 }])
  expect(choices([{ tags: ['A'], count: 3 }, { tags: ['A', 'B'], count: 0 }], ['Gone', 'A'])).toEqual([{ tag: 'Gone', count: 0 }, { tag: 'A', count: 0 }])
  const ids = (tags: string[], only: 'outdated' | 'failed' | 'unread' | null = null, kind: KnowledgeKind | null = null) => filtered(entries, { tags, only, kind, domain: null }).map((x) => x.id).join('')
  expect([ids([]), ids(['ID.4']), ids(['r10', 'ID.4']), ids([], 'outdated'), ids(['ID.4'], 'failed')]).toEqual(['abc', 'ab', 'b', 'a', 'b'])
  expect(ids([], null, 'term')).toBe('')
  expect(filtered([...entries, { ...entries[0]!, id: 'd', unread: true }], { tags: [], only: 'unread', kind: null, domain: null }).map((x) => x.id)).toEqual(['d'])
})

it('filters by domain, and knows what nobody has sorted', () => {
  const entry = (id: string, domain: string | null, state = 'ready') => ({ id, tags: [], domain, state }) as unknown as KnowledgeEntry
  const entries = [entry('a', 'Brakes'), entry('b', null), entry('c', 'Battery'), entry('d', 'Brakes'), entry('e', null, 'waiting')]
  const ids = (domain: string | null, only: 'unsorted' | null = null) => filtered(entries, { tags: [], only, kind: null, domain }).map((x) => x.id).join('')
  expect([ids('Brakes'), ids('Radar'), ids(null), ids(null, 'unsorted')]).toEqual(['ad', '', 'abcde', 'b']) // a document has to be read first
  const groups = byDomain(entries, (x) => x.domain, ['Battery', 'Radar', 'Brakes'])
  expect(groups.map((x) => [x.domain, x.of.map((y) => y.id).join('')])).toEqual([['Battery', 'c'], ['Brakes', 'ad']])
})
