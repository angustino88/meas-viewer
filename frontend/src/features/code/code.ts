import { useQuery } from '@tanstack/react-query'
import { create } from 'zustand'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { AiState, Analysis, CauseArea, CodeChange, CodeLink, CodeToken, CodeVersion, LogicCheck, Rule, SetterState, Setters } from '../../api/types'
import { formatCount, formatSeconds } from '../../shared/format'
import { onSetting, readSetting, saveSetting } from '../../shared/settings'
import type { IconName } from '../../shared/ui'
import { persist } from '../files/transfer'
import { serviceOf } from './folders'

/** The source code of control units, which people import and the assistant reads. Only who can edit the workspace sees it. */

/** A name in the code, and where somebody has clicked it: each function can have its own `i` */
export interface Named { name: string; path: string; line: number }

/** What the window shows: what was open `last`, all versions, files that were chosen, a repository to choose from, a version, with a place in it, or what has changed since the version `before`. `end`: the last marked line, `text`: to search for, `named`: to show what it is */
export type CodeView = { show: 'last' } | { show: 'list' } | { show: 'add'; files: File[] } | { show: 'repository' } | { show: 'code'; id: string; name?: string; path?: string; line?: number; end?: number; text?: string; named?: Named } | { show: 'compare'; id: string; before?: string }
export type OpenCode = ((view: CodeView) => void) | null

/** The window with the code of the open recording, which several parts of the page can open. `beside`: next to the graph and not over it. `opened`: how often, because the same view can be opened again. `place`: null if there is no code for this user */
export const useCodeWindow = create<{ view: CodeView | null; opened: number; beside: boolean; place: { recording: string; workspace: string } | null }>()(() => ({ view: null, opened: 0, beside: readSetting('code-beside') === true, place: null }))
onSetting('code-beside', () => useCodeWindow.setState({ beside: readSetting('code-beside') === true }))
export const openCode = (view: CodeView) => useCodeWindow.setState((x) => ({ view, opened: x.opened + 1 }))

/** Where somebody reads. `top`: how far it was scrolled, in px */
export interface Mark { path: string; line: number; end: number; top?: number }
/** What somebody has searched and opened, to go on there. `top` and `folders`: how far the file is scrolled now, and what is open in the tree */
export interface Kept { view: CodeView; before: CodeView; reading?: { text: string; marks: Mark[]; at: number; named: Named | null }; top?: number; folders?: ReadonlySet<string> }
/** By the workspace, until Meadas is closed or loaded again */
export const keptPlaces = new Map<string, Kept>()
/** What the window shows at this moment */
export const showing: { view: CodeView } = { view: { show: 'list' } }
/** Next to the graph, or over it. What was open stays open. */
export function putBeside(beside: boolean) {
  const { view } = showing
  useCodeWindow.setState({ beside })
  saveSetting('code-beside', beside)
  openCode(view.show === 'code' || view.show === 'compare' ? { show: 'last' } : view)
}

const codeKey = (workspace: string) => ['code', workspace]
export const useCode = (workspace: string, enabled = true) => useQuery({ queryKey: codeKey(workspace), queryFn: () => api.code(workspace), staleTime: 0, enabled })
/** In other workspaces, and this person can share it with this one */
export const useElsewhere = (workspace: string, enabled: boolean) => useQuery({ queryKey: [...codeKey(workspace), 'elsewhere'], queryFn: () => api.codeElsewhere(workspace), staleTime: 0, enabled })
/** Its project can be used here too, after a question: more people can read it then. The assistant takes this version next, `instead` of another one if there is one. */
export async function bringCode(x: CodeVersion, space: { id: string; name: string }, instead?: string) {
  if (!confirm(`Use ${nameOf(x)} from “${x.home.name}” in “${space.name}” too? Everyone who can edit “${space.name}” will be able to read all versions of ${x.project}, including future ones.`)) return
  await api.shareCode(x.id, space.id)
  await queryClient.invalidateQueries({ queryKey: ['code'] })
  chooseCode(space.id, x, instead)
}
export const count = (n: number, one: string, more = `${one}s`) => `${formatCount(n)} ${n === 1 ? one : more}`
export const nameOf = (x: { project: string; version: string }) => `${x.project} ${x.version}`

