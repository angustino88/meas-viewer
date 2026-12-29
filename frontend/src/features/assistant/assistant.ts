import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { create } from 'zustand'
import { ApiError, api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Analysis, AnalysisInput, AnalysisRow, Group, KnowledgeInput, Offer, Outcome } from '../../api/types'
import { formatCount, formatSeconds } from '../../shared/format'
import { onSetting, readSetting, saveSetting } from '../../shared/settings'
import { useAiWhere } from '../analysis/ai'
import { showBookmark } from '../analysis/bookmarks'
import { OPERATORS, toQuery, useEvents } from '../analysis/events'
import { aliasOf } from '../analysis/formula'
import { comparedSources, signalsOf } from '../workspace/compare'
import { type FormulaDraft, useLayout } from '../workspace/shortcuts'
import { type Range, useWorkspace } from '../workspace/store'
import { openWith } from '../workspace/session'
import { draftOf } from './pattern'

/** The assistant answers a question about a recording in steps. The server does them by itself, and this page looks how far it is. With an own token, this page asks for each step. */
const listKey = (measurementId: string) => ['analyses', measurementId]
const oneKey = (measurementId: string, id: string) => ['analysis', measurementId, id]

interface AssistantState {
  shown: string | null // the analysis on the right side, null: a new question
  question: string // as typed
  next: Record<string, string> // the next question of a conversation, as typed
  problem: string | null // why the next step did not come. It is tried again
}
const initial: AssistantState = { shown: null, question: '', next: {}, problem: null }
export const useAssistant = create<AssistantState>()(() => initial)
export const resetAssistant = () => useAssistant.setState(initial)

/** Of which tags the knowledge is that the assistant uses, by the workspace. Kept, because people stay with their project for long. */
function savedTags(): Record<string, string[]> {
  const x = readSetting('assistant-tags')
  if (!x || typeof x !== 'object') return {}
  return Object.fromEntries(Object.entries(x).filter(([, tags]) => Array.isArray(tags) && tags.every((t) => typeof t === 'string'))) as Record<string, string[]>
}
export const useAssistantTags = create(savedTags)
onSetting('assistant-tags', () => useAssistantTags.setState(savedTags(), true))
export function setAssistantTags(workspace: string, tags: string[]) {
  const { [workspace]: _, ...others } = useAssistantTags.getState()
  const next = tags.length ? { ...others, [workspace]: tags } : others
  useAssistantTags.setState(next, true)
  saveSetting('assistant-tags', next)
}

/** My own questions with an own token go on here. All others go on elsewhere, so this page looks for news. */
export const isElsewhere = (x?: AnalysisRow) => x?.state === 'running' && (x.background || !x.mine)
export const useAnalyses = (measurementId: string) => useQuery({
  queryKey: listKey(measurementId), queryFn: () => api.analyses(measurementId), staleTime: 0,
  refetchInterval: (q) => (q.state.data?.some(isElsewhere) ? 5000 : 15_000), // others can ask something at any time
})
export const useAnalysis = (measurementId: string, id: string) => useQuery({
  queryKey: oneKey(measurementId, id), staleTime: 0,
  queryFn: async () => {
    const now = await api.analysis(measurementId, id)
    // The list looks less often, and it says when the next question can be asked.
    queryClient.setQueryData<AnalysisRow[]>(listKey(measurementId), (rows) => rows?.map((x) => (x.id === id ? rowOf(now) : x)))
    return now
  },
  refetchInterval: (q) => (isElsewhere(q.state.data) ? 2000 : false),
})

