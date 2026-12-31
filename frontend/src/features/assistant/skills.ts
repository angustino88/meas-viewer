import { type QueryClient, useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { KnowledgeEntry, Skill, SkillArea, SkillTexts } from '../../api/types'
import { formatCount } from '../../shared/format'
import { useAssistant } from './assistant'
import { useLayout } from '../workspace/shortcuts'

/** Skills of the assistant: methods for one kind of problem. Some come with Meadas, others are entries of the knowledge that the people of a workspace write. */
export const useSkills = (space: string | null) => useQuery({ queryKey: ['knowledge', space, 'skills'], queryFn: () => api.skills(space!), enabled: !!space, staleTime: 0 })

/** The texts of a skill in the order in which somebody works with it, each with what belongs into it. */
export const SKILL: [keyof SkillTexts, string, string][] = [
  ['when', 'When to use it', 'For which questions and symptoms. The assistant chooses the skill only by this and the title, so name what people notice, not the cause'],
  ['needs', 'What it needs', 'Which signals, messages or files, and what to do without them'],
  ['steps', 'How to do it', 'One step in each line, in the order in which you would do them. Say what to look for, and how to go on after each result'],
  ['decide', 'How to decide', 'Which result means which cause, with your limits. Also what rules a cause out'],
  ['avoid', 'What to watch out for', 'What looks like a fault but is none, and what people often get wrong'],
]
export const AREAS: Record<SkillArea, { title: string; about: string }> = {
  recording: { title: 'For recordings', about: 'To find out what went wrong in the vehicle' },
  code: { title: 'For source code', about: 'To debug the software of a control unit. The assistant uses them only when source code was chosen for the question' },
}
export const AREA_NAMES = Object.keys(AREAS) as SkillArea[]

/** Why the assistant does not choose a skill by itself. on: it does */
export const STATES: Record<Skill['state'], { tag: string; why: string }> = {
  on: { tag: '', why: '' },
  draft: { tag: 'Draft', why: 'The assistant only uses it when somebody chooses it for a question' },
  outdated: { tag: 'Outdated', why: 'The assistant does not use it any more' },
  off: { tag: 'Switched off', why: 'The assistant does not use it in this workspace' },
  replaced: { tag: 'Replaced', why: 'This workspace has an own version of it' },
}

export type From = 'all' | 'own' | 'builtin'
/** For the list of all skills: those that have all words in what a person sees of them. `from`: who has written them */
export function skillsWith(all: Skill[], text: string, from: From): Skill[] {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean)
  return all.filter((x) => {
    if (from !== 'all' && x.builtin !== (from === 'builtin')) return false
    const seen = [x.title, x.texts.when, x.domain, x.by, STATES[x.state].tag, ...x.tags].join(' ').toLowerCase()
    return words.every((w) => seen.includes(w))
  })
}

/** Those that a person can choose for a question, by what they are about. `code`: the question has source code */
export const choosable = (all: Skill[], code: boolean) => AREA_NAMES.flatMap((area) => {
  const some = all.filter((x) => x.area === area && (x.state === 'on' || x.state === 'draft'))
  return some.length && (area === 'recording' || code) ? [{ area, some }] : []
})

const times = (n: number, one: string) => `${formatCount(n)} ${n === 1 ? one : `${one}s`}`
/** Whether a skill has helped, as far as people have said what it was */
export function usageOf({ answers, solved, named }: Pick<Skill, 'answers' | 'solved' | 'named'>): string {
  if (!answers) return 'No answer has used it yet.'
  const used = `${times(answers, 'answer')} ${answers === 1 ? 'has' : 'have'} used it.`
  if (!solved) return `${used} Nobody has said yet what it was.`
  return `${used} People have said what it was for ${formatCount(solved)} of them. The assistant had named the cause in ${formatCount(named)}.`
}

export const lettersOf = (texts: SkillTexts) => SKILL.reduce((n, [key]) => n + (texts[key]?.trim().length ?? 0), 0)

/** The name of a step of the assistant at the place of the cursor, and where the cursor is then */
export function withStep(text: string, at: number, step: string): { text: string; at: number } {
  const before = text.slice(0, at), after = text.slice(at)
  const added = `${before && !/\s$/.test(before) ? ' ' : ''}**${step}**${after && !/^[\s.,:;]/.test(after) ? ' ' : ''}`
  return { text: before + added + after, at: before.length + added.length }
}

/** Parts of a text, of which some are **bold** or `code`. Skills have this, because the names of steps should be easy to see. */
export const partsOfText = (text: string) => text.split(/(\*\*(?=\S)[^*\n]+(?<=\S)\*\*|`[^`\n]+`)/).filter(Boolean).map((x) => (
  x.length > 4 && x.startsWith('**') && x.endsWith('**') ? { kind: 'bold' as const, text: x.slice(2, -2) } : x.length > 2 && x.startsWith('`') && x.endsWith('`') ? { kind: 'code' as const, text: x.slice(1, -1) } : { kind: 'text' as const, text: x }
))

export type Block = { kind: 'text'; text: string } | { kind: 'steps' | 'points'; items: { number?: number; text: string }[] }
/** Lines that begin with a number or a dash are lists. A line right below one of them, or further in, still belongs to it. */
export function blocksOf(text: string): Block[] {
  const blocks: Block[] = []
  let open = false // the line before belongs to the last block
  let indent = 0 // of the last item
  for (const line of text.split('\n')) {
    const last = blocks.at(-1), item = last && last.kind !== 'text' ? last.items.at(-1) : undefined
    const [, space = '', mark, number, rest = ''] = /^(\s*)(?:((\d{1,3})[.)]|[-*•])\s+)?(.*)$/.exec(line)!
    if (!line.trim()) open = false
    else if (item && space.length > indent && (open || !mark)) item.text += `\n${line.trim()}`
    else if (mark) {
      const kind = number ? 'steps' as const : 'points' as const, next = { ...(number && { number: Number(number) }), text: rest }
      if (last?.kind === kind) last.items.push(next)
      else blocks.push({ kind, items: [next] })
      open = true
      indent = space.length
    } else {
      if (open && item) item.text += `\n${line}`
      else if (open && last?.kind === 'text') last.text += `\n${line}`
      else blocks.push({ kind: 'text', text: line })
      open = true
    }
  }
  return blocks
}

/** After something was changed */
export const refreshSkills = (client: QueryClient, id?: string) => Promise.all([client.invalidateQueries({ queryKey: ['knowledge'] }), ...(id ? [client.invalidateQueries({ queryKey: ['knowledge-entry', id] })] : [])])

/** The next question in the open recording has to use this skill. */
export function trySkill(id: string) {
  useAssistant.setState({ shown: null, skill: id })
  useLayout.setState({ bottom: 'assistant' })
}

/** Each file is one skill. What cannot be read does not stop the others. */
export async function importSkills(space: string, files: File[]): Promise<{ added: KnowledgeEntry[]; failed: string[] }> {
  const added: KnowledgeEntry[] = [], failed: string[] = []
  for (const file of files) {
    try {
      added.push(await api.addSkill(space, file))
    } catch (error) {
      failed.push(`${file.name}: ${(error as Error).message}`)
    }
  }
  return { added, failed }
}
