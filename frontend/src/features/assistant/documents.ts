import { create } from 'zustand'
import { ApiError, api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { KnowledgeEntry, KnowledgeKind } from '../../api/types'
import { sha256Hex } from '../files/digest'
import { persist } from '../files/transfer'

/** Sends documents into the knowledge of a workspace. The server then reads them without this page. */
export const TYPES = ['.pdf', '.docx', '.md', '.txt', '.xlsx', '.csv']
const MOST_BYTES = 50_000_000 // as on the server
const AT_ONCE = 3
const WORTH_ASKING = 1_000_000 // bytes. A smaller file is sent sooner than the server says that it has it
const REFRESH = 5000
const LONGEST_TAG = 30
const MOST_TAGS = 10

export interface Sending {
  space: string
  files: number
  sent: number
  known: number // were there already
  failed: { name: string; why: string }[]
  waiting: boolean // no connection
  stopped: string | null // why the rest was not sent
  running: boolean
}
export const useSending = create<{ now: Sending | null }>()(() => ({ now: null }))
const change = (to: (x: Sending) => Partial<Sending>) => useSending.setState(({ now }) => ({ now: now && { ...now, ...to(now) } }))

/** What can be read, and how many other files there are. "~$" is how Word and Excel mark an open file. */
export function usable(files: File[]): { documents: File[]; others: number } {
  const documents = files.filter((f) => TYPES.some((x) => f.name.toLowerCase().endsWith(x)) && !/^(\.|~\$)/.test(f.name))
  return { documents, others: files.length - documents.length }
}

/** The folders of a file inside of the chosen one: Specs/ID.4/Release 3/Brake.pdf has ID.4 and Release 3. */
export const foldersOf = (file: File) => file.webkitRelativePath.split('/').slice(1, -1).map((x) => x.replaceAll(',', ' ').trim().slice(0, LONGEST_TAG)).filter(Boolean)
const tagsOf = (file: File, tags: string[], folders: boolean) => (folders ? [...tags, ...foldersOf(file)].slice(0, MOST_TAGS) : tags)

let control = new AbortController()

export async function sendDocuments(space: string, files: File[], tags: string[], folders: boolean, domain: string | null = null) {
  if (useSending.getState().now?.running) return
  control = new AbortController()
  const { signal } = control
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['knowledge', space] })
  useSending.setState({ now: { space, files: files.length, sent: 0, known: 0, failed: [], waiting: false, stopped: null, running: true } })
  const left = [...files]
  let refreshed = Date.now()
  const next = async () => {
    for (let file = left.shift(); file && !signal.aborted; file = left.shift()) {
      const { name } = file
      try {
        const isNew = await send(space, file, tagsOf(file, tags, folders), domain, signal)
        change((x) => (isNew ? { sent: x.sent + 1 } : { known: x.known + 1 }))
      } catch (error) {
        if (signal.aborted) return
        const why = error instanceof Error ? error.message : String(error)
        if (stopsAll(error)) {
          change(() => ({ stopped: why }))
          return control.abort()
        }
        change((x) => ({ failed: [...x.failed, { name, why }] }))
      }
      if (Date.now() - refreshed > REFRESH) { refreshed = Date.now(); void refresh() }
    }
  }
  await Promise.all(Array.from({ length: AT_ONCE }, next))
  change(() => ({ running: false, waiting: false }))
  void refresh()
}
export const stopSending = () => { change(() => ({ stopped: 'You have stopped it.' })); control.abort() }
export const closeSending = () => useSending.setState({ now: null })

/** The other files would have the same problem: no room, or no right to add something. */
const stopsAll = (error: unknown) => error instanceof ApiError && [401, 403, 404, 409, 507].includes(error.status)

/** Returns false if the document was there already. */
async function send(space: string, file: File, tags: string[], domain: string | null, signal: AbortSignal): Promise<boolean> {
  if (file.size > MOST_BYTES) throw new Error('A document can have 50 MB.')
  const ask = <T>(run: () => Promise<T>) => persist(run, signal, (waiting) => change(() => ({ waiting })))
  if (file.size > WORTH_ASKING) {
    const sum = await sha256Hex(await contentOf(file))
    if (sum && (await ask(() => api.knownDocuments(space, [sum]))).length) return false
  } else await contentOf(file) // otherwise a file that is gone looks like a lost connection
  return (await ask(() => api.addDocument(space, file, tags, domain, signal))).new
}
async function contentOf(file: File) {
  try { return await file.arrayBuffer() } catch { throw new Error('The file can no longer be read. It was moved, changed or deleted.') }
}

globalThis.addEventListener?.('beforeunload', (e) => { if (useSending.getState().now?.running) e.preventDefault() })

// ---- What the list shows

/** For all parts of the vehicle, or not clear. The server always has it as the last one. */
export const GENERAL = 'General'
/** `domain` null: all of them */
export interface Filter { tags: string[]; only: 'outdated' | 'failed' | 'unread' | 'unsorted' | null; kind: KnowledgeKind | null; domain: string | null }
/** Nobody has said its domain. A document has to be read first. */
export const isUnsorted = (x: KnowledgeEntry) => x.domain === null && x.state === 'ready'
const ONLY: Record<NonNullable<Filter['only']>, (x: KnowledgeEntry) => boolean> = { outdated: (x) => x.outdated, unread: (x) => x.unread, failed: (x) => x.state === 'failed', unsorted: isUnsorted }
const isIn = (tag: string, tags: string[]) => tags.some((x) => x.toLowerCase() === tag.toLowerCase())
/** All of them, so that a vehicle and a version leave out its other versions. */
export const hasTags = (x: { tags: string[] }, tags: string[]) => tags.every((t) => isIn(t, x.tags))
export const filtered = (all: KnowledgeEntry[], { tags, only, kind, domain }: Filter) =>
  all.filter((x) => hasTags(x, tags) && (kind === null || x.kind === kind) && (domain === null || x.domain === domain) && (only === null || ONLY[only](x)))
/** The entries of each domain, in the order of `names`. Domains without an entry are left out. */
export function byDomain(entries: KnowledgeEntry[], domainOf: (x: KnowledgeEntry) => string | null, names: string[]): { domain: string; of: KnowledgeEntry[] }[] {
  return names.map((domain) => ({ domain, of: entries.filter((x) => domainOf(x) === domain) })).filter((x) => x.of.length > 0)
}
/** Each tag with how many entries have it. `count`: when an item stands for several entries */
export function tagsIn(entries: { tags: string[]; count?: number }[]): { tag: string; count: number }[] {
  const found = new Map<string, { tag: string; count: number }>()
  for (const { tags, count = 1 } of entries) for (const tag of tags) {
    const x = found.get(tag.toLowerCase())
    if (x) x.count += count
    else found.set(tag.toLowerCase(), { tag, count })
  }
  return [...found.values()].sort((a, b) => a.tag.localeCompare(b.tag, 'en', { numeric: true }))
}
/** The tags to choose from after `chosen`: those that are still together with all of them, and the chosen ones. */
export function choices(entries: { tags: string[]; count?: number }[], chosen: string[]): { tag: string; count: number }[] {
  const left = tagsIn(entries.filter((x) => hasTags(x, chosen))).filter((x) => x.count > 0)
  const gone = chosen.filter((x) => !left.some((y) => isIn(y.tag, [x]))).map((tag) => ({ tag, count: 0 })) // so that it can be taken away
  return [...left, ...gone]
}
