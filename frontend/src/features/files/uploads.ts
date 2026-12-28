import { create } from 'zustand'
import { ApiError, api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Measurement, UploadState } from '../../api/types'
import { fingerprint } from './digest'
import { VIDEOS } from '../../shared/videos'
import { DATABASES } from '../trace/databases'
import { isSource } from './dropped'
import { persist, transfer } from './transfer'

/**
 * All uploads of this tab. They live outside of the pages, so that they go on while the
 * user works with another recording.
 */
export type Phase =
  | 'queued'
  | 'checking' // reading the file, to recognize it and what is already on the server
  | 'uploading'
  | 'waiting' // for a connection
  | 'paused'
  | 'duplicate' // the user has to decide
  | 'sent' // the server reads or unpacks it
  | 'failed'

export interface Upload {
  key: number
  file: File
  workspace: string // where it goes, also when the user looks at another one meanwhile
  folder: string | null
  videoOf: string | null // the recording that gets this video. null: the server finds it by the name
  phase: Phase
  sent: number // bytes
  speed: number | null // bytes per second
  error: string | null
  id: string | null // of the measurement
  duplicate: Measurement | null
}

const FILES = 2 // at the same time, so that a small file does not wait for a large one
const FORMATS = ['mf4', 'mdf', 'blf', 'asc', 'bs', 'bytesoup', 'zip', ...VIDEOS]
export const ACCEPT = [...FORMATS, ...DATABASES].map((x) => `.${x}`).join(',')

export const useUploads = create<{ uploads: Upload[]; open: boolean }>()(() => ({ uploads: [], open: false }))

/** What belongs to an upload but is not shown. */
interface Work { controller: AbortController; confirmed: Set<number>; allowDuplicate: boolean; meter: Meter }
const work = new Map<number, Work>()
let nextKey = 1

const find = (key: number) => useUploads.getState().uploads.find((u) => u.key === key)
const change = (key: number, patch: Partial<Upload>) =>
  useUploads.setState((s) => ({ uploads: s.uploads.map((u) => (u.key === key ? { ...u, ...patch } : u)) }))

const ACTIVE = new Set<Phase>(['checking', 'uploading', 'waiting'])
export const isActive = (u: Upload) => ACTIVE.has(u.phase)
export const isUnfinished = (u: Upload) => isActive(u) || u.phase === 'queued'

const refresh = () => {
  queryClient.invalidateQueries({ queryKey: ['measurements'] })
  queryClient.invalidateQueries({ queryKey: ['usage'] })
  queryClient.invalidateQueries({ queryKey: ['workspaces'] })
}

/** Speed over the last seconds. A mean of the whole upload would hide what happens now. */
export class Meter {
  private samples: [number, number][] = []
  constructor(private span = 8000) {}

  add(bytes: number, now: number): number | null {
    this.samples.push([now, bytes])
    while (this.samples.length > 2 && now - this.samples[1]![0] > this.span) this.samples.shift()
    const [time, first] = this.samples[0]!
    // A damaged chunk is sent again, so the sum can also become smaller.
    return now - time < 1000 ? null : Math.max(0, ((bytes - first) / (now - time)) * 1000)
  }
  reset() { this.samples = [] }
}

/** Takes recordings and videos into the queue and DBC, ARXML, KCD and SYM files into the library of a workspace. Returns what was refused. */
export async function addFiles(files: File[], workspace: string, folder: string | null = null, videoOf: string | null = null): Promise<string[]> {
  const typeOf = (f: File) => f.name.split('.').pop()!.toLowerCase()
  const known = (f: File) => useUploads.getState().uploads.some((u) =>
    (isUnfinished(u) || u.phase === 'paused') && u.workspace === workspace && u.file.name === f.name && u.file.size === f.size && u.file.lastModified === f.lastModified)
  const recordings = files.filter((f) => FORMATS.includes(typeOf(f)) && f.size > 0 && !known(f))
  const added = recordings.map((file): Upload => {
    const key = nextKey++
    work.set(key, { controller: new AbortController(), confirmed: new Set(), allowDuplicate: videoOf !== null, meter: new Meter() })
    return { key, file, workspace, folder, videoOf, phase: 'queued', sent: 0, speed: null, error: null, id: null, duplicate: null }
  })
  if (added.length) useUploads.setState((s) => ({ uploads: [...s.uploads, ...added] }))
  pump()

  const problems = files.filter((f) => !FORMATS.includes(typeOf(f)) && !DATABASES.includes(typeOf(f))).map((f) => isSource(f.name) ? `${f.name}: to import source code, drop its whole folder` : `${f.name}: only MF4, MDF, BLF, ASC, BS, BYTESOUP, ZIP, DBC, ARXML, KCD, SYM and video files can be used`)
  problems.push(...files.filter((f) => FORMATS.includes(typeOf(f)) && !f.size).map((f) => `${f.name} is empty`))
  for (const file of files.filter((f) => DATABASES.includes(typeOf(f)))) {
    try {
      await api.uploadDatabase(workspace, file)
    } catch (error) {
      problems.push(`${file.name}: ${(error as Error).message}`)
    }
  }
  queryClient.invalidateQueries({ queryKey: ['databases'] })
  return problems
}

