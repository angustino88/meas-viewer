import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { KnowledgeEntry, KnowledgeInput, KnowledgeKind, Passage } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Dialog, Icon, IconButton, Notice, Spinner } from '../../shared/ui'

/** What the window shows: all entries, one of them, or a form for a case or a rule. */
export type KnowledgeView =
  | { show: 'list' }
  | { show: 'entry'; id: string; part?: number }
  | { show: 'form'; old?: KnowledgeEntry; fill: KnowledgeInput }

const KINDS: Record<KnowledgeKind, string> = { document: 'Document', case: 'Case', rule: 'Rule' }
const LIST: KnowledgeView = { show: 'list' }
const MOST_SHOWN = 200
const date = (text: string) => new Date(text).toLocaleDateString('en-GB', { dateStyle: 'medium' })
const factsOf = (x: KnowledgeEntry) => [KINDS[x.kind], x.pages && `${formatCount(x.pages)} page${x.pages === 1 ? '' : 's'}`, x.by, date(x.updated_at)].filter(Boolean).join(' · ')
const placeOf = ({ page, heading }: Passage) => [page && `Page ${page}`, heading].filter(Boolean).join(' · ')

/** Documents, solved cases and rules of a workspace. Everybody there can read them, and who can edit can change them. */
export function KnowledgeDialog({ space, edit, open, onClose, start = LIST }: { space: { id: string; name: string }; edit: boolean; open: boolean; onClose: () => void; start?: KnowledgeView }) {
  return (
    <Dialog title={`Knowledge of “${space.name}”`} open={open} onClose={onClose} className="knowledge-dialog">
      <Content space={space.id} edit={edit} start={start} />
    </Dialog>
  )
}

function Content({ space, edit, start }: { space: string; edit: boolean; start: KnowledgeView }) {
  const [view, setView] = useState(start)
  const [text, setText] = useState('') // of the search, which is still there after an entry was read
  const back = () => setView(LIST)
  return (
    <>
      {view.show !== 'list' && <button type="button" className="link small" onClick={back}><Icon name="back" size={13} /> All entries</button>}
      {view.show === 'list' ? <List space={space} edit={edit} text={text} setText={setText} go={setView} />
        : view.show === 'entry' ? <Entry key={view.id} id={view.id} part={view.part} edit={edit} go={setView} />
          : <Form space={space} old={view.old} fill={view.fill} done={(x) => setView({ show: 'entry', id: x.id })} />}
    </>
  )
}

