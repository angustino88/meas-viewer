import { queryClient } from '../../api/queryClient'
import type { Group, Measurement } from '../../api/types'
import { comparedSources, type Found, readGroups, usable } from './compare'
import { apply, capture, createComputed, type Display, parseDisplay } from './display'
import { forgetResults, reloadGroups } from './groups'
import { useLayout } from './shortcuts'
import { MOST_SIGNALS, useWorkspace } from './store'

/**
 * A file that says which signals are drawn and how, without their samples. It is a display that can be sent to
 * somebody else. Import adds its signals to the graph. A plain list of names, for example from Excel, works too.
 */
const KIND = 'meas-viewer signals'
const MOST_BYTES = 5e6

/** The content of a file with these drawn signals. */
export function writeSignals(ids: string[], groups: Group[], others = comparedSources()): string {
  const s = useWorkspace.getState()
  const wanted = new Set(ids)
  const display = capture({ ...s, panes: s.panes.map((p) => ({ ...p, signals: p.signals.filter((id) => wanted.has(id)) })) }, groups, others)
  // All of them are from one recording, and the file is for any other one. So its letter has no meaning there.
  for (const pane of display.panes) for (const signal of pane.signals) delete signal.recording
  return JSON.stringify({ kind: KIND, ...display }, null, 1)
}

export const signalFileName = (recording: string) => `${recording.replace(/\.[^.]+$/, '')}_signals.json`

/** One name in every line. Of a table it is the first column. */
export const readLines = (text: string) => [...new Set(text.split(/\r?\n/).map((x) => x.trim()).filter((x) => x && !x.startsWith('#')))]
const firstCell = (line: string) => line.split(/[;,\t]/)[0]!.trim().replace(/^"(.*)"$/, '$1')

/** The signals with these names. "Message.Signal" says which one, when several messages have it. */
export function findNames(lines: string[], groups: Group[]): { found: Found[]; missing: string[]; unclear: string[] } {
  const byName = new Map<string, Found[]>()
  const put = (name: string, x: Found) => { const list = byName.get(name); if (list) list.push(x); else byName.set(name, [x]) }
  for (const group of groups) for (const signal of group.signals) {
    if (!usable(signal, group)) continue
    put(signal.name, { signal, group })
    put(`${group.name}.${signal.name}`, { signal, group })
  }
  const result = { found: [] as Found[], missing: [] as string[], unclear: [] as string[] }
  for (const line of lines) {
    const matches = byName.get(line) ?? byName.get(firstCell(line)) ?? []
    if (matches.length === 1) result.found.push(matches[0]!)
    else (matches.length ? result.unclear : result.missing).push(firstCell(line))
  }
  return result
}

const some = (names: string[]) => names.slice(0, 8).join(', ') + (names.length > 8 ? ` and ${names.length - 8} more` : '')
const signalCount = (n: number) => `${n} signal${n === 1 ? '' : 's'}`

/** Adds the signals of a file to the graph, and says what happened. */
export async function importSignals(measurementId: string, file: { name: string; size: number; text: () => Promise<string> }, mine: boolean) {
  const wrong = `“${file.name}” is not a signal list. Import opens a signal list from Export, or a text file with one signal name in every line. Upload recordings on the page “All files”.`
  if (file.size > MOST_BYTES) throw new Error(wrong)
  const text = (await file.text()).replace(/^\uFEFF/, '')
  if (text.includes('\0') || !text.trim()) throw new Error(wrong)
  let display: Display | null = null
  if (text.trimStart().startsWith('{')) {
    try { display = parseDisplay(JSON.parse(text)) } catch { /* damaged */ }
    if (!display) throw new Error(wrong)
  }

  let groups = await readGroups(measurementId)
  if (!groups.length) throw new Error('This recording has no signals yet. For a bus log, attach its DBC or ARXML file first, then import the list again.')
  const { most } = useWorkspace.getState()
  const before = Object.keys(useWorkspace.getState().signals).length
  let missing: string[]
  let unclear: string[] = []
  if (display) {
    const now = mine ? await createComputed(display, measurementId, groups, () => reloadGroups(measurementId)) : groups
    if (now !== groups) forgetResults(measurementId)
    groups = now
    if (useLayout.getState().measurementId !== measurementId) return // another recording is open by now
    missing = apply(display, groups, comparedSources(), true)
  } else {
    const names = findNames(readLines(text), groups)
    if (useLayout.getState().measurementId !== measurementId) return
    ;({ missing, unclear } = names)
    const { signals } = useWorkspace.getState()
    const found = names.found.filter((x) => !signals[x.signal.id])
    useWorkspace.getState().addMany(found.slice(0, Math.max(0, most - before)).map((x) => ({ ...x, recording: null })))
  }

  const after = Object.keys(useWorkspace.getState().signals).length
  const added = after - before
  const notes = [
    missing.length && `Not in this recording: ${some(missing)}.`,
    unclear.length && `In several messages: ${some(unclear)}. Write them as Message.Signal.`,
    after >= MOST_SIGNALS ? `The graph can show ${MOST_SIGNALS} signals. The others were left out.`
      : after >= most && `Without a team, you can see ${most} signals at once. ${after > most ? 'The others are locked' : 'If there are more, they were left out'}.`,
  ].filter(Boolean)
  const result = added ? `${signalCount(added)} added to the graph.` : missing.length || unclear.length ? 'No signal was added.' : 'All signals of this file are in the graph already.'
  useLayout.setState(notes.length ? { notice: [result, ...notes].join(' '), toast: null } : { notice: null, toast: result })
}

/** Lets the user choose the file. Browsers allow this only directly after a click or a key. */
export function chooseSignals() {
  const { measurementId } = useLayout.getState()
  const input = document.createElement('input')
  input.type = 'file'
  input.accept = '.json,.txt,.csv'
  input.onchange = () => {
    const file = input.files?.[0]
    const mine = queryClient.getQueryData<Measurement>(['measurement', measurementId])?.mine ?? false
    if (file) importSignals(measurementId, file, mine).catch((e: Error) => useLayout.setState({ notice: e.message }))
  }
  input.click()
}
