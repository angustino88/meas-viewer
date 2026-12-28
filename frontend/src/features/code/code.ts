import { useQuery } from '@tanstack/react-query'
import { create } from 'zustand'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { AiState, CauseArea, CodeVersion, LogicCheck, SetterState, Setters } from '../../api/types'
import { onSetting, readSetting, saveSetting } from '../../shared/settings'
import { persist } from '../files/transfer'

/** The source code of control units, which people import and the assistant reads. Only who can edit the workspace sees it. */

/** What the window shows: all versions, files that were chosen, or a version, with a place in it. `end`: the last marked line */
export type CodeView = { show: 'list' } | { show: 'add'; files: File[] } | { show: 'code'; id: string; name?: string; path?: string; line?: number; end?: number }
export type OpenCode = ((view: CodeView) => void) | null

const codeKey = (workspace: string) => ['code', workspace]
export const useCode = (workspace: string, enabled = true) => useQuery({ queryKey: codeKey(workspace), queryFn: () => api.code(workspace), staleTime: 0, enabled })
export const nameOf = (x: { project: string; version: string }) => `${x.project} ${x.version}`

export const AREAS: Record<CauseArea, string> = { software: 'Software', calibration: 'Calibration', vehicle: 'Vehicle or wiring', bus: 'Bus or database', design: 'Works as designed' }
export const LOGIC: Record<LogicCheck['state'], string> = { true: 'True', false: 'False', unclear: 'Unclear', unknown: 'Not known' }
export const SETTERS: Record<SetterState, string> = { can: 'Can have set it', unknown: 'Not known', unchecked: 'Not checked', out: 'Ruled out', other: 'Another value' }
/** Fcw_State_en = ASSIST_ACTIVE */
export const setName = (x: Setters) => (x.value ? `${x.name} = ${x.value}` : x.name)
/** What the checks of all places mean together */
export function left(x: Setters): string {
  const count = (...states: SetterState[]) => x.places.filter((p) => states.includes(p.state)).length
  const can = count('can'), open = count('unknown', 'unchecked')
  const total = can + open + count('out') + x.more, all = `${total} ${total === 1 ? 'place' : 'places'} can set it.`
  if (x.more) return `${all} ${x.more} of them were not looked at, so this is not complete.`
  if (!can && !open) return `${all} None of them fits, so a condition, the moment or the version of the software can be wrong, or it is set in a way that the search does not see.`
  if (can + open === 1) return `${all} ${can ? 'Only one can have done it.' : 'Only one is left, but not all of its conditions are in the recording.'}`
  return `${all} ${can + open} are left. To tell them apart, record what is not known.`
}
export const whyUnknown = (x: LogicCheck) => (x.state === 'unclear' ? 'It changes at this moment, so the control unit can have seen the value before or after.' : x.state === 'unknown' ? x.why && !x.why.includes(' ') ? `The recording does not have ${x.why}.` : x.why || 'The recording does not have it.' : '')

/** Why the assistant cannot use source code here, or nothing */
export const whyNoCode = (ai: AiState | undefined) =>
  (!ai?.available ? 'The assistant needs an AI, which is not set up on this server or not available to you.'
    : ai.source_code === 'off' ? 'On this server, the assistant may not read source code. An administrator can allow it.'
      : ai.source_code === 'server' && ai.own?.used ? 'Source code is only sent with the token of the server, and you use your own token now.' : '')

/** Which version the assistant uses, by the workspace. Kept, because people stay with their project for long. */
function savedChoice(): Record<string, string> {
  const x = readSetting('assistant-code')
  if (!x || typeof x !== 'object') return {}
  return Object.fromEntries(Object.entries(x).filter(([, id]) => typeof id === 'string')) as Record<string, string>
}
export const useCodeChoice = create(savedChoice)
onSetting('assistant-code', () => useCodeChoice.setState(savedChoice(), true))
export function chooseCode(workspace: string, id: string) {
  const { [workspace]: _, ...others } = useCodeChoice.getState()
  const next = id ? { ...others, [workspace]: id } : others
  useCodeChoice.setState(next, true)
  saveSetting('assistant-code', next)
}

// ---- Import

