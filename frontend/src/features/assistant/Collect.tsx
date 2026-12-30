import { type QueryClient, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { Analysis, AskBack, KnowledgeEntry, Lesson } from '../../api/types'
import { Icon, IconButton, Notice } from '../../shared/ui'
import { useSpaces } from '../spaces/spaces'
import { asks, enough } from './asking'
import { openAnswer } from './assistant'
import { KnowledgeDialog } from './KnowledgeDialog'
import { Similar } from './Similar'

/** What people say with one click. Few of them fill in a form after their problem is solved, so the server writes the case, and people only have to read it. */

const ASKED = ['ask-back']

/** After something was saved in the knowledge. `id`: this entry */
export const refresh = (client: QueryClient, id?: string) => Promise.all([
  ...['knowledge', 'analysis', 'analyses', 'checks', 'measurements'].map((key) => client.invalidateQueries({ queryKey: [key] })),
  ...(id ? [client.invalidateQueries({ queryKey: ['knowledge-entry', id] })] : []),
])

/** What it was. `cause`: the number of a cause of this answer, or null when it was something else, which was `said` */
export function useConfirm(workspace: string, analysis: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ cause, said }: { cause: number | null; said: string }) => api.confirmAnswer(workspace, analysis, { cause_number: cause, said }),
    onSuccess: (entry) => { enough(); void client.invalidateQueries({ queryKey: ASKED }); return refresh(client, entry.id) },
  })
}

/** `undo`: only directly after the click. Later, people delete the case where they read it. */
export function ConfirmedCase({ entry, open, undone }: { entry: { id: string; title: string }; open: (() => void) | null; undone: (() => void) | null }) {
  const client = useQueryClient()
  const undo = useMutation({ mutationFn: () => api.removeKnowledge(entry.id), onSuccess: () => { undone?.(); return refresh(client) } })
  return (
    <>
      See the case {open ? <button type="button" className="link" onClick={open}>{entry.title}</button> : entry.title}
      {undone && <> · <button type="button" className="link" title="Deletes the case again" disabled={undo.isPending} onClick={() => undo.mutate()}>Undo</button></>}
      {undo.error && <span className="error-text"> {undo.error.message}</span>}
    </>
  )
}

/** A few words are enough. `said`: what somebody has already written about it in the conversation */
export function SomethingElse({ label, said = '', busy, save }: { label: string; said?: string; busy: boolean; save: (text: string) => void }) {
  const [text, setText] = useState(said)
  return (
    <form className="cause-other" onSubmit={(e: FormEvent) => { e.preventDefault(); if (text.trim() && !busy) save(text.trim()) }}>
      <label>{label}<input maxLength={2000} placeholder="For example: the tire was worn, a new one has helped" value={text} onChange={(e) => setText(e.target.value)} /></label>
      <button type="submit" disabled={!text.trim() || busy}>Save</button>
    </form>
  )
}

/** Rules and terms that the answer has proposed. `edit`: this person can decide on them */
export function Lessons({ workspace, x, edit, open }: { workspace: string; x: Pick<Analysis, 'id' | 'result'>; edit: boolean; open: ((id: string) => void) | null }) {
  const list = x.result?.learned ?? []
  if (!list.length) return null
  return <ul className="lessons">{list.map((of, n) => <LessonRow key={n} workspace={workspace} analysis={x.id} number={n} of={of} edit={edit} open={open} />)}</ul>
}

export function LessonRow({ workspace, analysis, number, of, edit, open, about }: { workspace: string; analysis: string; number: number; of: Pick<Lesson, 'kind' | 'title' | 'text'> & Partial<Lesson>; edit: boolean; open: ((id: string) => void) | null; about?: string }) {
  const client = useQueryClient()
  const say = useMutation({ mutationFn: (keep: boolean | null) => api.decideLesson(workspace, analysis, number, keep), onSuccess: () => refresh(client) })
  const answer = say.data ? say.data.answer : (of.answer ?? null), entry = say.data?.entry
  return (
    <li className={answer === 'no' ? 'refused' : ''}>
      <div>
        <b>{of.title}</b> <span className="tag">{of.kind === 'term' ? 'Term' : 'Rule'}</span>{of.domain && <> <span className="tag" title="The part of the vehicle that it is about. You can change it after you have kept it">{of.domain}</span></>}
        <p className="lines">{of.text}</p>
        {(!!of.evidence?.length || about) && <p className="muted small">{of.evidence?.length ? `Shown by ${of.evidence.join(', ')}` : `From the question: ${about}`}</p>}
        {edit && !answer && <Similar workspace={workspace} title={of.title} text={of.text} open={open} />}
        {say.error && <Notice tone="error">{say.error.message}</Notice>}
      </div>
      {answer === 'kept' ? <span className="lesson-said"><Icon name="check" size={14} /> Kept {entry && open && <button type="button" className="link" onClick={() => open(entry)}>Read it</button>}</span>
        : !edit ? null : answer === 'no' ? <span className="lesson-said muted">Not kept <button type="button" className="link" disabled={say.isPending} onClick={() => say.mutate(null)}>Undo</button></span> : (
          <span className="lesson-said">
            <button type="button" title="Saves it in the knowledge, so that the assistant uses it from now on" disabled={say.isPending} onClick={() => say.mutate(true)}><Icon name="check" size={14} /> Keep</button>
            <button type="button" title="It is wrong, or it does not help with other recordings" disabled={say.isPending} onClick={() => say.mutate(false)}><Icon name="close" size={14} /> No</button>
          </span>
        )}
    </li>
  )
}