type Used = NonNullable<Analysis['code']>
/** All versions that a question has used */
export const namesOf = (x: Used) => [x, ...(x.others ?? [])].map(nameOf).join(', ')
/** In which of them a file is, and its path there. With several, a path begins with the folder of its version. */
export function placeIn(code: Used, path: string): { id: string; name: string; path: string } {
  const x = [code, ...(code.others ?? [])].find((o) => o.folder && path.startsWith(`${o.folder}/`))
  return x ? { id: x.id, name: nameOf(x), path: path.slice(x.folder!.length + 1) } : { id: code.id, name: nameOf(code), path }
}

export const AREAS: Record<CauseArea, string> = { software: 'Software', calibration: 'Calibration', vehicle: 'Vehicle or wiring', bus: 'Bus or database', design: 'Works as designed' }
export const LOGIC: Record<LogicCheck['state'], string> = { true: 'True', false: 'False', unclear: 'Unclear', unknown: 'Unknown' }
export const LOGIC_ICONS: Record<LogicCheck['state'], IconName> = { true: 'check', false: 'close', unclear: 'question', unknown: 'question' }
export const SETTERS: Record<SetterState, string> = { can: 'Can have set it', unknown: 'Unknown', unchecked: 'Not checked', out: 'Ruled out', other: 'Another value' }
/** Fcw_State_en = ASSIST_ACTIVE */
export const setName = (x: Setters) => (x.value ? `${x.name} = ${x.value}` : x.name)
/** What the checks of all places mean together */
export function left(x: Setters): string {
  const count = (...states: SetterState[]) => x.places.filter((p) => states.includes(p.state)).length
  const can = count('can'), open = count('unknown', 'unchecked')
  const total = can + open + count('out') + x.more, all = `${total} ${total === 1 ? 'place' : 'places'} can set it.`
  if (x.more) return `${all} ${x.more} of them were not checked, so this list is incomplete.`
  if (!can && !open) return `${all} None of them matches. A condition, the moment or the software version may be incorrect, or the value is set in a way that the search cannot detect.`
  if (can + open === 1) return `${all} ${can ? 'Only one can have done it.' : 'Only one is left, but not all of its conditions are in the recording.'}`
  return `${all} ${can + open} remain. To distinguish them, record the missing signals.`
}
export const whyUnknown = (x: LogicCheck) => (x.state === 'unclear' ? 'It changes at this moment, so the control unit can have seen the value before or after.' : x.state === 'unknown' ? x.why && !x.why.includes(' ') ? `The recording does not have ${x.why}.` : x.why || 'The recording does not have it.' : '')

export const KINDS: Record<Rule['differences'][number]['kind'], string> = { more: 'Against the rule', less: 'Missing' }
export const ORIGINS: Record<Rule['origin'], string> = { code: 'The code', requirement: 'The requirement', before: 'The version before', '': 'The rule' }
/** What the comparison of a rule and the whole recording means */
export function ruleSays(x: Rule): string {
  const s = (ns: number) => `${formatSeconds(ns, 1)} s`
  const missing = x.unknown_ns > x.delay_ns ? ` Unknown for ${s(x.unknown_ns)}, because required data was not recorded.` : ''
  if (x.state === 'unknown') return 'This cannot be compared, because the recording does not have what decides.'
  if (x.state === 'untested') return `Neither condition was ever true, so this recording does not allow a conclusion about the software.${missing}`
  if (x.state === 'fits') return `The recording always follows the rule.${missing}`
  return `The recording does not follow the rule ${x.total === 1 ? 'once' : `${x.total} times`}, for ${s(x.different_ns)} in total.${x.different_ns > x.same_ns ? ' That is most of the time, so a condition is probably missing.' : ''}${missing}`
}

/** Why the assistant cannot use source code here, or nothing */
export const whyNoCode = (ai: AiState | undefined) =>
  (!ai?.available ? 'The assistant needs an AI, which is not set up on this server or not available to you.'
    : ai.source_code === 'off' ? 'On this server, the assistant may not read source code. An administrator can allow it.'
      : ai.source_code === 'server' && ai.uses !== 'server' ? `Source code is only sent with the Meadas token, and you use ${ai.uses === 'own' ? 'a personal token' : 'the token of your team'}.` : '')

/** Two workspaces can have a project with the same name, which is not the same project. */
export const projectOf = (x: CodeVersion) => `${x.home.id}:${x.project}`
/** The versions by project, the one with the newest version first */
export function byProject(all: CodeVersion[]): CodeVersion[][] {
  const found = new Map<string, CodeVersion[]>()
  for (const x of all) found.set(projectOf(x), [...(found.get(projectOf(x)) ?? []), x])
  return [...found.values()]
}
/** As in a list: with the workspace that it comes from, if it is another one */
export const nameIn = (x: CodeVersion, workspace: string) => (x.home.id === workspace ? nameOf(x) : `${nameOf(x)}, from ${x.home.name}`)

