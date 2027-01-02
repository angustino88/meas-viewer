import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { ApiError, api } from '../../api/client'
import type { Ticket } from '../../api/types'
import { Choice } from '../../shared/Choice'
import { Dialog, Icon, IconButton, Notice } from '../../shared/ui'
import { openTokens, useJira, useRefreshTokens } from '../account/MyTokens'
import { useSpaces } from '../spaces/spaces'
import { useAssistant } from './assistant'
import { TicketIssues } from './TicketIssues'
import { TicketBadge, TicketStatus } from './TicketBadge'
import { countsOf, questionWith, linkedWith, MOST_TICKETS, questionAfter } from './ticket'

/** Everybody can read the questions in the examples, so a ticket must not be there. */
const useExamples = (workspace: string | null) => !!useSpaces().data?.find((w) => w.id === workspace)?.examples

/** The tickets that the next question has, if it can have some. One that was typed and not read yet counts too. */
export function useTickets(workspace: string | null): string[] {
  const read = useAssistant((s) => s.tickets)
  const typed = useAssistant((s) => s.ticket).trim()
  const jira = useJira()
  const examples = useExamples(workspace)
  if (!jira.available || !jira.ready || examples) return []
  return typed && read.length < MOST_TICKETS ? [...read, typed] : read
}

const queryKey = (urls: string[]) => ['tickets', ...urls]

/** The tickets of Jira that the next question is about. A person can read them here before they go to the AI. */
export function TicketChoice({ workspace, disabled }: { workspace: string | null; disabled: boolean }) {
  const jira = useJira()
  const examples = useExamples(workspace)
  const client = useQueryClient()
  const typed = useAssistant((s) => s.ticket)
  const urls = useAssistant((s) => s.tickets)
  const refresh = useRefreshTokens()
  const [open, setOpen] = useState('')
  // The tickets share the room that there is for them, so the texts can change with each one more or less.
  const texts = useQuery({ queryKey: queryKey(urls), queryFn: () => api.tickets(urls), enabled: urls.length > 0, staleTime: Infinity, placeholderData: keepPreviousData })
  const chosen = urls.length ? (texts.data ?? []).filter((x) => urls.includes(x.url)) : []
  // With other tickets, the list of their issues is another one.
  const choose = (now: Ticket[]) => useAssistant.setState(({ question, issues }) => ({ tickets: now.map((x) => x.url), issues: null, question: questionAfter(issues?.chosen.length ? questionWith(question, issues.chosen, [], chosen) : question, chosen, now) }))
  const read = useMutation({
    mutationFn: ({ text }: { text: string; typed: boolean }) => api.tickets([...urls, text]),
    onSuccess: (found, { text, typed }) => {
      if (typed && useAssistant.getState().ticket !== text) return // somebody has typed on
      client.setQueryData(queryKey(found.map((x) => x.url)), found)
      choose(found)
      if (typed) useAssistant.setState({ ticket: '' })
    },
    // The token is gone or not right any more, so the field for it is shown again.
    onError: (e) => { if (e instanceof ApiError && e.status === 409) refresh() },
  })
  if (!jira.available) return null
  const blocked = disabled || read.isPending
  const start = () => { if (typed.trim() && !blocked) read.mutate({ text: typed, typed: true }) }
  const linked = linkedWith(chosen)
  const shown = chosen.find((x) => x.url === open)
  const error = read.error ?? texts.error
  return (
    <div className="ask-setting">
      <span className="ask-label"><Icon name="ticket" /> Jira ticket</span>
      <div>
        {examples ? <span className="muted small">Not available in the examples, because questions are visible to everyone here.</span>
          : !jira.possible.length ? <span className="muted small">Not possible here: the Jira of this server does not use HTTPS.</span>
          : !jira.ready ? <button type="button" onClick={() => openTokens(jira.possible[0])}><Icon name="lock" /> Enter your Jira token to use tickets</button>
          : (
            <>
              {urls.map((url) => {
                const x = chosen.find((y) => y.url === url)
                const key = x?.key ?? url.split('/').at(-1)!
                return (
                  <div key={url} className="ticket">
                    {x ? <TicketBadge ticket={x} link /> : <span className="ticket-key">{key}</span>}
                    <span className="ticket-title" title={x?.title}>{x?.title}</span>
                    <IconButton icon="close" label={urls.length > 1 ? `Ask without ${key}` : 'Ask without this ticket'} disabled={blocked} onClick={() => { read.reset(); if (chosen.length === urls.length) choose(chosen.filter((y) => y.url !== url)); else useAssistant.setState({ tickets: urls.filter((y) => y !== url), issues: null }) }} />
                    {x && (
                      <div className="ticket-about">
                        <TicketStatus ticket={x} />
                        <span className="muted small">{countsOf(x)}</span>
                        <button type="button" className="link small" title="The exact text sent to the AI" aria-label={urls.length > 1 ? `Content of ${key} sent to the AI` : undefined} disabled={texts.isPlaceholderData} onClick={() => setOpen(url)}>Content sent to the AI</button>
                      </div>
                    )}
                  </div>
                )
              })}
              {chosen.length > 0 && chosen.length === urls.length && <TicketIssues key={urls.join()} tickets={chosen} disabled={blocked || texts.isPlaceholderData} />}
              {urls.length < MOST_TICKETS && (
                <>
                  <div className="ask-field">
                    <input aria-label={urls.length ? 'Another Jira ticket' : 'Jira ticket'} title="The assistant begins with this ticket: its description, history and comments" autoComplete="off" spellCheck={false} maxLength={2000} placeholder={urls.length ? 'Another ticket' : 'ABC-123, or its link'} value={typed} disabled={disabled}
                      onChange={(e) => { useAssistant.setState({ ticket: e.target.value }); read.reset() }} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); start() } }} />
                    <button type="button" disabled={blocked || !typed.trim()} onClick={start}>{read.isPending ? 'Reading it…' : 'Read the ticket'}</button>
                  </div>
                  {linked.length > 0 && <Choice adds icon="plus" label="Add a linked ticket" title="Tickets that Jira links with this one, or that are named in its text. The assistant only reads those that you add." empty="Add a linked ticket" disabled={blocked}
                    options={linked.map((x) => ({ id: x.url, title: x.key, about: x.title || 'Named in the text', tag: x.status || undefined }))} onPick={(text) => read.mutate({ text, typed: false })} />}
                </>
              )}
            </>
          )}
        {error && <Notice tone="error">{error.message}{error instanceof ApiError && error.status === 409 && <> <button type="button" className="link" onClick={() => openTokens()}>My tokens</button></>}</Notice>}
      </div>
      <Dialog title="Content sent to the AI" className="ticket-dialog" open={!!shown} onClose={() => setOpen('')}>
        {shown && <><div className="ticket-links"><TicketBadge ticket={shown} link /><span className="ticket-title">{shown.title}</span><TicketStatus ticket={shown} /></div><p className="muted">The AI receives this text, with {countsOf(shown)}. Pictures and other attachments are not sent.{urls.length > 1 && ' The tickets share the room that there is, so a long text can be shorter than with one ticket.'}</p><pre>{shown.text}</pre></>}
      </Dialog>
    </div>
  )
}