// As on the server, which checks them again. What is left out here never leaves this computer.
const TYPES = new Set('c h cc cpp cxx hh hpp hxx inl inc s asm py m txt md rst cmake mk cfg ini json yaml yml xml a2l ld dbc rs java cs'.split(' '))
const FOLDERS = new Set(['.git', '.svn', '.hg', 'node_modules', '__pycache__', '.venv', '.idea', '.vs'])
const SECRET = /(^|\/)(\.env[^/]*|id_rsa[^/]*|id_ed25519[^/]*|\.netrc|\.npmrc|[^/]*(secret|credential|passwor)[^/]*\.(txt|json|ya?ml|ini|cfg|xml))$/i
const MOST_FILE = 2_000_000
export const MOST_ZIP = 50_000_000
const BATCH = { files: 200, bytes: 8_000_000 }

export const pathOf = (file: File) => file.webkitRelativePath || file.name
export const isZip = (files: File[]) => files.length === 1 && /\.zip$/i.test(files[0]!.name)

export interface Usable { files: File[]; others: number; secret: number; large: number }
/** What is sent of a folder */
export function usable(files: File[]): Usable {
  const x: Usable = { files: [], others: 0, secret: 0, large: 0 }
  for (const file of files) {
    const path = pathOf(file), name = path.split('/').at(-1)!.toLowerCase()
    if (path.split('/').slice(0, -1).some((f) => FOLDERS.has(f))) x.others++
    else if (SECRET.test(path)) x.secret++
    else if (name !== 'makefile' && !(name.includes('.') && TYPES.has(name.split('.').at(-1)!))) x.others++
    else if (file.size > MOST_FILE) x.large++
    else x.files.push(file)
  }
  return x
}

/** Thousands of small files, some of them in each request */
export function batches(files: File[]): File[][] {
  const found: File[][] = []
  let bytes = 0
  for (const file of files) {
    const last = found.at(-1)
    if (!last || last.length >= BATCH.files || bytes + file.size > BATCH.bytes) { found.push([file]); bytes = file.size } else { last.push(file); bytes += file.size }
  }
  return found
}

/** What the folder and its name say: assist-2.4.1 is version 2.4.1 of assist. */
export function guess(files: File[]): { project: string; version: string } {
  const name = isZip(files) ? files[0]!.name.replace(/\.zip$/i, '') : files[0] ? pathOf(files[0]).split('/')[0]! : ''
  const found = /^(.+?)[-_ ]v?(\d+(?:[._]\d+)*\w*)$/i.exec(name)
  return { project: found ? found[1]! : name, version: found ? found[2]! : '' }
}

export interface Importing { space: string; name: string; sent: number; of: number; waiting: boolean; error: string | null; running: boolean }
export const useImporting = create<{ now: Importing | null }>()(() => ({ now: null }))
const change = (to: Partial<Importing>) => useImporting.setState(({ now }) => ({ now: now && { ...now, ...to } }))
let control = new AbortController()

/** Returns the new version, or nothing if it was stopped or did not work. What was sent until then is not kept. */
export async function importCode(space: string, files: File[], about: { project: string; version: string }): Promise<CodeVersion | null> {
  if (useImporting.getState().now?.running) return null
  control = new AbortController()
  const { signal } = control
  useImporting.setState({ now: { space, name: nameOf(about), sent: 0, of: files.length, waiting: false, error: null, running: true } })
  const ask = <T>(run: () => Promise<T>) => persist(run, signal, (waiting) => change({ waiting }))
  try {
    const { id } = await api.beginCode(space, about)
    let sent = 0
    for (const some of batches(files)) {
      // Otherwise a file that is gone looks like a lost connection.
      await Promise.all(some.map((f) => f.slice(0, 1).arrayBuffer())).catch(() => { throw new Error('A file can no longer be read. It was moved, changed or deleted. Choose the folder again.') })
      await ask(() => api.sendCode(id, some.map((file) => ({ path: pathOf(file), file })), signal))
      change({ sent: sent += some.length })
    }
    const done = await api.finishCode(id, signal)
    change({ running: false })
    void queryClient.invalidateQueries({ queryKey: codeKey(space) })
    return done
  } catch (error) {
    if (signal.aborted) useImporting.setState({ now: null })
    else change({ running: false, waiting: false, error: error instanceof Error ? error.message : String(error) })
    return null
  }
}
export const stopImport = () => control.abort()
export const closeImport = () => useImporting.setState({ now: null })

globalThis.addEventListener?.('beforeunload', (e) => { if (useImporting.getState().now?.running) e.preventDefault() })
