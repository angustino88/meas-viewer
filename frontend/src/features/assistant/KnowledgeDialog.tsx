import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { Evidence, Group, KnowledgeEntry, KnowledgeKind, NamedSearch, OpenQuestion, Passage, PatternChoice, StandardInput, StandardQuestion, SkillDraft } from '../../api/types'
import { StandingTag } from './Requirements'
import { RequirementStatus, StatusNote } from './RequirementStatus'
import { statusProblem } from './requirements'
import { formatBytes, formatCount, formatWhen } from '../../shared/format'
import { Dialog, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { describeSearch, searchPanels } from '../checks/checks'
import { readTags } from '../files/folders'
import { applyPanels } from '../workspace/panels'
import { findSignal } from '../workspace/compare'
import { useLayout } from '../workspace/shortcuts'
import { useAi } from '../analysis/ai'
import { Archive, Archived, type ArchiveSearch } from './Archive'
import { draw } from './assistant'
import { SomethingElse, useConfirm } from './Collect'
import { DomainField, Domains, DomainSelect, useDomains, useSummary } from './Domains'
import { KnowledgeCenter } from './KnowledgeCenter'
import { Overview } from './Overview'
import { Connections, Related } from './Connections'
import { ConflictNotes, Conflicts, useConflicts } from './Conflicts'
import { FromTickets, TicketCases } from './TicketCases'
import { Attempts } from './Attempts'
import { Fit } from './Fit'
import { BuiltIn, OwnSkill, type Looks, SkillList, SkillText, useTry, WrongAnswers } from './SkillPages'
import { Standard, StandardForm, TestResult } from './Standard'
import { byDomain, choices, closeSending, type Filter, filtered, foldersOf, isUnsorted, sendDocuments, stopSending, tagsIn, TYPES, usable, useSending } from './documents'
import { CASE, EntryForm, type Fill, Learn, type Old } from './EntryForm'
import template from './knowledge-template.docx?url'

/** What the window shows: all entries, one of them, the overview, answers of deleted recordings, files that were chosen, what the knowledge could not answer, the standard questions, the domains, the skills of the assistant, one of those that come with Meadas, a form, or what can be learned from an answer. */
export type KnowledgeView =
  | { show: 'list'; kind?: KnowledgeKind; domain?: string }
  | { show: 'domains'; sort?: boolean }
  | { show: 'center' }
  | { show: 'overview' }
  | { show: 'graph'; kind?: string; key?: string }
  | { show: 'conflicts' }
  | { show: 'archive' }
  | { show: 'archived'; id: string }
  | { show: 'entry'; id: string; part?: number; skill?: boolean; others?: number } // skill: from the list of the skills. others: files that a new meaning of the status counts for too
  | { show: 'status'; id: string; title: string } // of requirements
  | { show: 'tickets'; id: string; title: string } // the cases that the AI finds in them
  | { show: 'skills' }
  | { show: 'skill'; id: string }
  | { show: 'add'; files: File[] }
  | { show: 'questions' }
  | { show: 'standard' }
  | { show: 'standard-form'; old?: StandardQuestion; fill: StandardInput }
  | { show: 'test'; id: string }
  | { show: 'form'; old?: Old; fill: Fill; patterns?: PatternChoice[]; proposal?: Pick<SkillDraft, 'missed' | 'improves'> } // proposal: the AI has written the skill
  | { show: 'wrong' }
  | { show: 'learn'; from: { analysis_id: string; measurement_id?: string }; tags: string[] }

const KINDS: Record<KnowledgeKind, string> = { document: 'Document', case: 'Case', rule: 'Rule', term: 'Term', skill: 'Skill' }
export const MANY: Record<KnowledgeKind, string> = { document: 'Documents', case: 'Cases', rule: 'Rules', term: 'Terms', skill: 'Skills' }
const NONE: Group[] = []
/** The AI can still be busy with what was saved a moment ago */
const isFresh = (x: KnowledgeEntry) => Date.now() - Date.parse(x.updated_at) < WRITING
const LIST: KnowledgeView = { show: 'list' }
const MOST_SHOWN = 200
const MOST_PARTS = 500 // of one document
const MOST_FAILED = 20
const WRITING = 180_000 // ms, in which the AI has written a case after one click
export const count = (n: number, one: string, more = `${one}s`) => `${formatCount(n)} ${n === 1 ? one : more}`
export const date = (text: string) => new Date(text).toLocaleDateString('en-GB', { dateStyle: 'medium' })
const kindOf = (x: KnowledgeEntry) => (x.details.requirements ? 'Requirements' : x.details.tickets ? 'Tickets' : KINDS[x.kind])
/** `when`: how the time is written */
export const factsOf = (x: KnowledgeEntry, when = date) => [x.details.requirements ? count(x.details.requirements, 'requirement') : x.details.tickets ? `${count(x.details.tickets, 'ticket')}${x.details.solved == null ? '' : `, ${formatCount(x.details.solved)} solved`}` : KINDS[x.kind], x.domain, x.pages && `${formatCount(x.pages)} page${x.pages === 1 ? '' : 's'}`, x.by, when(x.updated_at)].filter(Boolean).join(' · ')
const changesOf = (x: { new: number; changed: number; removed: number }) => `${formatCount(x.new)} new, ${formatCount(x.changed)} changed and ${formatCount(x.removed)} removed`
/** Of a long document those around the wanted one, because thousands make the page slow */
const shownParts = (all: Passage[], wanted = 0) => { const first = Math.max(0, Math.min(all.findIndex((p) => p.number === wanted) - 20, all.length - MOST_PARTS)); return all.slice(first, first + MOST_PARTS) }
const placeOf = ({ page, heading }: Passage) => [page && `Page ${page}`, heading].filter(Boolean).join(' · ')

/** Documents, solved cases, rules, terms and skills of a workspace. Everybody there can read them, and who can edit can change them. */
export function KnowledgeDialog({ space, edit, open, onClose, start = LIST, recording = '', groups = NONE }: { space: { id: string; name: string }; edit: boolean; open: boolean; onClose: () => void; start?: KnowledgeView; recording?: string; groups?: Group[] }) {
  const touched = useRef(false) // something was typed that is not saved yet
  const mayClose = () => {
    if (touched.current && !confirm('Close it without saving? What you have written is lost.')) return false
    touched.current = false
    return true
  }
  return (
    <Dialog title={`Knowledge of “${space.name}”`} open={open} onClose={onClose} mayClose={mayClose} className="knowledge-dialog">
      <Content space={space.id} edit={edit} start={start} recording={recording} groups={groups} close={onClose} mayLeave={mayClose} touched={(on) => { touched.current = on }} />
    </Dialog>
  )
}

/** The pattern of a case in the panel Events of the open recording, already searched. */
export function showPattern(pattern: NamedSearch, groups: Group[]) {
  const missing = applyPanels(searchPanels(pattern), groups)
  if (missing.length) useLayout.setState({ notice: `Not found: ${missing.join(', ')}.` })
}

/** `recording`: the one that is open, if there is one, with its `groups` */
function Content({ space, edit, start, recording, groups, close, mayLeave, touched }: { space: string; edit: boolean; start: KnowledgeView; recording: string; groups: Group[]; close: () => void; mayLeave: () => boolean; touched: (on: boolean) => void }) {
  const [view, setView] = useState(start)
  const [text, setText] = useState('') // of the search, which is still there after an entry was read
  const [looks, setLooks] = useState<Looks>({ text: '', from: 'all' }) // the same in the skills
  const [searched, setSearched] = useState<ArchiveSearch>({ text: '', outcome: null }) // the same in the archive
  const back = () => { if (mayLeave()) setView(LIST) }
  const skills = () => { if (mayLeave()) setView({ show: 'skills' }) }
  const ofSkill = view.show === 'form' && view.fill.kind === 'skill'
  const cancel = () => { if (mayLeave()) { if (view === start) close(); else setView(view.show === 'status' || view.show === 'tickets' ? { show: 'entry', id: view.id } : view.show === 'form' && view.old ? { show: 'entry', id: view.old.id, skill: ofSkill } : ofSkill ? { show: 'skills' } : LIST) } }
  const standard = () => setView({ show: 'standard' })
  const test = useTry(recording, close)
  return (
    <>
      {view.show === 'test' || view.show === 'standard-form' ? <button type="button" className="link small" onClick={standard}><Icon name="back" size={13} /> Standard questions</button>
        : view.show === 'archived' ? <button type="button" className="link small" onClick={() => setView({ show: 'archive' })}><Icon name="back" size={13} /> Archive</button>
          : view.show === 'skill' || view.show === 'wrong' || ofSkill || (view.show === 'entry' && view.skill) ? <button type="button" className="link small" onClick={skills}><Icon name="back" size={13} /> Skills</button>
          : view.show === 'status' || view.show === 'tickets' ? <button type="button" className="link small" onClick={cancel}><Icon name="back" size={13} /> {view.title}</button>
          : view.show !== 'list' && <button type="button" className="link small" onClick={back}><Icon name="back" size={13} /> All entries</button>}
      {view.show === 'list' ? <List space={space} edit={edit} kind={view.kind} domain={view.domain} text={text} setText={setText} go={setView} />
        : view.show === 'domains' ? <Domains space={space} edit={edit} sort={view.sort} touched={touched} go={(to) => { if (mayLeave()) setView(to) }} />
        : view.show === 'status' ? <RequirementStatus id={view.id} touched={touched} leave={cancel} done={(others) => setView({ show: 'entry', id: view.id, others })} />
        : view.show === 'tickets' ? <TicketCases space={space} id={view.id} edit={edit} go={setView} />
        : view.show === 'center' ? <KnowledgeCenter space={space} edit={edit} />
        : view.show === 'entry' && view.id.startsWith('hub-') ? <KnowledgeCenter space={space} edit={edit} initial={view.id.slice(4)} part={view.part} recording={recording} />
        : view.show === 'graph' ? <Connections space={space} at={view.key !== undefined ? { kind: view.kind!, key: view.key } : null} recording={recording} go={setView} close={close} />
        : view.show === 'conflicts' ? <Conflicts space={space} edit={edit} go={setView} />
        : view.show === 'overview' ? <Overview space={space} edit={edit} recording={recording} go={setView} close={close} />
        : view.show === 'skills' ? <SkillList space={space} edit={edit} looks={looks} setLooks={setLooks} go={setView} />
        : view.show === 'wrong' ? <WrongAnswers space={space} go={setView} />
        : view.show === 'skill' ? <BuiltIn key={view.id} space={space} id={view.id} edit={edit} go={setView} test={test} />
        : view.show === 'archive' ? <Archive space={space} search={searched} setSearch={setSearched} go={setView} />
        : view.show === 'archived' ? <Archived key={view.id} space={space} id={view.id} edit={edit} go={setView} />
        : view.show === 'entry' ? <Entry key={view.id} space={space} id={view.id} part={view.part} others={view.others} edit={edit} go={setView} groups={groups} close={close} test={test} recording={recording} search={recording ? (pattern) => { close(); showPattern(pattern, groups) } : null} />
          : view.show === 'add' ? <Add space={space} files={view.files} done={back} />
            : view.show === 'questions' ? <Questions space={space} edit={edit} go={setView} />
              : view.show === 'standard' ? <Standard space={space} edit={edit} recording={recording} go={setView} />
                : view.show === 'standard-form' ? <StandardForm space={space} old={view.old} fill={view.fill} done={standard} />
                  : view.show === 'test' ? <TestResult space={space} id={view.id} edit={edit} />
                    : view.show === 'learn' ? <Learn space={space} from={view.from} tags={view.tags} touched={touched} leave={cancel} done={back} />
                      : <EntryForm space={space} old={view.old} fill={view.fill} proposal={view.proposal} patterns={view.patterns} recording={recording} groups={groups} touched={touched} leave={cancel} done={(x) => setView({ show: 'entry', id: x.id, skill: x.kind === 'skill' })} />}
    </>
  )
}

function List({ space, edit, kind = null, domain = null, text, setText, go }: { space: string; edit: boolean; kind?: KnowledgeKind | null; domain?: string | null; text: string; setText: (text: string) => void; go: (view: KnowledgeView) => void }) {
  const client = useQueryClient()
  const [wanted, setWanted] = useState(text.trim())
  const [filter, setFilter] = useState<Filter>({ tags: [], only: null, kind, domain })
  const [chosen, setChosen] = useState<Set<string>>(new Set())
  useEffect(() => { const timer = setTimeout(() => setWanted(text.trim()), 250); return () => clearTimeout(timer) }, [text])
  const ai = useAi()
  const reading = useSummary(space)?.waiting ?? 0
  const names = useDomains(space)
  const all = useQuery({ queryKey: ['knowledge', space, 'list'], queryFn: () => api.knowledge(space), staleTime: 0, refetchInterval: (q) => (reading ? 10_000 : ai && q.state.data?.some((x) => isUnsorted(x) && isFresh(x)) ? 5000 : false) })
  const found = useQuery({ queryKey: ['knowledge', space, 'search', wanted, filter.tags, filter.domain], queryFn: () => api.searchKnowledge(space, wanted, filter.tags, filter.domain), enabled: !!wanted, staleTime: 0, placeholderData: keepPreviousData })
  const busy = reading > 0
  useEffect(() => { if (!busy) void client.invalidateQueries({ queryKey: ['knowledge', space, 'list'] }) }, [busy, client, space])
  const { data: questions } = useQuestions(space)
  const { data: overview } = useOverview(space)
  const undecided = useConflicts(space).data?.filter((x) => x.note === null).length ?? 0
  const sending = useSending((s) => s.now?.running)
  const error = all.error ?? (wanted ? found.error : null)
  const searching = !!text.trim()
  const entries = all.data ?? []
  const shown = filtered(entries, filter)
  const marked = shown.filter((x) => chosen.has(x.id)) // what a filter hides is not changed
  const failed = entries.filter((x) => x.state === 'failed').length
  const outdated = entries.filter((x) => x.outdated).length
  const unread = entries.filter((x) => x.unread).length
  const unsorted = entries.filter(isUnsorted)
  const forgotten = unsorted.filter((x) => !isFresh(x)).length
  const of = byDomain(entries, (x) => x.domain, names)
  const kinds = (Object.keys(KINDS) as KnowledgeKind[]).flatMap((x) => { const n = entries.filter((y) => y.kind === x).length; return n || filter.kind === x ? [{ kind: x, n }] : [] })
  const choose = (folder: boolean) => {
    const input = Object.assign(document.createElement('input'), { type: 'file', multiple: true, webkitdirectory: folder, accept: TYPES.join(',') })
    input.onchange = () => { if (input.files?.length) go({ show: 'add', files: [...input.files] }) }
    input.click()
  }
  const only = (what: NonNullable<Filter['only']>) => setFilter((x) => ({ ...x, only: x.only === what ? null : what }))
  const toggle = (id: string, on: boolean) => setChosen((now) => { const next = new Set(now); if (on) next.add(id); else next.delete(id); return next })
  return (
    <>
      <p className="muted small">What people here know about their vehicles: specifications, solved cases, limits and words. Everybody in this workspace can search it. The assistant looks into it too, and names its sources.</p>
      <div className="learned-tools">
        <input type="search" aria-label="Search the knowledge" placeholder="Search, for example: battery voltage at cold start" value={text} onChange={(e) => setText(e.target.value)} />
        {edit && (
          <>
            <button type="button" title="PDF, Word (.docx), Markdown or text, and requirements or tickets of Jira as Excel (.xlsx) or CSV. Only the text is kept, not the file" disabled={sending} onClick={() => choose(false)}><Icon name="upload" /> Add documents</button>
            <button type="button" title="All documents in a folder of your computer, also in the folders inside of it" disabled={sending} onClick={() => choose(true)}><Icon name="folder" /> Add a folder</button>
            <button type="button" title="A problem that was solved: how it was noticed, its cause and the fix" onClick={() => go({ show: 'form', fill: { kind: 'case', title: '', tags: filter.tags, domain: filter.domain } })}><Icon name="plus" /> New case</button>
            <button type="button" title="What must be true, such as a limit" onClick={() => go({ show: 'form', fill: { kind: 'rule', title: '', tags: filter.tags, domain: filter.domain } })}><Icon name="plus" /> New rule</button>
            <button type="button" title="An abbreviation or a word that a new colleague does not know" onClick={() => go({ show: 'form', fill: { kind: 'term', title: '', tags: filter.tags, domain: filter.domain } })}><Icon name="plus" /> New term</button>
          </>
        )}
      </div>
      <p className="knowledge-more">
        <button type="button" className="link" onClick={() => go({ show: 'center' })}>Knowledge Center</button>
        <button type="button" className="link" title="What to read first, which problems happen often, and what was learned" onClick={() => go({ show: 'overview' })}>Overview</button>
        <button type="button" className="link" title="Which causes, signals and trouble codes belong together, in all entries and answers" onClick={() => go({ show: 'graph' })}>Connections</button>
        <button type="button" className="link" title="Entries that do not fit together" onClick={() => go({ show: 'conflicts' })}>Contradictions{undecided > 0 && ` · ${formatCount(undecided)}`}</button>
        {!!overview?.archived && <button type="button" className="link" title="Answers of the assistant whose recording was deleted" onClick={() => go({ show: 'archive' })}>Archive · {formatCount(overview.archived)}</button>}
        <button type="button" className="link" title="How the assistant finds the reason for a kind of problem. You can write your own" onClick={() => go({ show: 'skills' })}>Skills</button>
        {!!questions?.length && <button type="button" className="link" title="Questions to the assistant that this knowledge could not answer" onClick={() => go({ show: 'questions' })}>Open questions · {formatCount(questions.length)}</button>}
        <button type="button" className="link" title="The parts of the vehicle, such as the brakes or the battery" onClick={() => go({ show: 'domains' })}>Domains</button>
        <button type="button" className="link" title="Questions with a confirmed answer, to test how good the assistant is" onClick={() => go({ show: 'standard' })}>Standard questions</button>
        <a href={template} download="Meadas knowledge template.docx" title="A Word file with the fields of cases, rules and terms, to write them down without Meadas">Download template</a>
      </p>
      <SendingState space={space} />
      {busy && <p className="muted small" role="status">The server is reading {count(reading, 'document')}. You can close this page meanwhile.</p>}
      {error && <Notice tone="error">{error.message}</Notice>}
      {edit && ai && forgotten > 0 && !searching && <p className="small">{count(forgotten, 'entry has', 'entries have')} no domain yet. <button type="button" className="link" title="The AI proposes a domain for each of them. Nothing is saved before you do it" onClick={() => go({ show: 'domains', sort: true })}>Sort with AI</button></p>}
      {(of.length > 1 || filter.domain) && (
        <div className="folder-tags" role="group" aria-label="Domain">
          <span className="muted small">Domain</span>
          {of.map((x) => <button key={x.domain} type="button" className="tag" aria-pressed={filter.domain === x.domain} onClick={() => setFilter((now) => ({ ...now, domain: now.domain === x.domain ? null : x.domain }))}>{x.domain} · {formatCount(x.of.length)}</button>)}
        </div>
      )}
      <div className="folder-tags" role="group" aria-label="Filter">
        {!searching && (kinds.length > 1 || filter.kind) && kinds.map((x) => <button key={x.kind} type="button" className="tag" aria-pressed={filter.kind === x.kind} onClick={() => setFilter((now) => ({ ...now, kind: now.kind === x.kind ? null : x.kind }))}>{MANY[x.kind]} · {formatCount(x.n)}</button>)}
        <TagChips of={entries} chosen={filter.tags} set={(tags) => setFilter((x) => ({ ...x, tags }))} />
        {!searching && unread > 0 && <button type="button" className="tag" aria-pressed={filter.only === 'unread'} title="Cases that were made with one click, and whose text nobody has read" onClick={() => only('unread')}>Not checked · {formatCount(unread)}</button>}
        {!searching && unsorted.length > 0 && unsorted.length < entries.length && <button type="button" className="tag" aria-pressed={filter.only === 'unsorted'} title="Entries for which nobody has said which part of the vehicle they are about" onClick={() => only('unsorted')}>No domain · {formatCount(unsorted.length)}</button>}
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
                    <b>{x.entry.title}</b> <span className="muted small">{[kindOf(x.entry), x.entry.domain, placeOf(x)].filter(Boolean).join(' · ')}</span><StandingTag of={x.state} /><Marks of={x.entry} />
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
    {of.unread && <span className="tag" title="Somebody has said what the cause was. Nobody has checked the text yet">Not checked</span>}
    {statusProblem(of) && <span className="tag" title={statusProblem(of)!}>Status not clear</span>}
    {of.start_here && <span className="tag">Start here</span>}
    {of.details.draft && !of.outdated && <span className="tag" title="The assistant only uses it when somebody chooses it for a question">Draft</span>}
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
  const names = useDomains(space)
  const mark = useMutation({ mutationFn: (what: { add?: string[]; remove?: string[]; domain?: string; outdated?: boolean }) => api.markKnowledge(space, { ids, ...what }), onSuccess: () => { setTag(''); return refresh() } })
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
          <DomainSelect label="Domain of the selected entries" names={names} value={null} none="Set the domain" disabled={busy} set={(domain) => { if (domain) mark.mutate({ domain }) }} />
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

function WhatWasIt({ space, id, saved }: { space: string; id: string; saved: (entry: string) => void }) {
  const confirm = useConfirm(space, id)
  return <>{confirm.error && <Notice tone="error">{confirm.error.message}</Notice>}<SomethingElse label="Do you know what it was?" busy={confirm.isPending} save={(said) => confirm.mutate({ cause: null, said }, { onSuccess: (x) => saved(x.id) })} /></>
}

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
              {edit && <WhatWasIt space={space} id={x.id} saved={(id) => go({ show: 'entry', id })} />}
              {edit && (
                <span className="question-actions">
                  <button type="button" title="With all fields" onClick={() => go({ show: 'form', fill: { kind: 'case', title: '', symptom: x.question, measurement_id: x.measurement_id, analysis_id: x.id, tags: x.tags } })}><Icon name="plus" /> Write a case</button>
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
  const [domain, setDomain] = useState<string | null>(null)
  const { documents, others } = usable(files)
  const inside = tagsIn(documents.map((f) => ({ tags: foldersOf(f) })))
  const { data: summary } = useQuery({ queryKey: ['knowledge', space, 'summary'], queryFn: () => api.knowledgeSummary(space), staleTime: 0 })
  const bytes = documents.reduce((n, f) => n + f.size, 0)
  return (
    <form className="knowledge-form" onSubmit={(e: FormEvent) => { e.preventDefault(); void sendDocuments(space, documents, readTags(tags), folders, domain); done() }}>
      <h3>{documents.length === 1 ? documents[0]!.name : `Add ${count(documents.length, 'document')}`}</h3>
      <p className="muted small">{formatBytes(bytes)}{others > 0 && `. ${count(others, 'other file')} cannot be used: only PDF, Word (.docx), Markdown, text, Excel (.xlsx) and CSV files can be read`}.</p>
      <TagInput value={tags} set={setTags} known={tagsIn(summary?.sets ?? []).map((x) => x.tag)} hint="What they are for, such as the project, the vehicle and the version" />
      <DomainField space={space} value={domain} set={setDomain} />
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

/** How a case was proved: the steps of the assistant, and their signals. Those that the open recording has too can be shown in its graph. */
function Proof({ of, groups, close }: { of: Evidence; groups: Group[]; close: () => void }) {
  const here = of.signals.flatMap((x) => findSignal(x, groups)?.signal.id ?? [])
  return (
    <section className="proof">
      <h4 className="muted small">Proved with</h4>
      <ul>
        {of.steps.map((x) => <li key={x.id}><details><summary>{x.title}{x.detail && `: ${x.detail}`}</summary><pre>{x.text}</pre></details></li>)}
      </ul>
      {of.signals.length > 0 && <p className="small proof-signals"><b>Signals</b> {of.signals.map((x) => <span key={`${x.source}/${x.group}/${x.name}`} className="tag" title={[x.group, x.source].filter(Boolean).join(', ')}>{x.name}{x.unit?.trim() && ` [${x.unit}]`}</span>)}{here.length > 0 && <> <button type="button" className="link" title="Those that this recording has too" onClick={() => { close(); draw(here, groups) }}>Show {here.length === of.signals.length ? 'them' : `${formatCount(here.length)} of them`} in this recording</button></>}</p>}
      {of.places.length > 0 && <p className="small"><b>Source code</b>{of.code.length > 0 && ` ${of.code.map((x) => `${x.project} ${x.version}`).join(', ')}`}: {of.places.map((x) => `${x.path}:${x.line}${x.function && ` ${x.function}`}`).join(', ')}</p>}
    </section>
  )
}

/** `search`: looks for the pattern in the open recording */
function Entry({ space, id, part, others = 0, edit, go, search, groups, close, test, recording: open }: { recording?: string; space: string; id: string; part?: number; others?: number; edit: boolean; go: (view: KnowledgeView) => void; search: ((pattern: NamedSearch) => void) | null; groups: Group[]; close: () => void; test: ((id: string) => void) | null }) {
  const client = useQueryClient()
  const wanted = useRef<HTMLElement>(null)
  const ai = useAi()
  const names = useDomains(space)
  const { data: x, error } = useQuery({
    queryKey: ['knowledge-entry', id], queryFn: () => api.readKnowledge(id), staleTime: 0,
    refetchInterval: (q) => (q.state.data && isFresh(q.state.data) && (q.state.data.unread || (ai && isUnsorted(q.state.data))) ? 5000 : false), // the AI completes it
  })
  const there = !!x
  useEffect(() => { void wanted.current?.scrollIntoView({ block: 'center' }) }, [there]) // some browsers return a promise
  const remove = useMutation({ mutationFn: () => api.removeKnowledge(id), onSuccess: () => { go(LIST); return client.invalidateQueries({ queryKey: ['knowledge'] }) } })
  const right = useMutation({ mutationFn: (what: { read?: boolean; domain?: string }) => api.markKnowledge(space, { ids: [id], ...what }), onSuccess: () => Promise.all([client.invalidateQueries({ queryKey: ['knowledge'] }), client.invalidateQueries({ queryKey: ['knowledge-entry', id] })]) })
  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!x) return <Spinner label="Loading" />
  const { recording, text, from_tickets: tickets, ...of } = x.details
  const change = () => go({ show: 'form', old: x, fill: { kind: x.kind, title: x.title, text, ...of, pattern: x.pattern, tags: x.tags, domain: x.domain, outdated: x.outdated, start_here: x.start_here } })
  return (
    <article className="knowledge-entry">
      <header>
        <h3>{x.title}</h3>
        {edit && <IconButton icon="edit" label={`Change this ${x.kind}`} onClick={change} />}
        {edit && <IconButton icon="trash" label={`Delete this ${x.kind}`} disabled={remove.isPending} onClick={() => { if (confirm(`Delete “${x.title}” for everyone in this workspace?`)) remove.mutate() }} />}
      </header>
      <p className="muted small">{factsOf(edit ? { ...x, domain: null } : x, x.kind === 'skill' ? formatWhen : date)}{x.filename && ` · ${x.filename}`}{recording && <> · found in {x.recording_there ? <a href={`#/m/${recording.id}`}>{recording.filename}</a> : `${recording.filename}, which was deleted`}</>}{x.kept_analysis && <> · <button type="button" className="link small" title="What the assistant has found in the recording that was deleted" onClick={() => go({ show: 'archived', id: x.kept_analysis! })}>Answer in the archive</button></>}</p>
      <div className="knowledge-marks">
        {edit && x.state === 'ready' && <label className="small">Domain <DomainSelect names={names} value={(right.isPending && right.variables.domain) || x.domain} none={x.domain ? undefined : ai && isFresh(x) ? 'The AI chooses the domain' : 'No domain yet'} disabled={right.isPending} set={(domain) => { if (domain) right.mutate({ domain }) }} /></label>}
        <Marks of={x.kind === 'skill' ? { ...x, outdated: false, details: {} } : x} /> {/* a skill says its state below */}
      </div>
      {(remove.error ?? right.error) && <Notice tone="error">{(remove.error ?? right.error)!.message}</Notice>}
      {x.unread && <Notice tone="warning">Somebody has said that this was the cause. The text is from the answer of the AI, and nobody has checked it yet.{edit && <> <button type="button" className="link" disabled={right.isPending} onClick={() => right.mutate({ read: true })}>The text is right</button> · <button type="button" className="link" onClick={change}>Correct it</button></>}</Notice>}
      {x.error && <Notice tone="error">{x.error}</Notice>}
      <ConflictNotes space={space} entry={id} go={go} />
      {edit && x.kind === 'case' && recording && x.recording_there && <p><button type="button" className="link small" title="To test whether the assistant finds this cause by itself" onClick={() => go({ show: 'standard-form', fill: { measurement_id: recording.id, question: of.symptom ?? '', expected: of.cause ?? '', tags: x.tags } })}>Use as standard question</button></p>}
      {!!x.details.tickets && !x.outdated && <p><button type="button" title="The AI reads the tickets about the same problem together, and proposes a solved case. You decide which ones to keep" onClick={() => go({ show: 'tickets', id, title: x.title })}><Icon name="spark" /> Find cases in tickets</button></p>}
      {x.kind === 'skill' && <OwnSkill space={space} id={id} edit={edit} go={go} test={test} />}
      <div className={x.kind === 'skill' ? '' : 'text'}>
        {x.details.replaces && <p className="muted small">Compared with the version before, which is outdated now: {changesOf(x.details.replaces)}.</p>}
        {others > 0 && <p className="small" role="status">Saved. It also counts for {count(others, 'other file', 'other files')} with the same column.</p>}
        {!!x.details.requirements && <StatusNote of={x} change={edit ? () => go({ show: 'status', id, title: x.title }) : null} />}
        {x.kind === 'document' ? shownParts(x.parts, part).map((p) => (
          <section key={p.number} ref={p.number === part ? wanted : undefined} className={p.number === part ? 'wanted' : ''}>
            {placeOf(p) && <h4 className="muted small">{placeOf(p)} <StandingTag of={p.state} /></h4>}
            <p className="lines">{p.text}</p>
          </section>
        )).concat(x.parts.length > MOST_PARTS ? <p key="more" className="muted small">These are {formatCount(MOST_PARTS)} of {formatCount(x.parts.length)} parts. Search the knowledge for the others, for example by their ID.</p> : [])
          : x.kind === 'skill' ? <SkillText of={of} />
          : x.kind !== 'case' ? <p className="lines">{text}</p>
          : CASE.filter(([key]) => of[key]).map(([key, name]) => <section key={key}><h4 className="muted small">{name}</h4><p className="lines">{of[key]}</p></section>)}
        {open && x.kind === 'case' && !x.outdated && open !== recording?.id && <Fit recording={open} entry={id} />}
        {x.kind === 'case' && !x.outdated && <Attempts space={space} id={id} edit={edit} />}
        {tickets && <FromTickets id={id} of={tickets} edit={edit} />}
        {!!x.evidence?.steps.length && <Proof of={x.evidence} groups={groups} close={close} />}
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
        {x.kind !== 'skill' && <Related space={space} source={id} go={go} close={close} />}
      </div>
    </article>
  )
}