function List({ space, edit, text, setText, go }: { space: string; edit: boolean; text: string; setText: (text: string) => void; go: (view: KnowledgeView) => void }) {
  const client = useQueryClient()
  const [wanted, setWanted] = useState(text.trim())
  useEffect(() => { const timer = setTimeout(() => setWanted(text.trim()), 250); return () => clearTimeout(timer) }, [text])
  const all = useQuery({ queryKey: ['knowledge', space], queryFn: () => api.knowledge(space), staleTime: 0 })
  const found = useQuery({ queryKey: ['knowledge', space, 'search', wanted], queryFn: () => api.searchKnowledge(space, wanted), enabled: !!wanted, staleTime: 0, placeholderData: keepPreviousData })
  const refresh = () => client.invalidateQueries({ queryKey: ['knowledge', space] })
  const add = useMutation({
    mutationFn: async (files: File[]) => {
      const failed: string[] = []
      for (const file of files) await api.addDocument(space, file).catch((e: Error) => failed.push(`${file.name}: ${e.message}`))
      if (failed.length) throw new Error(failed.join('\n'))
      return files.length
    },
    onSettled: refresh,
  })
  const choose = () => {
    const input = Object.assign(document.createElement('input'), { type: 'file', multiple: true, accept: '.pdf,.docx,.md,.txt' })
    input.onchange = () => { if (input.files?.length) add.mutate([...input.files]) }
    input.click()
  }
  const error = all.error ?? (wanted ? found.error : null)
  const searching = !!text.trim()
  return (
    <>
      <p className="muted small">What people here know about their vehicles: specifications, solved cases and limits. Everybody in this workspace can search it. The assistant looks into it too, and names its sources.</p>
      <div className="learned-tools">
        <input type="search" aria-label="Search the knowledge" placeholder="Search, for example: battery voltage at cold start" value={text} onChange={(e) => setText(e.target.value)} />
        {edit && (
          <>
            <button type="button" title="PDF, Word (.docx), Markdown or text. Only the text is kept, not the file" disabled={add.isPending} onClick={choose}><Icon name="upload" /> Add documents</button>
            <button type="button" title="A problem that was solved: how it was noticed, its cause and the fix" onClick={() => go({ show: 'form', fill: { kind: 'case', title: '' } })}><Icon name="plus" /> New case</button>
            <button type="button" title="What must be true, such as a limit" onClick={() => go({ show: 'form', fill: { kind: 'rule', title: '' } })}><Icon name="plus" /> New rule</button>
          </>
        )}
      </div>
      {add.isPending && <Spinner label={`Reading ${add.variables.length === 1 ? add.variables[0]!.name : `${add.variables.length} documents`}`} />}
      {add.isSuccess && <p className="muted small" role="status">{add.data === 1 ? 'The document was added.' : `${add.data} documents were added.`}</p>}
      {add.error && <Notice tone="error"><span className="lines">{add.error.message}</span></Notice>}
      {error && <Notice tone="error">{error.message}</Notice>}
      {searching ? (
        <>
          {!found.data && !found.error && <Spinner label="Searching" />}
          {found.data?.length === 0 && <p className="empty">Nothing has these words.</p>}
          {!!found.data?.length && (
            <ul className="knowledge-list">
              {found.data.map((x) => (
                <li key={`${x.entry.id}/${x.number}`}>
                  <button type="button" className="entry" onClick={() => go({ show: 'entry', id: x.entry.id, part: x.number })}>
                    <b>{x.entry.title}</b> <span className="muted small">{[KINDS[x.entry.kind], placeOf(x)].filter(Boolean).join(' · ')}</span>
                    <span className="small excerpt">{x.text}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      ) : (
        <>
          {!all.data && !all.error && <Spinner label="Loading" />}
          {all.data?.length === 0 && <p className="empty">{edit ? 'Nothing is here yet. Add a specification or a test report, or write down the first case.' : 'Nothing is here yet.'}</p>}
          {!!all.data?.length && (
            <ul className="knowledge-list">
              {all.data.slice(0, MOST_SHOWN).map((x) => (
                <li key={x.id}>
                  <button type="button" className="entry" onClick={() => go({ show: 'entry', id: x.id })}><b>{x.title}</b> <span className="muted small">{factsOf(x)}</span></button>
                </li>
              ))}
            </ul>
          )}
          {(all.data?.length ?? 0) > MOST_SHOWN && <p className="muted small">The first {MOST_SHOWN} of {formatCount(all.data!.length)}. Search for the others.</p>}
        </>
      )}
    </>
  )
}

function Entry({ id, part, edit, go }: { id: string; part?: number; edit: boolean; go: (view: KnowledgeView) => void }) {
  const client = useQueryClient()
  const wanted = useRef<HTMLElement>(null)
  const { data: x, error } = useQuery({ queryKey: ['knowledge-entry', id], queryFn: () => api.readKnowledge(id), staleTime: 0 })
  const there = !!x
  useEffect(() => { void wanted.current?.scrollIntoView({ block: 'center' }) }, [there]) // some browsers return a promise
  const refresh = () => Promise.all([client.invalidateQueries({ queryKey: ['knowledge'] }), client.invalidateQueries({ queryKey: ['knowledge-entry', id] })])
  const rename = useMutation({ mutationFn: (title: string) => api.renameDocument(id, title), onSuccess: refresh })
  const remove = useMutation({ mutationFn: () => api.removeKnowledge(id), onSuccess: () => { go(LIST); return client.invalidateQueries({ queryKey: ['knowledge'] }) } })
  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!x) return <Spinner label="Loading" />
  const { recording, text, ...of } = x.details
  function change() {
    if (x!.kind === 'document') {
      const title = prompt('Title of this document', x!.title)?.trim()
      if (title && title !== x!.title) rename.mutate(title)
    } else go({ show: 'form', old: x, fill: { kind: x!.kind, title: x!.title, text, ...of } })
  }
  const problem = rename.error ?? remove.error
  return (
    <article className="knowledge-entry">
      <header>
        <h3>{x.title}</h3>
        {edit && <IconButton icon="edit" label={x.kind === 'document' ? 'Change the title' : `Change this ${x.kind}`} disabled={rename.isPending} onClick={change} />}
        {edit && <IconButton icon="trash" label={`Delete this ${x.kind}`} disabled={remove.isPending} onClick={() => { if (confirm(`Delete “${x.title}” for everyone in this workspace?`)) remove.mutate() }} />}
      </header>
      <p className="muted small">{factsOf(x)}{x.filename && ` · ${x.filename}`}{recording && <> · found in <a href={`#/m/${recording.id}`}>{recording.filename}</a></>}</p>
      {problem && <Notice tone="error">{problem.message}</Notice>}
      <div className="text">
        {x.kind === 'document' ? x.parts.map((p) => (
          <section key={p.number} ref={p.number === part ? wanted : undefined} className={p.number === part ? 'wanted' : ''}>
            {placeOf(p) && <h4 className="muted small">{placeOf(p)}</h4>}
            <p className="lines">{p.text}</p>
          </section>
        )) : x.kind === 'rule' ? <p className="lines">{text}</p>
          : ([['Symptom', of.symptom], ['Cause', of.cause], ['Fix', of.fix]] as const).filter(([, words]) => words).map(([name, words]) => <section key={name}><h4 className="muted small">{name}</h4><p className="lines">{words}</p></section>)}
      </div>
    </article>
  )
}

function Form({ space, old, fill, done }: { space: string; old?: KnowledgeEntry; fill: KnowledgeInput; done: (x: KnowledgeEntry) => void }) {
  const client = useQueryClient()
  const [now, setNow] = useState(fill)
  const save = useMutation({
    mutationFn: () => api.saveKnowledge(space, now, old?.id),
    onSuccess: async (x) => { await Promise.all([client.invalidateQueries({ queryKey: ['knowledge'] }), client.invalidateQueries({ queryKey: ['knowledge-entry', x.id] })]); done(x) },
  })
  const field = (key: 'symptom' | 'cause' | 'fix' | 'text', label: string, placeholder: string, rows = 3) => (
    <label>{label}<textarea rows={rows} maxLength={10_000} placeholder={placeholder} value={now[key] ?? ''} onChange={(e) => setNow({ ...now, [key]: e.target.value })} /></label>
  )
  const filled = now.title.trim() && (now.kind === 'rule' ? now.text?.trim() : now.symptom?.trim() || now.cause?.trim() || now.fix?.trim())
  return (
    <form className="knowledge-form" onSubmit={(e: FormEvent) => { e.preventDefault(); if (filled) save.mutate() }}>
      <h3>{old ? `Change this ${now.kind}` : now.kind === 'case' ? 'New case' : 'New rule'}</h3>
      <label>Title<input value={now.title} maxLength={200} placeholder={now.kind === 'case' ? 'Engine stalls at a cold start' : 'Voltage of the 12 V system'} onChange={(e) => setNow({ ...now, title: e.target.value })} /></label>
      {now.kind === 'case' ? (
        <>
          {field('symptom', 'Symptom', 'How the problem was noticed, and in which signals or messages')}
          {field('cause', 'Cause', 'What was really wrong')}
          {field('fix', 'Fix', 'What has helped')}
          {now.measurement_id && <p className="muted small">The case is linked to this recording. Please correct what the AI has written: the next analysis relies on it.</p>}
        </>
      ) : field('text', 'Rule', 'BatteryVoltage must stay above 9 V while EngineState is Cranking.', 5)}
      <footer>
        <span className="error-text" role="alert">{save.error?.message}</span>
        <button type="submit" className="primary" disabled={!filled || save.isPending}>Save</button>
      </footer>
    </form>
  )
}
