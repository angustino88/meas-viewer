import type { BoardRow, FeedbackKind, FeedbackNews, FeedbackPriority, FeedbackState } from '../../api/types'
import type { IconName } from '../../shared/ui'

/** `ask` is above the text field, so that administrators do not have to ask for the most important things. */
export const KINDS: Record<FeedbackKind, { label: string; icon: IconName; about: string; ask: string }> = {
  bug: { label: 'Bug', icon: 'bug', about: 'Something is wrong, or does not work', ask: 'What have you done, what has happened, and what did you expect?' },
  feature: { label: 'New feature', icon: 'star', about: 'Something that Meadas cannot do yet', ask: 'What do you want to do, and what do you need it for?' },
  improvement: { label: 'Improvement', icon: 'edit', about: 'Something that Meadas could do better', ask: 'What could be better, and how?' },
  support: { label: 'Support', icon: 'question', about: 'You have a question, or need help', ask: 'What do you need help with, and what have you tried?' },
}
/** The columns of the board, in this order. */
export const STATES: Record<FeedbackState, string> = { new: 'New', planned: 'Planned', active: 'In progress', done: 'Done', declined: 'Declined' }
export const PRIORITIES: Record<FeedbackPriority, string> = { high: 'High', normal: 'Normal', low: 'Low' }

export const entries = <K extends string, V>(record: Record<K, V>) => Object.entries(record) as [K, V][]
export const isClosed = (state: FeedbackState) => state === 'done' || state === 'declined'

export interface BoardFilter { search: string; kind: FeedbackKind | ''; who: string } // the ID of an administrator, 'nobody', or empty for all
export const NO_FILTER: BoardFilter = { search: '', kind: '', who: '' }

const ORDER: FeedbackPriority[] = ['high', 'normal', 'low']
/** What waits for an answer comes first. Then the most urgent and the oldest, or the last one that was closed. */
const compare = (a: BoardRow, b: BoardRow) =>
  Number(b.waiting) - Number(a.waiting)
  || (isClosed(a.state) ? b.updated_at.localeCompare(a.updated_at) : ORDER.indexOf(a.priority) - ORDER.indexOf(b.priority) || a.created_at.localeCompare(b.created_at))

export function columnsOf(rows: BoardRow[], { search, kind, who }: BoardFilter): { state: FeedbackState; rows: BoardRow[] }[] {
  const words = search.trim().toLowerCase().split(/\s+/)
  const found = rows.filter((x) => (!kind || x.kind === kind) && (!who || (x.assigned_to_id ?? 'nobody') === who)
    && words.every((word) => `${nameOf(x)} ${x.title} ${x.by} ${x.assigned_to ?? ''}`.toLowerCase().includes(word)))
  return entries(STATES).map(([state]) => ({ state, rows: found.filter((x) => x.state === state).sort(compare) }))
}

/** What people call a request. Not "#12", because that is a pull request on GitHub. */
export const nameOf = ({ number }: { number: number }) => `FB-${number}`
/** The name of a request when this is what somebody searches for: "fb-12", or only "12". */
export const nameIn = (search: string) => { const found = /^(?:fb-?)?(\d{1,9})$/i.exec(search.trim()); return found && nameOf({ number: Number(found[1]) }) }

/** A request is in the address with its name, so that people can send it to an administrator. */
export const addressOf = (board: boolean, name?: string) => `#/feedback${board ? '/board' : ''}${name ? `/${name}` : ''}`
export function readFeedback(hash: string): { board: boolean; name: string | null } | null {
  const found = /^#\/feedback(\/board)?(?:\/(FB-\d+))?$/.exec(hash)
  return found && { board: !!found[1], name: found[2] ?? null }
}

/** What is sent with the text. The server refuses a longer address, and a part of it would lead to another place. */
export const whereFrom = (hash: string, built: string, browser: string) => ({
  page: hash.startsWith('#/') && hash.length <= 500 ? hash : '',
  about: `Version of ${built.slice(0, 16).replace('T', ' ')} UTC. ${browser}`.slice(0, 500),
})

/** "2 of your requests updated, 3 to look at on the board", or nothing. */
export const newsText = ({ answers, board }: FeedbackNews) =>
  [answers && `${answers} of your requests updated`, board && `${board} to look at on the board`].filter(Boolean).join(', ')

// The same limits as in services/feedback.py.
export const PICTURES = ['image/png', 'image/jpeg', 'image/webp']
export const MOST_PICTURES = 5
const MOST_PICTURE_BYTES = 5_000_000

/** The pictures with the new ones, and why some of these are missing. */
export function addPictures(old: File[], added: File[]): { pictures: File[]; problem: string } {
  const right = added.filter((x) => PICTURES.includes(x.type)), small = right.filter((x) => x.size <= MOST_PICTURE_BYTES)
  const pictures = [...old, ...small].slice(0, MOST_PICTURES)
  const problem = right.length < added.length ? 'Only PNG, JPEG and WebP pictures can be added.'
    : small.length < right.length ? 'A picture can have 5 MB.'
    : old.length + small.length > MOST_PICTURES ? `You can add ${MOST_PICTURES} pictures at once.` : ''
  return { pictures, problem }
}
