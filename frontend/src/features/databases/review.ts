import type { MessageDifference, ReviewMark } from '../../api/types'
import type { ListRow } from './compare'
import type { NodeFilter } from './nodes'

// The review is on the server, for everybody in the workspace. A key says which difference is meant.

const LONGEST = 200 // on the server

/** Comments of a file can be long, and be a part of what has changed. */
export function shortKey(text: string): string {
  if (text.length <= LONGEST) return text
  let a = 0xdeadbeef, b = 0x41c6ce57
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i)
    a = Math.imul(a ^ c, 2654435761); b = Math.imul(b ^ c, 1597334677)
  }
  return `${text.slice(0, 180)}#${(a >>> 0).toString(16).padStart(8, '0')}${(b >>> 0).toString(16).padStart(8, '0')}`
}

/** The two messages that are compared. With another partner, there is something else to look at. */
export const messageKey = ({ before, after }: Pick<MessageDifference, 'before' | 'after'>) => `${before?.number ?? ''}-${after?.number ?? ''}`
export const reviewKey = (row: ListRow) => (row.group ? shortKey(`=${row.group.key}`) : messageKey(row.d))
/** Who looks at another node looks at other changes, so everything has to be reviewed again. */
export const nodeKey = (node: NodeFilter | null) => (node ? shortKey(`${node.role} ${node.name}`) : '')

export const dateOf = (at: string) => new Date(at).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })
/** "Bob Example: 3, Ann Example: 2", who has done the most first. */
export function perPerson(marks: ReviewMark[]): string {
  const counts = new Map<string, number>()
  for (const { by } of marks) counts.set(by, (counts.get(by) ?? 0) + 1)
  return [...counts].sort((a, b) => b[1] - a[1]).map(([name, n]) => `${name}: ${n}`).join(', ')
}