// ---- Two versions

const numbers = (x: CodeVersion) => (x.version.match(/\d+/g) ?? []).map(Number)
/** Which one is older, by the numbers: 2.10 is after 2.9. Somebody can import the old one later. */
function byVersion(a: CodeVersion, b: CodeVersion): number {
  const [x, y] = [numbers(a), numbers(b)]
  for (let i = 0; i < Math.max(x.length, y.length); i++) if (x[i] !== y[i]) return (x[i] ?? -1) - (y[i] ?? -1)
  return Date.parse(a.created_at) - Date.parse(b.created_at)
}
/** The other versions of the same project: first the one right before this one, as on the server */
export function versionsBefore(x: CodeVersion, all: CodeVersion[]): CodeVersion[] {
  const others = all.filter((o) => o.id !== x.id && projectOf(o) === projectOf(x)).sort(byVersion)
  return [...others.filter((o) => byVersion(o, x) < 0).reverse(), ...others.filter((o) => byVersion(o, x) >= 0)]
}

/** (2.7f) → (3.0f), or how many lines, and where */
export function changeSays(x: CodeChange): string {
  const at = `${x.path || x.old_path}:${x.path ? x.line : x.old_line}`
  if (x.what === 'constant') return `${[x.old_value, x.value].filter(Boolean).join(' → ')} · ${at}`
  const lines = [x.added && `+${x.added}`, x.removed && `−${x.removed}`].filter(Boolean).join(' ')
  return `${x.what === 'function' ? 'Function' : x.kind === 'changed' ? 'Outside of functions' : 'File'}, ${lines} ${x.added + x.removed === 1 ? 'line' : 'lines'} · ${at}`
}

/** The signals of the recording that are in the lines of a change */
export function signalsIn(x: CodeChange, links: CodeLink[]): string[] {
  const inside = x.what === 'function' ? x.name : ''
  return [...new Set(x.names.flatMap((n) => { const link = linkOf(links, n, x.path || x.old_path, inside); return link?.signal ? [link.signal_name] : [] }))]
}
export function isAbout(x: CodeChange, signals: string[], text: string): boolean {
  const there = [x.name, x.path || x.old_path, ...x.names, ...signals].map((t) => t.toLowerCase())
  return text.toLowerCase().split(/\s+/).every((w) => there.some((t) => t.includes(w)))
}

// ---- Which signal a variable is

export const linksOf = (id: string, recording: string) => ({ queryKey: ['code-links', id, recording], queryFn: () => api.codeLinks(id, recording), staleTime: 60_000 })
/** The one that counts for a name at this place, as on the server: people first, then the smallest part of the code that says it */
export function linkOf(links: CodeLink[], name: string, path: string, inside: string): CodeLink | undefined {
  const worth = (x: CodeLink) => (x.how === 'people' ? 4 : 0) + (x.function ? 2 : 0) + (x.path ? 1 : 0)
  return links.filter((x) => x.name === name && (!x.path || x.path === path) && (!x.function || x.function === inside)).sort((a, b) => worth(b) - worth(a))[0]
}
export const howKnown = (x: CodeLink) => (x.how === 'people' ? `Confirmed by ${x.by}` : x.how === 'code' ? `Defined in the code, at ${x.place}` : 'The recording has a signal with this name')

/** Where to begin for a signal: its variable, or a search for its name */
export async function showInCode(version: CodeVersion, recording: string, signal: { id: string; name: string }) {
  const links = await queryClient.fetchQuery(linksOf(version.id, recording)).catch(() => [])
  const found = links.filter((x) => x.signal === signal.id).sort((a, b) => Number(b.how === 'people') - Number(a.how === 'people'))[0]
  openCode({ show: 'code', id: version.id, name: nameOf(version), text: signal.name, ...(found && { named: { name: found.name, path: found.path || found.place.split(':')[0]!, line: 1 } }) })
}

/** The most projects in one question, as on the server */
export const MOST_CODES = 5
/** Which versions the assistant uses, by the workspace: one of each project. Kept, because people stay with their projects for long. */
type Choice = Record<string, string[]>
function savedChoice(): Choice {
  const x = readSetting('assistant-code')
  if (!x || typeof x !== 'object') return {}
  const all = Object.entries(x).map(([space, ids]) => [space, [ids].flat().filter((id) => typeof id === 'string')] as const) // it was one text before
  return Object.fromEntries(all.filter(([, ids]) => ids.length))
}
export const useCodeChoice = create(savedChoice)
onSetting('assistant-code', () => useCodeChoice.setState(savedChoice(), true))
function setChoice(workspace: string, ids: string[]) {
  const { [workspace]: _, ...others } = useCodeChoice.getState()
  const next = ids.length ? { ...others, [workspace]: ids } : others
  useCodeChoice.setState(next, true)
  saveSetting('assistant-code', next)
}

