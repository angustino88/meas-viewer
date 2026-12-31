import { create } from 'zustand'
import type { Analysis, AnalysisStep, AskBackMode } from '../../api/types'
import { onSetting, readSetting, saveSetting } from '../../shared/settings'

/** The assistant asks the user back. (That Meadas asks “What was it?” later is in asking.ts.) */
export const MODES: { id: AskBackMode; label: string; about: string }[] = [
  { id: 'needed', label: 'When needed', about: 'Up to 3 questions at once, only when your question is not clear or when something is missing that only you know' },
  { id: 'first', label: 'Ask me first', about: 'One question after the other, up to 6, until the problem is clear. Only then does it look for the cause' },
  { id: 'never', label: 'Do not ask', about: 'It works without you, and says in the answer what it has assumed' },
]
const saved = (): { mode: AskBackMode } => ({ mode: MODES.find((x) => x.id === readSetting('assistant-asks'))?.id ?? 'needed' })
export const useAskBackMode = create(saved)
onSetting('assistant-asks', () => useAskBackMode.setState(saved()))
export function setAskBackMode(mode: AskBackMode) {
  useAskBackMode.setState({ mode })
  saveSetting('assistant-asks', mode)
}

/** What somebody has clicked and typed for one question. `unknown`: they do not know */
export interface Typed { choice: string; text: string; unknown: boolean }
export const NOTHING: Typed = { choice: '', text: '', unknown: false }
/** Kept while another panel is shown, by the analysis and its step. The answers to what is still open: by the analysis and the text of the point */
export const useTyped = create<Record<string, Typed>>()(() => ({}))
export const typedKey = (analysis: string, step: string, n: number) => `${analysis} ${step} ${n}`
export const type = (key: string, change: Partial<Typed>) => useTyped.setState((now) => ({ [key]: { ...(now[key] ?? NOTHING), ...change } }))
export const forgetTyped = (start: string) => useTyped.setState((now) => Object.fromEntries(Object.entries(now).filter(([key]) => !key.startsWith(start))), true)

/** What goes to the assistant: the choice, and what was written about it. null: not known */
export const answerOf = ({ choice, text }: Typed): string | null => [choice, text.trim()].filter(Boolean).join('. ') || null
export const isAnswered = (x: Typed) => x.unknown || answerOf(x) !== null

/** The step that waits for the answer of the user */
export const askingStep = (x: Pick<Analysis, 'state' | 'steps'>): AnalysisStep | undefined => (x.state === 'asking' ? x.steps.find((s) => s.state === 'waiting' && s.questions?.length) : undefined)

const MOST = 2000 // letters of a question
/** The next question of a conversation, from what somebody has said about the open points */
export function pointsAnswered(points: { point: string; answer: string }[]): string {
  const said = points.filter((x) => x.answer.trim())
  const room = Math.floor((MOST - 60) / Math.max(said.length, 1)) - 12
  const short = (text: string, most: number) => (text.length > most ? `${text.slice(0, most - 1)}…` : text)
  return ['Go on with this:', ...said.map(({ point, answer }) => {
    const mine = short(answer.trim(), Math.max(room - 60, 40))
    return `- “${short(point, Math.max(room - mine.length, 40))}” ${mine}`
  })].join('\n')
}
