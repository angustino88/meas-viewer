import type { TicketRow } from '../../api/types'
import { Icon } from '../../shared/ui'

/** The key of a ticket. With `link`, it opens the ticket in Jira. Inside of a button, it cannot have one. */
export function TicketBadge({ ticket: { key, title, url }, link = false }: { ticket: Pick<TicketRow, 'key' | 'title' | 'url'>; link?: boolean }) {
  const inside = <><Icon name="ticket" size={14} />{key}</>
  return link ? <a className="ticket-key" href={url} target="_blank" rel="noopener noreferrer" title={`Open ${key} in Jira`}>{inside}</a> : <span className="ticket-key" title={title}>{inside}</span>
}

/** In the words of this Jira. The color says whether somebody works on it, or whether it is done. */
export const TicketStatus = ({ ticket: { status, stage } }: { ticket: Pick<TicketRow, 'status' | 'stage'> }) => (status ? <span className={`tag ticket-status ${stage && `stage-${stage}`}`}>{status}</span> : null)

/** The tickets of a question that was asked */
export const TicketLinks = ({ tickets }: { tickets: TicketRow[] }) => (
  <ul className="ticket-links" aria-label={tickets.length > 1 ? 'Jira tickets' : 'Jira ticket'}>
    {tickets.map((x) => <li key={x.key}><TicketBadge ticket={x} link /><span className="ticket-title">{x.title}</span><span title="When the question was asked"><TicketStatus ticket={x} /></span></li>)}
  </ul>
)