/** One version more, at the place of the one that it replaces: `instead`, or another version of its project. `all`: those that are still there, or nothing if they are not known */
export function withCode(ids: string[], x: CodeVersion, all: CodeVersion[], instead?: string): string[] {
  const chosen = ids.filter((id) => !all.length || id === instead || all.some((v) => v.id === id))
  const same = chosen.find((id) => all.some((v) => v.id === id && projectOf(v) === projectOf(x)))
  const at = chosen.indexOf(instead ?? same ?? '')
  if (at < 0) return chosen.length < MOST_CODES ? [...chosen, x.id] : chosen
  return chosen.map((id, i) => (i === at ? x.id : id)).filter((id, i) => i === at || (id !== same && id !== x.id))
}
export function chooseCode(workspace: string, x: CodeVersion, instead?: string) {
  const all = queryClient.getQueryData<CodeVersion[]>(codeKey(workspace)) ?? []
  setChoice(workspace, withCode(useCodeChoice.getState()[workspace] ?? [], x, all, instead))
}
export const leaveCode = (workspace: string, id: string) => setChoice(workspace, (useCodeChoice.getState()[workspace] ?? []).filter((x) => x !== id))

// ---- Import

// As on the server, which checks them again. What is left out here never leaves this computer.
const TYPES = new Set('c h cc cpp cxx hh hpp hxx inl inc s asm py m txt md rst cmake mk cfg ini json yaml yml xml a2l ld dbc rs java cs'.split(' '))
export const FOLDERS = new Set(['.git', '.svn', '.hg', 'node_modules', '__pycache__', '.venv', '.idea', '.vs'])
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

/** `from`: the server that the files come from, if it is not this computer. Then nobody knows how many are there */
export interface Importing { space: string; name: string; from?: string; sent: number; of: number; waiting: boolean; error: string | null; running: boolean }
export const useImporting = create<{ now: Importing | null }>()(() => ({ now: null }))
const change = (to: Partial<Importing>) => useImporting.setState(({ now }) => ({ now: now && { ...now, ...to } }))
let control = new AbortController()

type Ask = <T>(run: () => Promise<T>) => Promise<T>
/** Returns the new version, or nothing if it was stopped or did not work. What was sent until then is not kept. */
async function importWith(space: string, about: { project: string; version: string }, what: { of: number; from?: string }, load: (id: string, signal: AbortSignal, ask: Ask) => Promise<void>): Promise<CodeVersion | null> {
  if (useImporting.getState().now?.running) return null
  control = new AbortController()
  const { signal } = control
  useImporting.setState({ now: { space, name: nameOf(about), ...what, sent: 0, waiting: false, error: null, running: true } })
  try {
    const { id } = await api.beginCode(space, about)
    await load(id, signal, (run) => persist(run, signal, (waiting) => change({ waiting })))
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

export const importCode = (space: string, files: File[], about: { project: string; version: string }) => importWith(space, about, { of: files.length }, async (id, signal, ask) => {
  let sent = 0
  for (const some of batches(files)) {
    // Otherwise a file that is gone looks like a lost connection.
    await Promise.all(some.map((f) => f.slice(0, 1).arrayBuffer())).catch(() => { throw new Error('A file can no longer be read. It was moved, changed or deleted. Choose the folder again.') })
    await ask(() => api.sendCode(id, some.map((file) => ({ path: pathOf(file), file })), signal))
    change({ sent: sent += some.length })
  }
})

/** Some files of a repository. The server loads them, once: it can still be at it when the connection is lost. */
export const importRepository = (space: string, from: { address: string; commit: string; files: string[]; top: string; token: string; tokens: CodeToken[] }, about: { project: string; version: string }) =>
  importWith(space, about, { of: 0, from: serviceOf(from.address) }, (id, signal) => api.loadCode(id, from, signal))

export const stopImport = () => control.abort()
export const closeImport = () => useImporting.setState({ now: null })

globalThis.addEventListener?.('beforeunload', (e) => { if (useImporting.getState().now?.running) e.preventDefault() })
