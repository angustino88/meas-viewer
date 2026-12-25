import { create } from 'zustand'
import { queryClient } from '../../api/queryClient'
import type { Measurement, User } from '../../api/types'
import type { SavedComputed, SavedPane } from './display'

/** Files that are open together. Only one is shown, and the tabs above the page change to another one. */
export type OpenFile = Pick<Measurement, 'id' | 'filename' | 'format'>

/** Signals that the shown file does not have. They come back with the next file that has them. */
export interface LostPane extends SavedPane {
  at: number // which lane it was
  beside: string[] // names of the signals in the same lane that are there
}
export interface Lost { panes: LostPane[]; computed: SavedComputed[] }
export const NOTHING: Lost = { panes: [], computed: [] }

interface OpenFiles {
  files: OpenFile[]
  linked: boolean // all have the same signals and view
  lost: Lost
  user: string | null // whose files they are
}

export const MOST_FILES = 20
const KEY = 'open-files' // of this browser tab only, so that two windows can have different files
const none: OpenFiles = { files: [], linked: true, lost: NOTHING, user: null }

function stored(): OpenFiles {
  try {
    const saved = JSON.parse(sessionStorage.getItem(KEY) ?? 'null') as Partial<OpenFiles> | null
    if (!saved || !Array.isArray(saved.files)) return none
    return { ...none, ...saved, lost: Array.isArray(saved.lost?.panes) && Array.isArray(saved.lost.computed) ? saved.lost : NOTHING }
  } catch { return none /* damaged, or no storage */ }
}

export const useOpenFiles = create<OpenFiles>()(stored)
useOpenFiles.subscribe((s) => { try { sessionStorage.setItem(KEY, JSON.stringify(s)) } catch { /* only until the page is loaded again */ } })

const me = () => queryClient.getQueryData<{ user: User }>(['me'])?.user.id ?? null

/** The files that are open together with this one. Empty when it is open alone. */
export function filesWith(id: string | null, { files, user }: OpenFiles = useOpenFiles.getState()): OpenFile[] {
  return files.length > 1 && user === me() && files.some((f) => f.id === id) ? files : []
}

/** `#/m/<recording>`, and with `/live` behind it in the live session of this recording, see features/live. */
export function readAddress(hash: string): { id: string; live: boolean } | null {
  const [, id, live] = /^#\/m\/([0-9a-f]{32})(\/live)?$/.exec(hash) ?? []
  return id ? { id, live: !!live } : null
}
export const shownFile = () => readAddress(location.hash)?.id ?? null
const show = (id: string) => { location.hash = `#/m/${id}` }

const plain = ({ id, filename, format }: OpenFile): OpenFile => ({ id, filename, format })

/** Opens files in place of those that were open, and shows the first one. */
export function openTogether(files: OpenFile[]) {
  if (!files.length) return
  useOpenFiles.setState({ files: files.slice(0, MOST_FILES).map(plain), linked: true, lost: NOTHING, user: me() })
  show(files[0]!.id)
}

/** Opens more files next to the shown one, and shows the first of them. */
export function addFiles(shown: OpenFile, more: OpenFile[]) {
  const now = filesWith(shown.id)
  const added = more.filter((f) => f.id !== shown.id && !now.some((x) => x.id === f.id)).map(plain)
  if (!added.length) return
  if (!now.length) useOpenFiles.setState({ files: [plain(shown)], linked: true, lost: NOTHING, user: me() })
  useOpenFiles.setState((s) => ({ files: [...s.files, ...added].slice(0, MOST_FILES) }))
  show(added[0]!.id)
}

/** Takes a file out of the tabs. The file itself stays. When it is the shown one, its neighbour comes. */
export function closeFile(id: string) {
  const { files } = useOpenFiles.getState()
  const at = files.findIndex((f) => f.id === id)
  if (at < 0) return
  const next = files[at + 1] ?? files[at - 1]
  if (id === shownFile() && next) {
    show(next.id) // the view is taken along when the page changes, so the file must still be in the list then
    addEventListener('hashchange', () => setTimeout(() => without(id)), { once: true })
  } else without(id)
}
const without = (id: string) => useOpenFiles.setState((s) => ({ files: s.files.filter((f) => f.id !== id) }))

/** The next or the previous file. After the last one comes the first one. */
export function stepFile(by: -1 | 1) {
  const files = filesWith(shownFile())
  const at = files.findIndex((f) => f.id === shownFile())
  if (files.length) show(files[(at + by + files.length) % files.length]!.id)
}

export const showFile = show
