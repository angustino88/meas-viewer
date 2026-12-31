/** What limits the sharing of an entry, as the server has found it. See backend/app/services/publication.py */
export type Finding = { kind: string; mode: 'review' | 'local'; text: string; part: number | null }
/** A word of the administrators */
export type Term = { text: string; mode: 'review' | 'local' }

export const WORD_MODES = { review: 'Require approval', local: 'Workspace only' }

const STATES: Record<string, string> = { published: '', review: 'awaiting review', local: 'workspace only' }
export const stateOf = (state: string) => STATES[state] ?? state

/** A confirmed case does not have to say that somebody has reported it. */
export const trustOf = (validation: string) => validation.replace(/^(Confirmed [^·]*) · Reported case$/, '$1')

/** Each kind once, for a list */
export const about = (found: Finding[]) => [...new Set(found.map((x) => x.kind))].join(', ')

/** The passage to open. The first one is on the screen already, and a title has none. */
export const partOf = (x: Finding) => x.part || null
