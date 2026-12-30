import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { Ticket, TicketIssue } from '../../api/types'
import { Notice } from '../../shared/ui'
import { useAssistant } from './assistant'
import { MOST_LETTERS, questionWith } from './ticket'
import { TicketBadge } from './TicketBadge'

/** The AI lists what is wrong according to the tickets, and a person chooses what the question is about. */
export function TicketIssues({ tickets, disabled }: { tickets: Ticket[]; disabled: boolean }) {
  const issues = useAssistant((s) => s.issues)
  const [full, setFull] = useState(false)
  const keys = tickets.map((x) => x.key)
  const set = (now: TicketIssue[], found = issues?.found ?? []) => {
    const { question, issues } = useAssistant.getState()
    const next = questionWith(question, issues?.chosen ?? [], now, tickets)
    const fits = next.length <= MOST_LETTERS || next.length <= question.length
    setFull(!fits)
    if (fits) useAssistant.setState({ question: next, issues: { found, chosen: now } })
  }
  const find = useMutation({
    mutationFn: () => api.ticketIssues(keys),
    // Somebody can have taken a ticket out meanwhile, or asked the question.
    onSuccess: (found) => { if (useAssistant.getState().tickets.join() === keys.join()) set([], found) },
  })
  const several = tickets.length > 1
  const found = issues?.found ?? []
  return (
    <div className="ticket-issues">
      <div className="ticket-find">
        <button type="button" disabled={disabled || find.isPending} onClick={() => find.mutate()}>{find.isPending ? 'Finding the issues…' : 'Find the issues'}</button>
        <span className="muted small" role="status">{find.isPending ? 'The AI reads the text. This can take a minute.'
          : !issues ? `The AI gets the text of the ${several ? 'tickets' : 'ticket'} now, and lists what is wrong.`
          : found.length ? 'Choose what the question is about.' : `The AI has found no issue in the ${several ? 'tickets' : 'ticket'}.`}</span>
      </div>
      {find.error && <Notice tone="error">{find.error.message}</Notice>}
      {found.length > 0 && (
        <ul aria-label="Issues">
          {found.map((x, i) => (
            <li key={i}>
              <label>
                <input type="checkbox" checked={issues!.chosen.includes(x)} disabled={disabled || find.isPending} onChange={(e) => set(found.filter((y) => (y === x ? e.target.checked : issues!.chosen.includes(y))))} />
                <span>{several && <><TicketBadge ticket={tickets.find((y) => y.key === x.ticket)!} /> </>}{x.title}{x.solved && <> <span className="tag" title="The ticket says that this is solved">Solved</span></>}</span>
              </label>
            </li>
          ))}
        </ul>
      )}
      {full && <Notice tone="error">{`This does not fit into the question, which can have ${MOST_LETTERS} characters. Make the question shorter, or choose fewer issues.`}</Notice>}
    </div>
  )
}
