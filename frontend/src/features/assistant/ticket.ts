import type { Ticket, TicketIssue, TicketRow } from '../../api/types'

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

export const MOST_LETTERS = 2000 // of a question
const several = (tickets: { key: string }[]) => tickets.length > 1
const lineOf = (x: TicketIssue, tickets: { key: string }[]) => (several(tickets) ? `${x.ticket}: ${x.title}` : x.title)
const introOf = (n: number, tickets: { key: string }[]) => `What is the cause of ${n > 1 ? 'these issues' : 'this issue'}${several(tickets) ? '' : ` in ${tickets[0]?.key}`}?`
const NUMBER = /^\s*\d+\. /

/** The question with these issues of the tickets as a list. What somebody has written stays above it. */
export function questionWith(question: string, before: TicketIssue[], now: TicketIssue[], tickets: Pick<TicketRow, 'key' | 'title'>[]): string {
  const old = new Set(before.map((x) => lineOf(x, tickets)))
  const own = question.split('\n').filter((x) => !(NUMBER.test(x) && old.has(x.replace(NUMBER, '').trim()))).join('\n').trim()
  const proposed = !own || [questionFor(tickets), introOf(1, tickets), introOf(2, tickets)].includes(own)
  if (!now.length) return proposed ? questionFor(tickets) : own
  return [proposed ? introOf(now.length, tickets) : own, ...now.map((x, i) => `${i + 1}. ${lineOf(x, tickets)}`)].join('\n')
}

/** Those that Jira links with the chosen ones, or that their texts name */
export function linkedWith(tickets: Ticket[]): Ticket['others'] {
  const found = new Map<string, Ticket['others'][number]>()
  for (const x of tickets.flatMap((x) => x.others)) if (!found.get(x.url)?.title) found.set(x.url, x)
  for (const x of tickets) found.delete(x.url)
  return [...found.values()].slice(0, 30)
}

const some = (n: number, one: string) => `${n || 'no'} ${one}${n === 1 ? '' : 's'}`
export const countsOf = ({ comments, changes }: Pick<Ticket, 'comments' | 'changes'>) => `${some(comments, 'comment')} and ${some(changes, 'change')}`
