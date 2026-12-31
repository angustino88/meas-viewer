import type { GraphLink, GraphTrust } from '../../api/types'

/** What can be a point of the graph, in the order of the list */
export const THINGS: Record<string, { one: string; many: string }> = {
  cause: { one: 'Cause', many: 'Causes' }, signal: { one: 'Signal', many: 'Signals' }, code: { one: 'Trouble code', many: 'Trouble codes' },
  symptom: { one: 'Symptom', many: 'Symptoms' },
  requirement: { one: 'Requirement', many: 'Requirements' }, fix: { one: 'Fix', many: 'Fixes' }, ticket: { one: 'Ticket', many: 'Tickets' },
  method: { one: 'Method', many: 'Methods' }, version: { one: 'Software', many: 'Software' },
  domain: { one: 'Domain', many: 'Domains' }, tag: { one: 'Tag', many: 'Tags' },
}
export const TRUST: Record<GraphTrust, string> = { confirmed: 'Confirmed', written: 'Written down', proposed: 'Only proposed', ruled_out: 'Ruled out' }
export const TRUST_WHY: Record<GraphTrust, string> = {
  confirmed: 'People have said that this was the cause', written: 'An entry of the knowledge says it',
  proposed: 'Only the assistant has said it, and nobody has confirmed it', ruled_out: 'People have said that it was not this',
}

/** What is seen in a recording is on the left, and what it means on the right. */
const LEFT = new Set(['symptom', 'signal', 'code', 'method', 'requirement', 'ticket'])
export const MOST_LINES = 9 // on each side of the picture. All of them are in the list below it
export const ROW = 42

export interface Placed extends GraphLink { side: 'left' | 'right'; y: number }

/** Where each point is in the picture: the strongest ones, with their kinds together */
export function placed(links: GraphLink[]): { points: Placed[]; height: number; hidden: number } {
  const sides = (['left', 'right'] as const).map((side) => {
    const all = links.filter((x) => LEFT.has(x.kind) === (side === 'left'))
    const best = [...all].sort((a, b) => b.weight - a.weight).slice(0, MOST_LINES)
    return { side, best: all.filter((x) => best.includes(x)) } // in the order of their kinds
  })
  const rows = Math.max(3, ...sides.map((x) => x.best.length))
  const points = sides.flatMap(({ side, best }) => best.map((x, i) => ({ ...x, side, y: (i + 0.5 + (rows - best.length) / 2) * ROW })))
  return { points, height: rows * ROW, hidden: links.length - points.length }
}

/** How thick a line is: between 1.5 and 5, compared with the strongest one */
export const width = (link: GraphLink, links: GraphLink[]) => 1.5 + (3.5 * link.weight) / Math.max(...links.map((x) => x.weight), 1e-9)

export const shortened = (text: string, most: number) => (text.length > most ? `${text.slice(0, most - 1).trimEnd()}…` : text)