/** Starts the next files of the queue. */
function pump() {
  const { uploads } = useUploads.getState()
  const free = FILES - uploads.filter(isActive).length
  uploads.filter((u) => u.phase === 'queued').slice(0, Math.max(free, 0)).forEach((u) => run(u.key))
}

async function run(key: number) {
  const w = work.get(key)!
  const { file, workspace } = find(key)!
  const { signal } = (w.controller = new AbortController())
  w.meter.reset()
  change(key, { phase: 'checking', error: null, speed: null })
  let shown = 0
  const waiting = (yes: boolean) => { if (!signal.aborted) change(key, yes ? { phase: 'waiting', speed: null } : { phase: 'uploading' }) }
  try {
    const state = await begin(key, file, workspace, w, signal, waiting)
    signal.throwIfAborted()
    if (state.status === 'duplicate') return change(key, { phase: 'duplicate', duplicate: state.measurement })
    change(key, { id: state.id, phase: 'uploading' })
    refresh()
    await transfer(file, state, w.confirmed, {
      signal,
      onWaiting: waiting,
      onChecking: (yes) => { if (!signal.aborted) change(key, { phase: yes ? 'checking' : 'uploading' }) },
      onSent: (sent) => {
        const now = performance.now()
        if (signal.aborted || (now - shown < 250 && sent < file.size)) return
        shown = now
        const speed = w.meter.add(sent, now)
        change(key, find(key)?.phase === 'uploading' ? { sent, speed } : { sent })
      },
    })
    change(key, { phase: 'sent', sent: file.size, speed: null })
  } catch (error) {
    if (!signal.aborted) {
      w.controller.abort() // the other chunks of this file
      change(key, { phase: 'failed', speed: null, error: (error as Error).message })
    }
  } finally {
    refresh()
    pump()
  }
}

/** A new upload, or one that was interrupted: in this tab, after a reload or on another PC. */
async function begin(key: number, file: File, workspace: string, w: Work, signal: AbortSignal, waiting: (yes: boolean) => void) {
  const mark = await fingerprint(file).catch(() => { throw new Error('The file cannot be read.') })
  // Without a fingerprint only this browser knows which upload belongs to the file.
  const earlier = find(key)?.id ?? (mark ? null : recall(file, workspace))
  if (earlier) {
    try {
      return await persist((): Promise<UploadState> => api.uploadState(earlier), signal, waiting)
    } catch (error) {
      if (!(error instanceof ApiError)) throw error
      w.confirmed.clear() // finished, expired or deleted
    }
  }
  const state = await persist(() => api.startUpload({ filename: file.name, size_bytes: file.size, fingerprint: mark, allow_duplicate: w.allowDuplicate, workspace_id: workspace, folder_id: find(key)?.folder ?? null, video_of: find(key)?.videoOf ?? null }), signal, waiting)
  if (!mark && state.status === 'uploading') remember(file, workspace, state.id)
  return state
}

const storageKey = (file: File, workspace: string) => `upload:${workspace}:${file.name}:${file.size}:${file.lastModified}`
function recall(file: File, workspace: string): string | null {
  try { return localStorage.getItem(storageKey(file, workspace)) } catch { return null }
}
function remember(file: File, workspace: string, id: string) {
  try { localStorage.setItem(storageKey(file, workspace), id) } catch { /* private mode: it cannot be continued after a reload */ }
}

// ---------------------------------------------------------------- commands

export function pauseUpload(key: number) {
  work.get(key)?.controller.abort()
  change(key, { phase: 'paused', speed: null })
  pump()
}

export function continueUpload(key: number) {
  change(key, { phase: 'queued', error: null })
  pump()
}

export function uploadAnyway(key: number) {
  work.get(key)!.allowDuplicate = true
  change(key, { duplicate: null })
  continueUpload(key)
}

/** Removes an upload from the list, and what has arrived of it from the server. */
export async function stopUpload(key: number) {
  const upload = find(key)
  if (!upload) return
  work.get(key)?.controller.abort()
  work.delete(key)
  useUploads.setState((s) => ({ uploads: s.uploads.filter((u) => u.key !== key) }))
  pump()
  if (upload.id && upload.phase !== 'sent') {
    await api.remove(upload.id).catch(() => {}) // the server deletes it by itself after a day
    refresh()
  }
}

export const clearFinished = () => useUploads.setState((s) => ({ uploads: s.uploads.filter((u) => u.phase !== 'sent' && u.phase !== 'duplicate') }))

/** When the user signs out. What has arrived stays on the server and can be continued. */
export function forgetUploads() {
  for (const { controller } of work.values()) controller.abort()
  work.clear()
  useUploads.setState({ uploads: [], open: false })
}

export function totals(uploads: Upload[]) {
  const open = uploads.filter((u) => isUnfinished(u) || u.phase === 'paused')
  const bytes = open.reduce((n, u) => n + u.file.size, 0)
  const sent = open.reduce((n, u) => n + u.sent, 0)
  const speed = open.reduce((n, u) => n + (u.speed ?? 0), 0)
  const left = open.filter(isUnfinished).reduce((n, u) => n + u.file.size - u.sent, 0)
  return { count: open.length, bytes, sent, speed, seconds: speed > 0 ? left / speed : null }
}

globalThis.addEventListener?.('beforeunload', (e) => {
  if (useUploads.getState().uploads.some(isUnfinished)) e.preventDefault()
})