const rowOf = ({ id, question, thread, begins, state, background, paused, by, mine, created_at, outcome }: Analysis): AnalysisRow => ({ id, question, thread, begins, state, background, paused, by, mine, created_at, outcome })
/** Takes over what the server says about one of them, and into the list. */
export function keep(measurementId: string, now: Analysis) {
  queryClient.setQueryData(oneKey(measurementId, now.id), now)
  queryClient.setQueryData<AnalysisRow[]>(listKey(measurementId), (rows = []) => (rows.some((x) => x.id === now.id) ? rows.map((x) => (x.id === now.id ? rowOf(now) : x)) : [rowOf(now), ...rows]))
}
/** The questions that belong together, the oldest first. The conversation that was used last is at the top. */
export function conversations(rows: AnalysisRow[]): AnalysisRow[][] {
  const all = new Map<string, AnalysisRow[]>()
  for (const x of rows) all.set(x.thread, [x, ...(all.get(x.thread) ?? [])]) // they come with the newest first
  return [...all.values()]
}
/** What to say about a conversation as a whole: that it works, that a cause is confirmed, or that somebody still has to say it. */
export function stateOf(all: AnalysisRow[]): string {
  const last = all.at(-1)!
  if (last.paused) return 'Paused'
  if (last.state !== 'done') return STATES[last.state]
  const outcome = (['confirmed', 'open'] as const).find((o) => all.some((x) => x.outcome === o))
  return outcome ? OUTCOMES[outcome] : ''
}
/** `mine`: this person can edit the workspace, so also questions of others */
export const canForget = (all: AnalysisRow[], mine: boolean) => all.filter((x) => mine || x.mine)

/** Deletes a question, or all of its conversation that this person may delete. What is left of it is shown next. */
export async function forget(measurementId: string, x: AnalysisRow, whole = false, mine = false) {
  await api.removeAnalysis(measurementId, x.id, whole)
  const rows = queryClient.getQueryData<AnalysisRow[]>(listKey(measurementId)) ?? []
  const gone = new Set(whole ? canForget(rows.filter((r) => r.thread === x.thread), mine).map((r) => r.id) : [x.id])
  const left = rows.filter((r) => !gone.has(r.id))
  if (gone.has(useAssistant.getState().shown ?? '')) useAssistant.setState({ shown: left.find((r) => r.thread === x.thread)?.id ?? null })
  queryClient.setQueryData(listKey(measurementId), left)
  void queryClient.invalidateQueries({ queryKey: ['knowledge'] }) // the lists of what is open
  void queryClient.invalidateQueries({ queryKey: ['measurements'] })
}

const SOON = 1500 // ms, while signals are read or the AI is busy
const LATER = 10_000 // after an error of the connection

/** Goes on with my running analysis that the server cannot do alone, for as long as the recording is open, also when another panel is shown. */
export function useAssistantSteps(measurementId: string, enabled: boolean) {
  const running = useAnalyses(measurementId).data?.find((x) => x.state === 'running' && !isElsewhere(x))?.id
  useEffect(() => {
    if (!running || !enabled) return
    let ended = false
    let timer: ReturnType<typeof setTimeout> | undefined
    async function step() {
      try {
        const { wait, ...now } = await api.nextStep(measurementId, running!)
        if (ended) return
        useAssistant.setState({ problem: null })
        keep(measurementId, now)
        if (now.state === 'running') timer = setTimeout(step, wait ? SOON : 0)
      } catch (error) {
        if (ended) return
        useAssistant.setState({ problem: (error as Error).message })
        // It was deleted, or the access is gone: asking again would not help.
        if (error instanceof ApiError && error.status >= 400 && error.status < 500) void queryClient.invalidateQueries({ queryKey: listKey(measurementId) })
        else timer = setTimeout(step, LATER)
      }
    }
    void step()
    return () => { ended = true; clearTimeout(timer); useAssistant.setState({ problem: null }) }
  }, [measurementId, running, enabled])
}

/** What the user looks at: the signals in the graph, the other files of the window, and the time, if only a part is shown. */
export function lookingAt(): Pick<AnalysisInput, 'signals' | 'beside' | 'start_ns' | 'end_ns'> {
  const { signals, view, full, compared } = useWorkspace.getState()
  const ids = Object.keys(signals).slice(0, 500)
  const beside = compared.length > 0 && { beside: compared.map(({ id, letter, offset }) => ({ id, letter, offset_ns: Math.round(offset) })) }
  if (!view || !full) return { signals: ids, ...beside }
  const start = Math.max(Math.round(view.start), 0)
  const end = Math.min(Math.round(view.end), Math.round(full.end))
  const part = end > start && end - start < (full.end - full.start) * 0.99
  return { signals: ids, ...beside, ...(part && { start_ns: start, end_ns: end }) }
}