/** Asks for the real cause of an earlier problem, which people often only know days later. One question, and then none for some hours. `openNow`: the open recording */
export function AskBackCard({ openNow = '' }: { openNow?: string }) {
  const [quiet] = useState(() => !asks())
  const { data } = useQuery({ queryKey: ASKED, queryFn: api.askBack, staleTime: 600_000, retry: false, enabled: !quiet })
  const [asked, setAsked] = useState<AskBack | null>(null) // stays while the thanks are read
  const [closed, setClosed] = useState(false)
  const x = asked ?? data
  return x && !closed && !quiet ? <Asked key={x.id} x={x} openNow={openNow} answered={(on) => setAsked(on ? x : null)} close={() => { enough(); setClosed(true) }} /> : null
}

function Asked({ x, openNow, answered, close }: { x: AskBack; openNow: string; answered: (on: boolean) => void; close: () => void }) {
  const client = useQueryClient()
  const [saved, setSaved] = useState<KnowledgeEntry | null>(null)
  const [reading, setReading] = useState<string | null>(null)
  const space = { id: x.workspace_id, name: useSpaces().data?.find((w) => w.id === x.workspace_id)?.name ?? 'this workspace' }
  const confirm = useConfirm(x.workspace_id, x.id)
  const later = useMutation({ mutationFn: (never: boolean) => api.askLater(x.workspace_id, x.id, never), onSuccess: () => { close(); void client.invalidateQueries({ queryKey: ASKED }); return refresh(client) } })
  const busy = confirm.isPending || later.isPending
  const failed = confirm.error ?? later.error
  const say = (cause: number | null, said: string) => { answered(true); confirm.mutate({ cause, said }, { onSuccess: setSaved, onError: () => answered(false) }) }
  const { measurement_id: there } = x
  const day = new Date(x.created_at).toLocaleDateString('en-GB', { dateStyle: 'medium' })
  return (
    <section className="ask-back" aria-label="What was it?">
      {saved ? (
        <p role="status"><Icon name="check" size={14} /> <b>Thank you.</b> The assistant can use it from now on. <ConfirmedCase entry={saved} open={() => setReading(saved.id)} undone={close} /></p>
      ) : (
        <>
          <header>
            <Icon name="question" />
            <p><b>What was it?</b> <span className="muted">You have asked about {x.filename} on {day}. Do you know the cause now? One click is enough.</span></p>
            <IconButton icon="close" label="Ask me later" onClick={close} />
          </header>
          <p className="lines">{there ? <button type="button" className="link" title="Open the recording with this answer" onClick={() => openAnswer(there, x.id, openNow)}>{x.question}</button> : <b>{x.question}</b>}</p>
          <div className="ask-back-causes">{x.causes.map((c) => <button key={c.number} type="button" disabled={busy} onClick={() => say(c.number, x.said)}>{c.title}</button>)}</div>
          <SomethingElse label={x.causes.length ? 'It was something else' : 'It was'} said={x.said} busy={busy} save={(text) => say(null, text)} />
          <p className="ask-back-later">
            <button type="button" className="link" title="Meadas asks again in a week" disabled={busy} onClick={() => later.mutate(false)}>Not known yet</button>
            <button type="button" className="link" title="For a question that was not about a problem. Meadas does not ask about it again" disabled={busy} onClick={() => later.mutate(true)}>There is nothing to say</button>
          </p>
          {failed && <Notice tone="error">{failed.message}</Notice>}
        </>
      )}
      <KnowledgeDialog space={space} edit open={!!reading} onClose={() => setReading(null)} start={reading ? { show: 'entry', id: reading } : undefined} />
    </section>
  )
}
