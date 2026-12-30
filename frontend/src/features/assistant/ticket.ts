import type { Ticket } from '../../api/types'

/** What most people want to know about a ticket. They can change it before they ask. */
export const questionFor = ({ key, title }: Pick<Ticket, 'key' | 'title'>) => `What is the cause of the problem in ${key}${title ? `, “${title}”` : ''}?`.slice(0, 2000)

const some = (n: number, one: string) => `${n || 'no'} ${one}${n === 1 ? '' : 's'}`
export const countsOf = ({ comments, changes }: Pick<Ticket, 'comments' | 'changes'>) => `${some(comments, 'comment')} and ${some(changes, 'change')}`
