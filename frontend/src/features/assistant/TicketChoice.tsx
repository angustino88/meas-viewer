import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { ApiError, api } from '../../api/client'
import type { Ticket, TicketRow } from '../../api/types'
import { Dialog, IconButton, Notice } from '../../shared/ui'
import { openJiraToken, useJira } from '../account/JiraToken'
import { useSpaces } from '../spaces/spaces'
import { useAssistant } from './assistant'
import { countsOf, questionFor } from './ticket'

export const TicketLink = ({ ticket: { key, title, url } }: { ticket: TicketRow }) => <>Ticket <a href={url} target="_blank" rel="noopener noreferrer" title="Open it in Jira">{key}</a> {title}</>

/** Everybody can read the questions in the examples, so a ticket must not be there. */
const useExamples = (workspace: string | null) => !!useSpaces().data?.find((w) => w.id === workspace)?.examples

/** The ticket that the next question has, as typed, if it can have one */
export function useTicket(workspace: string | null): string {
  const typed = useAssistant((s) => s.ticket).trim()
  const jira = useJira()
  const examples = useExamples(workspace)
  return jira?.available && jira.own && !jira.own.outdated && !examples ? typed : ''
}

/** The ticket of Jira that the next question is about. A person can read it here before it goes to the AI. */
export function TicketChoice({ workspace, disabled }: { workspace: string | null; disabled: boolean }) {
  const jira = useJira()
  const examples = useExamples(workspace)
  const client = useQueryClient()
  const typed = useAssistant((s) => s.ticket)
  const [open, setOpen] = useState(false)
  const read = useMutation({
    mutationFn: (text: string) => api.ticket(text),
    onSuccess: (x, text) => {
      if (useAssistant.getState().ticket !== text) return // somebody has typed on
      useAssistant.setState(({ question }) => ({ ticket: x.key, question: question.trim() ? question : questionFor(x) }))
    },
    // The token is gone or not right any more, so the field for it is shown again.
    onError: (e) => { if (e instanceof ApiError && e.status === 409) void client.invalidateQueries({ queryKey: ['jira'] }) },
  })
  if (!jira?.available) return null
  const x: Ticket | undefined = read.data?.key === typed ? read.data : undefined
  const set = (ticket: string) => { useAssistant.setState({ ticket }); read.reset() }
  const start = () => { if (typed.trim() && !read.isPending) read.mutate(typed) }
  return (
    <div className="ask-setting">
      <span className="muted small">Jira ticket</span>
      <div>
        {examples ? <span className="muted small">Not in the examples, because everybody can read the questions here.</span>
          : !jira.allowed ? <span className="muted small">Not possible here: the Jira of this server does not use HTTPS.</span>
          : !jira.own || jira.own.outdated ? <button type="button" className="link small" onClick={openJiraToken}>Enter your token for Jira, to ask about a ticket</button>
          : x ? (
            <span className="ticket">
              <span><a href={x.url} target="_blank" rel="noopener noreferrer" title="Open it in Jira">{x.key}</a> {x.title}{x.status && <span className="muted small"> · {x.status}</span>}</span>
              <button type="button" className="link small" title="Exactly the text that the AI gets" onClick={() => setOpen(true)}>What the AI gets</button>
              <IconButton icon="close" label="Ask without this ticket" disabled={disabled} onClick={() => set('')} />
            </span>
          ) : (
            <>
              <input aria-label="Jira ticket" title="The assistant begins with this ticket: its description, history and comments" autoComplete="off" spellCheck={false} maxLength={2000} placeholder="ABC-123, or its link" value={typed} disabled={disabled}
                onChange={(e) => set(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); start() } }} />
              <button type="button" disabled={disabled || !typed.trim() || read.isPending} onClick={start}>{read.isPending ? 'Reading it…' : 'Read the ticket'}</button>
            </>
          )}
        {read.error && <Notice tone="error">{read.error.message}</Notice>}
      </div>
      <Dialog title={x ? `Ticket ${x.key}` : 'Ticket'} className="ticket-dialog" open={open && !!x} onClose={() => setOpen(false)}>
        {x && <><p className="muted">The AI gets this text, with {countsOf(x)}. It does not get pictures and other attachments.</p><pre>{x.text}</pre></>}
      </Dialog>
    </div>
  )
}