export async function askAssistant(measurementId: string, workspace: string | null, question: string, code: string[] = []) {
  const tags = (workspace && useAssistantTags.getState()[workspace]) || []
  const now = await api.startAnalysis(measurementId, { question: question.trim(), where: useAiWhere.getState().where, tags, ...(code.length > 0 && { code: code[0], more_code: code.slice(1) }), ...lookingAt() })
  keep(measurementId, now)
  useAssistant.setState({ shown: now.id, question: '' })
}

/** Goes on with a conversation. The server takes its settings from there. */
export async function askNext(measurementId: string, after: AnalysisRow, question: string) {
  const now = await api.startAnalysis(measurementId, { after: after.id, question: question.trim(), where: '', tags: [], ...lookingAt() })
  keep(measurementId, now)
  useAssistant.setState(({ next: { [after.thread]: _, ...next } }) => ({ shown: now.id, next }))
}

export const LIKELIHOOD: Record<'high' | 'medium' | 'low', string> = { high: 'Likely', medium: 'Possible', low: 'Less likely' }
export const STATES: Record<AnalysisRow['state'], string> = { running: 'Working', done: 'Done', stopped: 'Stopped', failed: 'Not finished' }

export const timeOf = ({ start, end }: Range) => (end > start ? `${formatSeconds(start, 3)} to ${formatSeconds(end, 3)} s` : `${formatSeconds(start, 3)} s`)

/** The formula of an offer with the names of its signals instead of S1 and S2. */
export function readable({ title, formula, unit, inputs }: Extract<Offer, { kind: 'formula' }>, groups: Group[]): FormulaDraft {
  const known = signalsOf(groups)
  const names: Record<string, string> = {} // S1: EngineSpeed
  const chosen: Record<string, string> = {} // EngineSpeed: its ID
  for (const [short, id] of Object.entries(inputs)) {
    const alias = aliasOf(known.get(id)?.signal.name ?? short)
    let name = alias
    for (let n = 2; chosen[name] && chosen[name] !== id; n++) name = `${alias}_${n}`
    names[short] = name
    chosen[name] = id
  }
  return { name: aliasOf(title).slice(0, 60), unit, formula: formula.replace(/(?<![\w.])[A-Za-z_]\w*/g, (word) => (Object.hasOwn(names, word) ? names[word]! : word)), inputs: chosen }
}

/** A signal of another file in the window */
function besideOf(id: string) {
  for (const { recording, groups } of comparedSources()) {
    const found = signalsOf(groups).get(id)
    if (found) return { ...found, recording }
  }
}

/** What an offer does, for people to read before they click. */
export function offerText(offer: Offer, groups: Group[]): string {
  const known = signalsOf(groups)
  const nameOf = (id: string) => (known.get(id) ?? besideOf(id))?.signal.name ?? 'a signal that is not there any more'
  switch (offer.kind) {
    case 'signals': return offer.signals.map(nameOf).join(', ') + (offer.start_ns !== undefined && offer.end_ns !== undefined ? `, ${timeOf({ start: offer.start_ns, end: offer.end_ns })}` : '')
    case 'events': {
      const conditions = offer.conditions.map(({ signal, operator, value }) => {
        const state = known.get(signal)?.signal.value_table?.[String(value)]
        return `${nameOf(signal)} ${OPERATORS[operator]}${operator === 'invalid' ? '' : ` ${state ?? value}`}`
      })
      return conditions.join(offer.match === 'all' ? ' and ' : ' or ') + (offer.least_ns ? ` for at least ${formatSeconds(offer.least_ns, 3)} s` : '')
    }
    case 'bookmark': return timeOf({ start: offer.start_ns, end: offer.end_ns })
    case 'formula': { const { formula, unit } = readable(offer, groups); return `${formula}${unit && ` in ${unit}`}` }
  }
}
export const OFFERS: Record<Offer['kind'], string> = { signals: 'Show in graph', events: 'Search events', bookmark: 'Add bookmark', formula: 'Create signal' }

