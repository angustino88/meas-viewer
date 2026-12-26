import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { create } from 'zustand'
import { ApiError, api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Analysis, AnalysisInput, AnalysisResult, AnalysisRow, Group, KnowledgeInput, Offer } from '../../api/types'
import { formatSeconds } from '../../shared/format'
import { onSetting, readSetting, saveSetting } from '../../shared/settings'
import { useAiWhere } from '../analysis/ai'
import { showBookmark } from '../analysis/bookmarks'
import { newCondition, OPERATORS, toQuery, useEvents } from '../analysis/events'
import { aliasOf } from '../analysis/formula'
import { signalsOf } from '../workspace/compare'
import { type FormulaDraft, useLayout } from '../workspace/shortcuts'
import { type Range, useWorkspace } from '../workspace/store'

/** The assistant answers a question about a recording in steps. This page asks for each of them, so a closed recording costs nothing. */
const listKey = (measurementId: string) => ['analyses', measurementId]
const oneKey = (measurementId: string, id: string) => ['analysis', measurementId, id]

interface AssistantState {
  shown: string | null // the analysis on the right side, null: a new question
  question: string // as typed
  problem: string | null // why the next step did not come. It is tried again
}
const initial: AssistantState = { shown: null, question: '', problem: null }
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

/** Those of others go on in their browsers. */
const ofOthers = (x?: AnalysisRow) => x?.state === 'running' && !x.mine
export const useAnalyses = (measurementId: string) => useQuery({
  queryKey: listKey(measurementId), queryFn: () => api.analyses(measurementId), staleTime: 0,
  refetchInterval: (q) => (q.state.data?.some(ofOthers) ? 5000 : false),
})
export const useAnalysis = (measurementId: string, id: string) => useQuery({
  queryKey: oneKey(measurementId, id), queryFn: () => api.analysis(measurementId, id), staleTime: 0,
  refetchInterval: (q) => (ofOthers(q.state.data) ? 3000 : false),
})

const rowOf = ({ id, question, state, by, mine, created_at }: Analysis): AnalysisRow => ({ id, question, state, by, mine, created_at })
/** Takes over what the server says about one of them, and into the list. */
export function keep(measurementId: string, now: Analysis) {
  queryClient.setQueryData(oneKey(measurementId, now.id), now)
  queryClient.setQueryData<AnalysisRow[]>(listKey(measurementId), (rows = []) => (rows.some((x) => x.id === now.id) ? rows.map((x) => (x.id === now.id ? rowOf(now) : x)) : [rowOf(now), ...rows]))
}
export async function forget(measurementId: string, id: string) {
  await api.removeAnalysis(measurementId, id)
  if (useAssistant.getState().shown === id) useAssistant.setState({ shown: null })
  queryClient.setQueryData<AnalysisRow[]>(listKey(measurementId), (rows = []) => rows.filter((x) => x.id !== id))
}

const SOON = 1500 // ms, while signals are read or the AI is busy
const LATER = 10_000 // after an error of the connection

/** Goes on with my running analysis for as long as the recording is open, also when another panel is shown. */
export function useAssistantSteps(measurementId: string, enabled: boolean) {
  const running = useAnalyses(measurementId).data?.find((x) => x.mine && x.state === 'running')?.id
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

/** What the user looks at: the signals of this recording in the graph, and the time, if only a part is shown. */
export function lookingAt(): Pick<AnalysisInput, 'signals' | 'start_ns' | 'end_ns'> {
  const { signals, view, full } = useWorkspace.getState()
  const ids = Object.values(signals).filter((x) => !x.recording).map((x) => x.id).slice(0, 500)
  if (!view || !full) return { signals: ids }
  const start = Math.max(Math.round(view.start), 0)
  const end = Math.min(Math.round(view.end), Math.round(full.end))
  const part = end > start && end - start < (full.end - full.start) * 0.99
  return { signals: ids, ...(part && { start_ns: start, end_ns: end }) }
}

export async function askAssistant(measurementId: string, workspace: string | null, question: string) {
  const tags = (workspace && useAssistantTags.getState()[workspace]) || []
  const now = await api.startAnalysis(measurementId, { question: question.trim(), where: useAiWhere.getState().where, tags, ...lookingAt() })
  keep(measurementId, now)
  useAssistant.setState({ shown: now.id, question: '' })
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

/** What an offer does, for people to read before they click. */
export function offerText(offer: Offer, groups: Group[]): string {
  const known = signalsOf(groups)
  const nameOf = (id: string) => known.get(id)?.signal.name ?? 'a signal that is not there any more'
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
  useWorkspace.getState().addMany(ids.flatMap((id) => known.get(id) ?? []))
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
    const known = signalsOf(groups)
    const conditions = offer.conditions.map(({ signal, operator, value }) => ({ ...newCondition(known.get(signal)?.signal ?? null), operator, value: operator === 'invalid' ? '' : String(value) }))
    const draft = { conditions, match: offer.match, least: offer.least_ns ? String(offer.least_ns / 1e9) : '' }
    const query = toQuery(draft) // a text when a signal is gone. Then the form shows what is missing
    useEvents.setState({ draft, query: typeof query === 'string' ? null : query, result: null, current: null })
    useLayout.setState({ bottom: 'events' })
  } else useLayout.setState({ computing: { signal: null, draft: readable(offer, groups) } })
}

/** Why a cause was wrong, as a person has said it. */
export const ruledOut = ({ by, note }: Analysis['ruled_out'][number]) => `Not it, says ${by}${note ? `: ${note}` : '.'}`

/** The start of a case for the knowledge. The user corrects it: only what was really the cause helps the next time. */
export function caseOf(question: string, result: AnalysisResult, cause: number): KnowledgeInput {
  const { title, why } = result.causes[cause]!
  const fixes = result.advice.filter((x) => x.kind === 'fix').map((x) => x.text)
  return { kind: 'case', title: title.slice(0, 200), symptom: question, cause: [title, why].filter(Boolean).join('\n'), fix: fixes.join('\n') }
}
