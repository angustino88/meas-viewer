/** What limits the sharing of an entry, as the server has found it. See backend/app/knowledge/publication.py */
export type Finding = { kind: string; mode: 'review' | 'local'; text: string; part: number | null }
/** A word of the administrators */
export type Term = { text: string; mode: 'review' | 'local' }

export const WORD_MODES = { review: 'Require approval', local: 'Workspace only' }

const STATES: Record<string, string> = { published: '', review: 'awaiting review', local: 'workspace only' }
export const stateOf = (state: string) => STATES[state] ?? state

/** A confirmed case does not have to say that somebody has reported it, or that signals have shown it. */
export const trustOf = (validation: string) => validation.replace(/^(.+) · (?:Reported case|Shown by signals)$/, '$1')

const LEVELS = ['Unchecked AI text', 'Reported case', 'Shown by signals', 'Confirmed cause', 'Confirmed cause', 'Checked by an expert']
/** How well a case is proved. null: it is not shared, so others have said nothing about it */
export const levelOf = (level: number | null, recordings: number) =>
  recordings > 1 && level !== 5 ? `Confirmed in ${recordings} recordings` : level === null ? recordings ? 'Confirmed cause' : '' : LEVELS[level] ?? ''

type Tried = { solved: number; unsolved: number; own?: string | null; back?: boolean }
/** What teams have said about the fix, or nothing. When the problem came back, nothing else counts. */
export function triedOf({ solved, unsolved, own, back }: Tried) {
  if (back) return 'the problem came back'
  const here = own ? `the fix ${own === 'worked' ? 'worked' : 'did not work'} for its team` : ''
  return [here, others(solved, unsolved)].filter(Boolean).join(', ')
}

function others(solved: number, unsolved: number) {
  const teams = (n: number) => `${n} other ${n === 1 ? 'team' : 'teams'}`
  if (!solved) return unsolved ? `the fix did not help ${teams(unsolved)}` : ''
  return `the fix helped ${teams(solved)}${unsolved ? `, and not ${unsolved}` : ''}`
}

const ENOUGH = 5
/** A share with what it was counted of. A percentage of three says nothing. */
export const shareOf = (n: number, of: number) => !of ? '–' : of < ENOUGH ? `${n} of ${of}` : `${Math.round((100 * n) / of)} % (${n} of ${of})`

/** How long half of them took at most */
export function tookOf(hours: number | null, of: number) {
  if (hours === null || of < ENOUGH) return of ? `Too few (${of})` : '–'
  const [n, unit] = hours < 1 ? [Math.max(1, Math.round(hours * 60)), 'min'] : hours < 48 ? [Math.round(hours), 'h'] : [Math.round(hours / 24), 'days']
  return `${n} ${unit} (half of ${of})`
}

/** Each kind once, for a list */
export const about = (found: Finding[]) => [...new Set(found.map((x) => x.kind))].join(', ')

/** The passage to open. The first one is on the screen already, and a title has none. */
export const partOf = (x: Finding) => x.part || null