/** Puts signals into the graph. */
export function draw(ids: string[], groups: Group[]) {
  const known = signalsOf(groups)
  useWorkspace.getState().addMany(ids.flatMap((id) => known.get(id) ?? besideOf(id) ?? []))
}
/** Puts P1 on a time, or P1 and P2 around it. */
export const goTo = (range: { start_ns: number; end_ns: number }) => showBookmark({ ...range, id: '', text: '', updated_at: '' })

/** Does what was proposed, after the user has clicked it. A bookmark is saved by the caller, because the server is needed for it. */
export function accept(offer: Exclude<Offer, { kind: 'bookmark' }>, groups: Group[]) {
  if (offer.kind === 'signals') {
    draw(offer.signals, groups)
    const { start_ns, end_ns } = offer
    if (start_ns !== undefined && end_ns !== undefined) goTo({ start_ns, end_ns })
  } else if (offer.kind === 'events') {
    const draft = draftOf(offer, groups)
    const query = toQuery(draft) // a text when a signal is gone. Then the form shows what is missing
    useEvents.setState({ draft, query: typeof query === 'string' ? null : query, result: null, current: null })
    useLayout.setState({ bottom: 'events' })
  } else useLayout.setState({ computing: { signal: null, draft: readable(offer, groups) } })
}

/** Why a cause was wrong, as a person has said it. */
export const ruledOut = ({ by, note }: Analysis['ruled_out'][number]) => `Not it, says ${by}${note ? `: ${note}` : '.'}`

export const OUTCOMES: Record<Outcome, string> = { open: 'Not confirmed', confirmed: 'Confirmed', wrong: 'All causes wrong', settled: 'No case needed' }

/** An answer of a recording that may not be open. */
export function openAnswer(measurementId: string, id: string | null, openNow: string) {
  const show = () => { useAssistant.setState({ shown: id }); useLayout.setState({ bottom: 'assistant' }) }
  if (measurementId === openNow) show()
  else openWith(measurementId, show)
}

const LEAST_WORDS = 4 // of a question that says something without the first one of its conversation. “continue” does not

/** What was asked, for the symptom of a case: the first question of the conversation, and the last one if it adds something. */
export const askedFor = ({ question, begins }: { question: string; begins?: string }) => (begins ? [begins, question.split(/\s+/).filter(Boolean).length >= LEAST_WORDS && question].filter(Boolean).join('\n') : question)

/** The start of a case for the knowledge, with what was looked at and what was ruled out. The user corrects it: only what was really the cause helps the next time. The AI reads it later, so it has no names of people. */
export function caseOf({ question, begins, steps, ruled_out, ...x }: Pick<Analysis, 'question' | 'steps' | 'ruled_out' | 'result'> & { begins?: string }, cause: number): KnowledgeInput {
  const result = x.result!
  const { title, why, evidence } = result.causes[cause]!
  // What the knowledge says about other vehicles is no proof for this one.
  const proof = steps.filter((s) => evidence.includes(s.id) && !s.sources.length).map((s) => `${s.title}${s.detail && `: ${s.detail}`}${s.search ? ` (found ${formatCount(s.search.total)} time${s.search.total === 1 ? '' : 's'})` : ''}`)
  const others = result.causes.flatMap((c, i) => (ruled_out[i] && i !== cause ? [`${c.title}${ruled_out[i].note && `: ${ruled_out[i].note}`}`] : []))
  const fixes = result.advice.filter((x) => x.kind === 'fix').map((x) => x.text)
  return { kind: 'case', title: title.slice(0, 200), symptom: askedFor({ question, begins }), cause: why || title, proof: proof.join('\n'), not_it: others.join('\n'), fix: fixes.join('\n'), cause_number: cause, evidence }
}
