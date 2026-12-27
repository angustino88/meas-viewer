import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { CaseTexts, Group, KnowledgeEntry, KnowledgeInput, KnowledgeKind, NamedSearch, OpenQuestion, Passage, StandardInput, StandardQuestion } from '../../api/types'
import { formatBytes, formatCount } from '../../shared/format'
import { Dialog, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { describeSearch, searchPanels } from '../checks/checks'
import { readTags } from '../files/folders'
import { applyPanels } from '../workspace/panels'
import { useLayout } from '../workspace/shortcuts'
import { Archive, Archived, type ArchiveSearch } from './Archive'
import { Overview } from './Overview'
import { Standard, StandardForm, TestResult } from './Standard'
import { choices, closeSending, type Filter, filtered, foldersOf, sendDocuments, stopSending, tagsIn, TYPES, usable, useSending } from './documents'
import { type PatternChoice, patternOfEvents } from './pattern'
import template from './knowledge-template.docx?url'

/** A document has a file instead of a text. */
type Fill = Omit<KnowledgeInput, 'kind'> & { kind: KnowledgeKind }
/** What the window shows: all entries, one of them, the overview, answers of deleted recordings, files that were chosen, what the knowledge could not answer, the standard questions, or a form. */
export type KnowledgeView =
  | { show: 'list'; kind?: KnowledgeKind }
  | { show: 'overview' }
  | { show: 'archive' }
  | { show: 'archived'; id: string }
  | { show: 'entry'; id: string; part?: number }
  | { show: 'add'; files: File[] }
  | { show: 'questions' }
  | { show: 'standard' }
  | { show: 'standard-form'; old?: StandardQuestion; fill: StandardInput }
  | { show: 'test'; id: string }
  | { show: 'form'; old?: KnowledgeEntry; fill: Fill; patterns?: PatternChoice[] }

const KINDS: Record<KnowledgeKind, string> = { document: 'Document', case: 'Case', rule: 'Rule', term: 'Term' }
export const MANY: Record<KnowledgeKind, string> = { document: 'Documents', case: 'Cases', rule: 'Rules', term: 'Terms' }
const CASE: [keyof CaseTexts, string][] = [['symptom', 'Symptom'], ['cause', 'Cause'], ['proof', 'How it was proved'], ['not_it', 'What it was not'], ['fix', 'Fix'], ['lesson', 'Lesson learned']]
const NONE: Group[] = []
const LIST: KnowledgeView = { show: 'list' }
const MOST_SHOWN = 200
const MOST_FAILED = 20
export const count = (n: number, one: string, more = `${one}s`) => `${formatCount(n)} ${n === 1 ? one : more}`
export const date = (text: string) => new Date(text).toLocaleDateString('en-GB', { dateStyle: 'medium' })
export const factsOf = (x: KnowledgeEntry) => [KINDS[x.kind], x.pages && `${formatCount(x.pages)} page${x.pages === 1 ? '' : 's'}`, x.by, date(x.updated_at)].filter(Boolean).join(' · ')
const placeOf = ({ page, heading }: Passage) => [page && `Page ${page}`, heading].filter(Boolean).join(' · ')

/** Documents, solved cases, rules and terms of a workspace. Everybody there can read them, and who can edit can change them. */
export function KnowledgeDialog({ space, edit, open, onClose, start = LIST, recording = '', groups = NONE }: { space: { id: string; name: string }; edit: boolean; open: boolean; onClose: () => void; start?: KnowledgeView; recording?: string; groups?: Group[] }) {
  return (
    <Dialog title={`Knowledge of “${space.name}”`} open={open} onClose={onClose} className="knowledge-dialog">
      <Content space={space.id} edit={edit} start={start} recording={recording} groups={groups} close={onClose} />
    </Dialog>
  )
}

/** The pattern of a case in the panel Events of the open recording, already searched. */
export function showPattern(pattern: NamedSearch, groups: Group[]) {
  const missing = applyPanels(searchPanels(pattern), groups)
  if (missing.length) useLayout.setState({ notice: `Not found: ${missing.join(', ')}.` })
}

/** `recording`: the one that is open, if there is one, with its `groups` */
function Content({ space, edit, start, recording, groups, close }: { space: string; edit: boolean; start: KnowledgeView; recording: string; groups: Group[]; close: () => void }) {
  const [view, setView] = useState(start)
  const [text, setText] = useState('') // of the search, which is still there after an entry was read
  const [searched, setSearched] = useState<ArchiveSearch>({ text: '', outcome: null }) // the same in the archive
  const back = () => setView(LIST)
  const standard = () => setView({ show: 'standard' })
  return (
    <>
      {view.show === 'test' || view.show === 'standard-form' ? <button type="button" className="link small" onClick={standard}><Icon name="back" size={13} /> Standard questions</button>
        : view.show === 'archived' ? <button type="button" className="link small" onClick={() => setView({ show: 'archive' })}><Icon name="back" size={13} /> Archive</button>
          : view.show !== 'list' && <button type="button" className="link small" onClick={back}><Icon name="back" size={13} /> All entries</button>}
      {view.show === 'list' ? <List space={space} edit={edit} kind={view.kind} text={text} setText={setText} go={setView} />
        : view.show === 'overview' ? <Overview space={space} edit={edit} recording={recording} go={setView} close={close} />
        : view.show === 'archive' ? <Archive space={space} search={searched} setSearch={setSearched} go={setView} />
        : view.show === 'archived' ? <Archived key={view.id} id={view.id} edit={edit} go={setView} />
        : view.show === 'entry' ? <Entry key={view.id} id={view.id} part={view.part} edit={edit} go={setView} search={recording ? (pattern) => { close(); showPattern(pattern, groups) } : null} />
          : view.show === 'add' ? <Add space={space} files={view.files} done={back} />
            : view.show === 'questions' ? <Questions space={space} edit={edit} go={setView} />
              : view.show === 'standard' ? <Standard space={space} edit={edit} recording={recording} go={setView} />
                : view.show === 'standard-form' ? <StandardForm space={space} old={view.old} fill={view.fill} done={standard} />
                  : view.show === 'test' ? <TestResult space={space} id={view.id} edit={edit} />
                    : <Form space={space} old={view.old} fill={view.fill} patterns={view.patterns} recording={recording} groups={groups} done={(x) => setView({ show: 'entry', id: x.id })} />}
    </>
  )
}

function List({ space, edit, kind = null, text, setText, go }: { space: string; edit: boolean; kind?: KnowledgeKind | null; text: string; setText: (text: string) => void; go: (view: KnowledgeView) => void }) {
  const client = useQueryClient()
  const [wanted, setWanted] = useState(text.trim())
  const [filter, setFilter] = useState<Filter>({ tags: [], only: null, kind })
  const [chosen, setChosen] = useState<Set<string>>(new Set())
  useEffect(() => { const timer = setTimeout(() => setWanted(text.trim()), 250); return () => clearTimeout(timer) }, [text])
  const { data: summary } = useQuery({ queryKey: ['knowledge', space, 'summary'], queryFn: () => api.knowledgeSummary(space), staleTime: 0, refetchInterval: (q) => (q.state.data?.waiting ? 2000 : false) })
  const reading = summary?.waiting ?? 0
  const all = useQuery({ queryKey: ['knowledge', space, 'list'], queryFn: () => api.knowledge(space), staleTime: 0, refetchInterval: reading ? 10_000 : false })
  const found = useQuery({ queryKey: ['knowledge', space, 'search', wanted, filter.tags], queryFn: () => api.searchKnowledge(space, wanted, filter.tags), enabled: !!wanted, staleTime: 0, placeholderData: keepPreviousData })
  const busy = reading > 0
  useEffect(() => { if (!busy) void client.invalidateQueries({ queryKey: ['knowledge', space, 'list'] }) }, [busy, client, space])
  const { data: questions } = useQuestions(space)
  const { data: overview } = useOverview(space)
  const sending = useSending((s) => s.now?.running)
  const error = all.error ?? (wanted ? found.error : null)
  const searching = !!text.trim()
  const entries = all.data ?? []
  const shown = filtered(entries, filter)
  const marked = shown.filter((x) => chosen.has(x.id)) // what a filter hides is not changed
  const failed = entries.filter((x) => x.state === 'failed').length
  const outdated = entries.filter((x) => x.outdated).length
  const kinds = (Object.keys(KINDS) as KnowledgeKind[]).flatMap((x) => { const n = entries.filter((y) => y.kind === x).length; return n || filter.kind === x ? [{ kind: x, n }] : [] })
  const choose = (folder: boolean) => {
    const input = Object.assign(document.createElement('input'), { type: 'file', multiple: true, webkitdirectory: folder, accept: TYPES.join(',') })
    input.onchange = () => { if (input.files?.length) go({ show: 'add', files: [...input.files] }) }
    input.click()
  }
  const only = (what: 'outdated' | 'failed') => setFilter((x) => ({ ...x, only: x.only === what ? null : what }))
  const toggle = (id: string, on: boolean) => setChosen((now) => { const next = new Set(now); if (on) next.add(id); else next.delete(id); return next })
  return (
    <>
      <p className="muted small">What people here know about their vehicles: specifications, solved cases, limits and words. Everybody in this workspace can search it. The assistant looks into it too, and names its sources.</p>
      <div className="learned-tools">
        <input type="search" aria-label="Search the knowledge" placeholder="Search, for example: battery voltage at cold start" value={text} onChange={(e) => setText(e.target.value)} />
        {edit && (
          <>
            <button type="button" title="PDF, Word (.docx), Markdown or text. Only the text is kept, not the file" disabled={sending} onClick={() => choose(false)}><Icon name="upload" /> Add documents</button>
            <button type="button" title="All documents in a folder of your computer, also in the folders inside of it" disabled={sending} onClick={() => choose(true)}><Icon name="folder" /> Add a folder</button>
            <button type="button" title="A problem that was solved: how it was noticed, its cause and the fix" onClick={() => go({ show: 'form', fill: { kind: 'case', title: '', tags: filter.tags } })}><Icon name="plus" /> New case</button>
            <button type="button" title="What must be true, such as a limit" onClick={() => go({ show: 'form', fill: { kind: 'rule', title: '', tags: filter.tags } })}><Icon name="plus" /> New rule</button>
            <button type="button" title="An abbreviation or a word that a new colleague does not know" onClick={() => go({ show: 'form', fill: { kind: 'term', title: '', tags: filter.tags } })}><Icon name="plus" /> New term</button>
          </>
        )}
      </div>
      <p className="knowledge-more">
        <button type="button" className="link" title="What to read first, which problems happen often, and what was learned" onClick={() => go({ show: 'overview' })}>Overview</button>
        {!!overview?.archived && <button type="button" className="link" title="Answers of the assistant whose recording was deleted" onClick={() => go({ show: 'archive' })}>Archive · {formatCount(overview.archived)}</button>}
        {!!questions?.length && <button type="button" className="link" title="Questions to the assistant that this knowledge could not answer" onClick={() => go({ show: 'questions' })}>Open questions · {formatCount(questions.length)}</button>}
        <button type="button" className="link" title="Questions with a confirmed answer, to test how good the assistant is" onClick={() => go({ show: 'standard' })}>Standard questions</button>
        <a href={template} download="Meadas knowledge template.docx" title="A Word file with the fields of cases, rules and terms, to write them down without Meadas">Download template</a>
      </p>
      <SendingState space={space} />
      {busy && <p className="muted small" role="status">The server is reading {count(reading, 'document')}. You can close this page meanwhile.</p>}
      {error && <Notice tone="error">{error.message}</Notice>}
      <div className="folder-tags" role="group" aria-label="Filter">
        {!searching && (kinds.length > 1 || filter.kind) && kinds.map((x) => <button key={x.kind} type="button" className="tag" aria-pressed={filter.kind === x.kind} onClick={() => setFilter((now) => ({ ...now, kind: now.kind === x.kind ? null : x.kind }))}>{MANY[x.kind]} · {formatCount(x.n)}</button>)}
        <TagChips of={entries} chosen={filter.tags} set={(tags) => setFilter((x) => ({ ...x, tags }))} />
        {!searching && outdated > 0 && <button type="button" className="tag" aria-pressed={filter.only === 'outdated'} title="What the assistant does not use any more" onClick={() => only('outdated')}>Outdated · {formatCount(outdated)}</button>}
        {!searching && failed > 0 && <button type="button" className="tag failed" aria-pressed={filter.only === 'failed'} title="Documents without a text, or damaged ones" onClick={() => only('failed')}>Not readable · {formatCount(failed)}</button>}
      </div>
      {searching ? (
        <>
          {!found.data && !found.error && <Spinner label="Searching" />}
          {found.data?.length === 0 && <p className="empty">Nothing has these words.</p>}
          {!!found.data?.length && (
            <ul className="knowledge-list">
              {found.data.map((x) => (
                <li key={`${x.entry.id}/${x.number}`}>
                  <button type="button" className="entry" onClick={() => go({ show: 'entry', id: x.entry.id, part: x.number })}>
                    <b>{x.entry.title}</b> <span className="muted small">{[KINDS[x.entry.kind], placeOf(x)].filter(Boolean).join(' · ')}</span><Marks of={x.entry} />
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
          {entries.length > 0 && !shown.length && <p className="empty">Nothing fits to this filter.</p>}
          {edit && shown.length > 0 && <Chosen space={space} of={marked} all={shown.length} choose={(on) => setChosen(new Set(on ? shown.map((x) => x.id) : []))} />}
          {!!shown.length && (
            <ul className="knowledge-list">
              {shown.slice(0, MOST_SHOWN).map((x) => (
                <li key={x.id}>
                  {edit && <input type="checkbox" aria-label={`Select ${x.title}`} checked={chosen.has(x.id)} onChange={(e) => toggle(x.id, e.target.checked)} />}
                  <button type="button" className="entry" onClick={() => go({ show: 'entry', id: x.id })}>
                    <b>{x.title}</b> <span className="muted small">{factsOf(x)}</span><Marks of={x} />
                    {x.error && <span className="error-text small excerpt">{x.error}</span>}
                  </button>
                </li>
              ))}
            </ul>
          )}
          {shown.length > MOST_SHOWN && <p className="muted small">The first {MOST_SHOWN} of {formatCount(shown.length)}. Search for the others, or choose a tag.</p>}
        </>
      )}
    </>
  )
}

export const Marks = ({ of }: { of: KnowledgeEntry }) => (
  <>
    {of.state === 'waiting' && <span className="tag">Not read yet</span>}
    {of.start_here && <span className="tag">Start here</span>}
    {of.outdated && <span className="tag outdated">Outdated</span>}
    {of.tags.map((x) => <span key={x} className="tag">{x}</span>)}
  </>
)

/** Tags to choose from. An entry fits if it has all of the chosen ones. */
export const TagChips = ({ of, chosen, set }: { of: { tags: string[]; count?: number }[]; chosen: string[]; set: (tags: string[]) => void }) =>
  choices(of, chosen).map(({ tag, count }) => {
    const others = chosen.filter((x) => x.toLowerCase() !== tag.toLowerCase()), on = others.length < chosen.length
    return <button key={tag} type="button" className="tag" aria-pressed={on} onClick={() => set(on ? others : [...chosen, tag])}>{tag} · {formatCount(count)}</button>
  })

/** Changes many entries at once. */
function Chosen({ space, of, all, choose }: { space: string; of: KnowledgeEntry[]; all: number; choose: (on: boolean) => void }) {
  const client = useQueryClient()
  const [tag, setTag] = useState('')
  const box = useRef<HTMLInputElement>(null)
  useEffect(() => { if (box.current) box.current.indeterminate = of.length > 0 && of.length < all }, [of.length, all])
  const ids = of.map((x) => x.id)
  const refresh = () => Promise.all([client.invalidateQueries({ queryKey: ['knowledge', space] }), client.invalidateQueries({ queryKey: ['knowledge-entry'] })])
  const mark = useMutation({ mutationFn: (what: { add?: string[]; remove?: string[]; outdated?: boolean }) => api.markKnowledge(space, { ids, ...what }), onSuccess: () => { setTag(''); return refresh() } })
  const remove = useMutation({ mutationFn: () => api.removeEntries(space, ids), onSuccess: () => { choose(false); return refresh() } })
  const busy = mark.isPending || remove.isPending
  const error = mark.error ?? remove.error
  const asOutdated = of.some((x) => !x.outdated)
  return (
    <div className="knowledge-chosen">
      <label><input ref={box} type="checkbox" checked={of.length > 0 && of.length === all} onChange={(e) => choose(e.target.checked)} /> {of.length ? `${formatCount(of.length)} of ${formatCount(all)} selected` : `Select all ${formatCount(all)}`}</label>
      {of.length > 0 && (
        <>
          <form onSubmit={(e: FormEvent) => { e.preventDefault(); if (readTags(tag).length) mark.mutate({ add: readTags(tag) }) }}>
            <input aria-label="Tag for the selected entries" placeholder="Tag, such as Release 4" value={tag} onChange={(e) => setTag(e.target.value)} />
            <button type="submit" disabled={busy || !readTags(tag).length}>Add tag</button>
          </form>
          <button type="button" title={asOutdated ? 'People still find it, but the assistant does not use it any more' : 'The assistant uses it again'} disabled={busy} onClick={() => mark.mutate({ outdated: asOutdated })}>{asOutdated ? 'Mark as outdated' : 'Not outdated'}</button>
          <button type="button" disabled={busy} onClick={() => { if (confirm(`Delete ${count(of.length, 'entry', 'entries')} for everyone in this workspace?`)) remove.mutate() }}><Icon name="trash" /> Delete</button>
          {tagsIn(of).length > 0 && <div className="folder-tags"><span className="muted small">Take a tag away</span>{tagsIn(of).map((x) => <button key={x.tag} type="button" className="tag" title={`Take “${x.tag}” away from ${count(x.count, 'entry', 'entries')}`} disabled={busy} onClick={() => mark.mutate({ remove: [x.tag] })}>{x.tag} ×</button>)}</div>}
        </>
      )}
      {error && <Notice tone="error">{error.message}</Notice>}
    </div>
  )
}

export const useOverview = (space: string) => useQuery({ queryKey: ['knowledge', space, 'overview'], queryFn: () => api.knowledgeOverview(space), staleTime: 0 })
const useQuestions = (space: string) => useQuery({ queryKey: ['knowledge', space, 'questions'], queryFn: () => api.openQuestions(space), staleTime: 0 })
const WHY: Record<OpenQuestion['why'], string> = { nothing: 'Nothing in the knowledge has helped.', wrong: 'All causes that the assistant proposed were wrong.' }

/** What is missing in the knowledge. A question leaves this list when somebody writes an entry for it, or closes it. */
function Questions({ space, edit, go }: { space: string; edit: boolean; go: (view: KnowledgeView) => void }) {
  const client = useQueryClient()
  const { data, error } = useQuestions(space)
  const close = useMutation({ mutationFn: (id: string) => api.closeQuestion(space, id), onSuccess: () => client.invalidateQueries({ queryKey: ['knowledge', space, 'questions'] }) })
  const failed = error ?? close.error
  return (
    <>
      <h3>Open questions</h3>
      <p className="muted small">The assistant could not answer these with the knowledge of this workspace. Write down what you find out, so that the next answer is better.</p>
      {failed && <Notice tone="error">{failed.message}</Notice>}
      {!data && !error && <Spinner label="Loading" />}
      {data?.length === 0 && <p className="empty">No question is open.</p>}
      {!!data?.length && (
        <ul className="knowledge-list questions">
          {data.map((x) => (
            <li key={x.id}>
              <b className="lines">{x.question}</b>
              <span className="muted small"><a href={`#/m/${x.measurement_id}`}>{x.filename}</a> · {x.by} · {date(x.created_at)}</span>
              <span className="small">{WHY[x.why]}{x.searched.length > 0 && ` Searched: ${x.searched.join('; ')}.`}</span>
              {x.ruled_out.length > 0 && <span className="small lines">Ruled out: {x.ruled_out.join('; ')}</span>}
              {edit && (
                <span className="question-actions">
                  <button type="button" onClick={() => go({ show: 'form', fill: { kind: 'case', title: '', symptom: x.question, measurement_id: x.measurement_id, analysis_id: x.id, tags: x.tags } })}><Icon name="plus" /> Write a case</button>
                  <button type="button" onClick={() => go({ show: 'form', fill: { kind: 'rule', title: '', analysis_id: x.id, tags: x.tags } })}><Icon name="plus" /> Write a rule</button>
                  <button type="button" title="Take it off this list without writing something down" disabled={close.isPending} onClick={() => close.mutate(x.id)}>Close question</button>
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

/** How far this page is with sending files. */
function SendingState({ space }: { space: string }) {
  const x = useSending((s) => s.now)
  if (!x || x.space !== space) return x?.running ? <p className="muted small">Documents are being sent to another workspace.</p> : null
  const done = x.sent + x.known + x.failed.length
  const result = [`${count(x.sent, 'document')} sent`, x.known && `${formatCount(x.known)} already there`, x.failed.length && `${formatCount(x.failed.length)} not possible`].filter(Boolean).join(', ')
  return (
    <div className="knowledge-sending" role="status">
      {x.running ? (
        <>
          <span>Sending {formatCount(done)} of {count(x.files, 'document')}. Keep this page open until then.</span><button type="button" className="link small" onClick={stopSending}>Stop</button>
          <progress max={x.files} value={done} />
          {x.waiting && <Notice tone="warning">The server cannot be reached. It goes on as soon as there is a connection.</Notice>}
        </>
      ) : <><span>{result}.</span><button type="button" className="link small" onClick={closeSending}>Close</button></>}
      {x.stopped && <Notice tone="error">{x.stopped} {count(x.files - done, 'document')} not sent. To go on, choose the same files or folder again: what is there already is skipped.</Notice>}
      {x.failed.length > 0 && <Notice tone="error"><span className="lines">{x.failed.slice(0, MOST_FAILED).map((f) => `${f.name}: ${f.why}`).join('\n')}{x.failed.length > MOST_FAILED && `\nand ${formatCount(x.failed.length - MOST_FAILED)} more`}</span></Notice>}
    </div>
  )
}

/** What is asked before files are sent. */
function Add({ space, files, done }: { space: string; files: File[]; done: () => void }) {
  const [tags, setTags] = useState('')
  const [folders, setFolders] = useState(true)
  const { documents, others } = usable(files)
  const inside = tagsIn(documents.map((f) => ({ tags: foldersOf(f) })))
  const { data: summary } = useQuery({ queryKey: ['knowledge', space, 'summary'], queryFn: () => api.knowledgeSummary(space), staleTime: 0 })
  const bytes = documents.reduce((n, f) => n + f.size, 0)
  return (
    <form className="knowledge-form" onSubmit={(e: FormEvent) => { e.preventDefault(); void sendDocuments(space, documents, readTags(tags), folders); done() }}>
      <h3>{documents.length === 1 ? documents[0]!.name : `Add ${count(documents.length, 'document')}`}</h3>
      <p className="muted small">{formatBytes(bytes)}{others > 0 && `. ${count(others, 'other file')} cannot be used: only PDF, Word (.docx), Markdown and text files can be read`}.</p>
      <TagInput value={tags} set={setTags} known={tagsIn(summary?.sets ?? []).map((x) => x.tag)} hint="What they are for, such as the project, the vehicle and the version" />
      {inside.length > 0 && <label className="check"><input type="checkbox" checked={folders} onChange={(e) => setFolders(e.target.checked)} /> <span>Also use the names of the folders as tags: {inside.slice(0, 8).map((x) => x.tag).join(', ')}{inside.length > 8 && ` and ${inside.length - 8} more`}</span></label>}
      <footer><button type="submit" className="primary" disabled={!documents.length}>Add {documents.length === 1 ? 'the document' : 'the documents'}</button></footer>
    </form>
  )
}

/** Tags with commas between them, and those that are used already. */
export function TagInput({ value, set, known, hint }: { value: string; set: (text: string) => void; known: string[]; hint: string }) {
  const now = readTags(value).map((x) => x.toLowerCase())
  const others = known.filter((x) => !now.includes(x.toLowerCase())).slice(0, 30)
  return (
    <div className="knowledge-tags">
      <label>Tags<input value={value} placeholder="With commas between them, such as Model A, Release 3" title={hint} onChange={(e) => set(e.target.value)} /></label>
      {others.length > 0 && <div className="folder-tags"><span className="muted small">Used here</span>{others.map((x) => <button key={x} type="button" className="tag" title={`Add the tag “${x}”`} onClick={() => set([...readTags(value), x].join(', '))}>{x}</button>)}</div>}
    </div>
  )
}

/** `search`: looks for the pattern in the open recording */
function Entry({ id, part, edit, go, search }: { id: string; part?: number; edit: boolean; go: (view: KnowledgeView) => void; search: ((pattern: NamedSearch) => void) | null }) {
  const client = useQueryClient()
  const wanted = useRef<HTMLElement>(null)
  const { data: x, error } = useQuery({ queryKey: ['knowledge-entry', id], queryFn: () => api.readKnowledge(id), staleTime: 0 })
  const there = !!x
  useEffect(() => { void wanted.current?.scrollIntoView({ block: 'center' }) }, [there]) // some browsers return a promise
  const remove = useMutation({ mutationFn: () => api.removeKnowledge(id), onSuccess: () => { go(LIST); return client.invalidateQueries({ queryKey: ['knowledge'] }) } })
  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!x) return <Spinner label="Loading" />
  const { recording, text, ...of } = x.details
  const change = () => go({ show: 'form', old: x, fill: { kind: x.kind, title: x.title, text, ...of, pattern: x.pattern, tags: x.tags, outdated: x.outdated, start_here: x.start_here } })
  return (
    <article className="knowledge-entry">
      <header>
        <h3>{x.title}</h3>
        {edit && <IconButton icon="edit" label={`Change this ${x.kind}`} onClick={change} />}
        {edit && <IconButton icon="trash" label={`Delete this ${x.kind}`} disabled={remove.isPending} onClick={() => { if (confirm(`Delete “${x.title}” for everyone in this workspace?`)) remove.mutate() }} />}
      </header>
      <p className="muted small">{factsOf(x)}{x.filename && ` · ${x.filename}`}{recording && <> · found in {x.recording_there ? <a href={`#/m/${recording.id}`}>{recording.filename}</a> : `${recording.filename}, which was deleted`}</>}{x.kept_analysis && <> · <button type="button" className="link small" title="What the assistant has found in the recording that was deleted" onClick={() => go({ show: 'archived', id: x.kept_analysis! })}>Answer in the archive</button></>}</p>
      <p className="knowledge-marks"><Marks of={x} /></p>
      {remove.error && <Notice tone="error">{remove.error.message}</Notice>}
      {x.error && <Notice tone="error">{x.error}</Notice>}
      {edit && x.kind === 'case' && recording && x.recording_there && <p><button type="button" className="link small" title="To test whether the assistant finds this cause by itself" onClick={() => go({ show: 'standard-form', fill: { measurement_id: recording.id, question: of.symptom ?? '', expected: of.cause ?? '', tags: x.tags } })}>Use as standard question</button></p>}
      <div className="text">
        {x.kind === 'document' ? x.parts.map((p) => (
          <section key={p.number} ref={p.number === part ? wanted : undefined} className={p.number === part ? 'wanted' : ''}>
            {placeOf(p) && <h4 className="muted small">{placeOf(p)}</h4>}
            <p className="lines">{p.text}</p>
          </section>
        )) : x.kind !== 'case' ? <p className="lines">{text}</p>
          : CASE.filter(([key]) => of[key]).map(([key, name]) => <section key={key}><h4 className="muted small">{name}</h4><p className="lines">{of[key]}</p></section>)}
        {x.pattern && (
          <section>
            <h4 className="muted small">Pattern in the recording</h4>
            <p className="lines">{describeSearch(x.pattern)}</p>
            <p className="muted small">{x.outdated ? 'It is not searched any more, because the case is outdated.' : 'New recordings of this workspace are searched for it, and older ones after “Check all recordings again” in “Checks”.'}{search && <> <button type="button" className="link" onClick={() => search(x.pattern!)}>Search in this recording</button></>}</p>
          </section>
        )}
        {x.seen_in > 0 && (
          <section>
            <h4 className="muted small">Seen in {count(x.seen_in, 'recording')}</h4>
            <ul className="sightings">{x.sightings.map((y) => <li key={`${y.filename} ${y.seen_at}`}>{y.measurement_id ? <a href={`#/m/${y.measurement_id}`}>{y.filename}</a> : y.filename} <span className="muted small">{count(y.total, 'time')} · checked {date(y.seen_at)}{!y.measurement_id && ' · deleted'}</span></li>)}</ul>
            {x.seen_in > x.sightings.length && <p className="muted small">and {formatCount(x.seen_in - x.sightings.length)} more</p>}
          </section>
        )}
      </div>
    </article>
  )
}

/** With which search a case is found in new recordings. */
function PatternField({ value, set, choices }: { value: NamedSearch | null; set: (pattern: NamedSearch | null) => void; choices: PatternChoice[] }) {
  const now = value && describeSearch(value)
  return (
    <fieldset className="pattern-field">
      <legend>Pattern in the recording</legend>
      <p className="muted small">Meadas searches every new recording of this workspace for it, and suggests this case when it is there.</p>
      {choices.map(({ from, pattern }) => {
        const text = describeSearch(pattern)
        return <label key={text} className="check"><input type="radio" name="pattern" checked={text === now} onChange={() => set(pattern)} /> <span>{text}<span className="muted small"> · {from}</span></span></label>
      })}
      {choices.length > 0 ? <label className="check"><input type="radio" name="pattern" checked={!value} onChange={() => set(null)} /> No pattern</label>
        : <p className="muted small">To add one, open a recording with this problem, search for its signs in the panel <b>Events</b>, and choose <b>Save as case</b>. For a case that is already there, change it while this search is open.</p>}
    </fieldset>
  )
}

function Form({ space, old, fill, patterns = [], recording, groups, done }: { space: string; old?: KnowledgeEntry; fill: Fill; patterns?: PatternChoice[]; recording: string; groups: Group[]; done: (x: KnowledgeEntry) => void }) {
  const client = useQueryClient()
  const [now, setNow] = useState(fill)
  const [tags, setTags] = useState((fill.tags ?? []).join(', '))
  const [choices] = useState((): PatternChoice[] => {
    const all = [...(old?.pattern ? [{ from: 'As it is now', pattern: old.pattern }] : []), ...patterns, ...(recording && fill.kind === 'case' ? patternOfEvents(groups) : [])]
    return all.filter((x, i) => all.findIndex((y) => describeSearch(y.pattern) === describeSearch(x.pattern)) === i)
  })
  const { data: summary } = useQuery({ queryKey: ['knowledge', space, 'summary'], queryFn: () => api.knowledgeSummary(space), staleTime: 0 })
  const save = useMutation({
    mutationFn: () => {
      const { kind, title, outdated = false, start_here = false } = now, x = { ...now, tags: readTags(tags), outdated, start_here }
      return kind === 'document' ? api.describeDocument(old!.id, { title, tags: x.tags, outdated, start_here }) : api.saveKnowledge(space, { ...x, kind }, old?.id)
    },
    onSuccess: async (x) => { await Promise.all([client.invalidateQueries({ queryKey: ['knowledge'] }), client.invalidateQueries({ queryKey: ['knowledge-entry', x.id] }), client.invalidateQueries({ queryKey: ['analysis'] }), client.invalidateQueries({ queryKey: ['analyses'] }), client.invalidateQueries({ queryKey: ['checks'] }), client.invalidateQueries({ queryKey: ['measurements'] })]); done(x) },
  })
  const field = (key: keyof CaseTexts | 'text', label: string, placeholder: string, rows = 2) => (
    <label>{label}<textarea rows={rows} maxLength={10_000} placeholder={placeholder} value={now[key] ?? ''} onChange={(e) => setNow({ ...now, [key]: e.target.value })} /></label>
  )
  const filled = now.title.trim() && (now.kind === 'document' || (now.kind === 'case' ? CASE.some(([key]) => now[key]?.trim()) : now.text?.trim()))
  return (
    <form className="knowledge-form" onSubmit={(e: FormEvent) => { e.preventDefault(); if (filled) save.mutate() }}>
      <h3>{old ? `Change this ${now.kind}` : `New ${now.kind}`}</h3>
      <label>Title<input value={now.title} maxLength={200} placeholder={now.kind === 'rule' ? 'Voltage of the 12 V system' : now.kind === 'term' ? 'BMS' : 'Engine stalls at a cold start'} onChange={(e) => setNow({ ...now, title: e.target.value })} /></label>
      {now.kind === 'case' ? (
        <>
          {field('symptom', 'Symptom', 'How the problem was noticed, and in which signals or messages')}
          {field('cause', 'Cause', 'What was really wrong')}
          {field('proof', 'How it was proved', 'Which measurement or test shows it, with values')}
          {field('not_it', 'What it was not', 'What else was checked, and why it was not the cause')}
          {field('fix', 'Fix', 'What has helped')}
          {field('lesson', 'Lesson learned', 'What to look at first the next time, or how to avoid the problem')}
          <PatternField value={now.pattern ?? null} set={(pattern) => setNow({ ...now, pattern })} choices={choices} />
          {!old && fill.cause && !now.measurement_id && now.analysis_id && <p className="muted small">The case is linked to the answer in the archive. Please correct what the AI has written: the next analysis relies on it.</p>}
          {now.measurement_id && <p className="muted small">The case is linked to {fill.cause ? 'this recording. Please correct what the AI has written: the next analysis relies on it.' : fill.analysis_id ? 'the recording of the question.' : 'this recording.'}</p>}
        </>
      ) : now.kind === 'rule' ? field('text', 'Rule', 'BatteryVoltage must stay above 9 V while EngineState is Cranking.', 5)
        : now.kind === 'term' && field('text', 'What it means', 'Battery management system. It watches the cells of the high-voltage battery.', 4)}
      <TagInput value={tags} set={setTags} known={tagsIn(summary?.sets ?? []).map((x) => x.tag)} hint="What it is for, such as the project, the vehicle and the version. Without a tag, it is for everything" />
      <label className="check"><input type="checkbox" checked={now.start_here ?? false} onChange={(e) => setNow({ ...now, start_here: e.target.checked })} /> Start here: new colleagues read it first, in the overview</label>
      {old && <label className="check"><input type="checkbox" checked={now.outdated ?? false} onChange={(e) => setNow({ ...now, outdated: e.target.checked })} /> Outdated: people still find it, but the assistant does not use it any more</label>}
      <footer>
        <span className="error-text" role="alert">{save.error?.message}</span>
        <button type="submit" className="primary" disabled={!filled || save.isPending}>Save</button>
      </footer>
    </form>
  )
}
