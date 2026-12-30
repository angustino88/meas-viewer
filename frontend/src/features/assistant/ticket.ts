import type { Ticket, TicketRow } from '../../api/types'

export const MOST_TICKETS = 3

/** What most people want to know about tickets. They can change it before they ask. */
export function questionFor(tickets: Pick<TicketRow, 'key' | 'title'>[]): string {
  const [first] = tickets
  if (!first) return ''
  if (tickets.length === 1) return `What is the cause of the problem in ${first.key}${first.title ? `, “${first.title}”` : ''}?`.slice(0, 2000)
  const keys = tickets.map((x) => x.key)
  return `What is the cause of the problems in ${keys.slice(0, -1).join(', ')} and ${keys.at(-1)}, and do they belong together?`
}

/** The question after other tickets were chosen: what somebody has written stays. */
export const questionAfter = (question: string, before: Ticket[], now: Ticket[]) => (!question.trim() || question === questionFor(before) ? questionFor(now) : question)

/** Those that Jira links with the chosen ones, or that their texts name */
export function linkedWith(tickets: Ticket[]): Ticket['others'] {
  const found = new Map<string, Ticket['others'][number]>()
  for (const x of tickets.flatMap((x) => x.others)) if (!found.get(x.key)?.title) found.set(x.key, x)
  for (const x of tickets) found.delete(x.key)
  return [...found.values()].slice(0, 30)
}

const some = (n: number, one: string) => `${n || 'no'} ${one}${n === 1 ? '' : 's'}`
export const countsOf = ({ comments, changes }: Pick<Ticket, 'comments' | 'changes'>) => `${some(comments, 'comment')} and ${some(changes, 'change')}`
