import { SharingSelect, type Mode } from './KnowledgeCenter'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, type RefObject, useEffect, useId, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { CaseTexts, Draft, DraftEntry, Evidence, Group, KnowledgeEntry, KnowledgeInput, KnowledgeKind, KnowledgeText, NamedSearch, PatternChoice, SkillDraft, SkillTexts } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { useAi } from '../analysis/ai'
import { describeSearch } from '../checks/checks'
import { readTags } from '../files/folders'
import { refresh } from './Collect'
import { DomainField, DomainSelect, useDomains } from './Domains'
import { tagsIn } from './documents'
import { count, TagInput } from './KnowledgeDialog'
import { patternOfEvents } from './pattern'
import { Similar } from './Similar'
import { StepNames, useLetters } from './SkillPages'
import { AREA_NAMES, AREAS, SKILL, withStep } from './skills'

/** A document has a file instead of a text. */
export type Fill = Omit<KnowledgeInput, 'kind'> & { kind: KnowledgeKind }
/** An entry that is changed. What belongs to a case is only known when it was read. */
export type Old = KnowledgeEntry & Partial<Pick<KnowledgeText, 'evidence' | 'answer' | 'cause'>>

/** The texts of a case in the order of a story, each with what belongs into it. */
export const CASE: [keyof CaseTexts, string, string][] = [
  ['symptom', 'Symptom', 'What somebody notices, and in which signals, messages or trouble codes'],
  ['cause', 'Cause', 'What was really wrong, and how it led to the symptom'],
  ['proof', 'How it was proved', 'Which measurement or test shows it, with values'],
  ['not_it', 'What it was not', 'What else was checked, and why it was not the cause'],
  ['fix', 'Fix', 'What has helped'],
  ['lesson', 'Lesson learned', 'What to look at first the next time, or how to avoid the problem'],
]
const PARTS: [string, (keyof CaseTexts)[]][] = [['What happened', ['symptom']], ['What it was', ['cause', 'proof', 'not_it']], ['What to do', ['fix', 'lesson']]]
const MOST_STEPS = 12 // that a case keeps
const MOST_NAMES = 20

export type Proposal = DraftEntry & { id: number; keep: boolean }
let last = 0
export const proposed = (more: DraftEntry[]): Proposal[] => more.map((x) => ({ ...x, id: ++last, keep: false }))

/** Browsers that cannot make a field as high as its text get about so many lines. */
const linesOf = (text: string, least: number) => Math.min(Math.max(text.split('\n').reduce((n, x) => n + 1 + Math.floor(x.length / 75), 0), least), 14)

/** A field that is as high as its text. The hint stays readable while somebody types. */
function LongText({ label, hint, value, set, least = 2, needed, most = 10_000, box }: { label: string; hint: string; value: string; set: (text: string) => void; least?: number; needed?: boolean; most?: number; box?: RefObject<HTMLTextAreaElement | null> }) {
  const id = useId()
  return (
    <div className="long-text">
      <label htmlFor={id}>{label}{needed && <span className="muted"> (needed)</span>}</label>
      {most < 10_000 && <span className="muted small">{formatCount(value.length)} of {formatCount(most)} letters</span>}
      <p id={`${id}h`} className="muted small">{hint}</p>
      <textarea ref={box} id={id} aria-describedby={`${id}h`} rows={linesOf(value, least)} maxLength={most} value={value} onChange={(e) => set(e.target.value)} />
    </div>
  )
}

/** With which search a case is found in new recordings. */
function PatternField({ value, set, choices }: { value: NamedSearch | null; set: (pattern: NamedSearch | null) => void; choices: PatternChoice[] }) {
  const now = value && describeSearch(value)
  return (
    <fieldset className="pattern-field">
      <legend>Pattern in the recording</legend>
      <p className="muted small">Meadas searches every new recording of this workspace for it, and suggests this case when it is there.</p>
      {choices.map(({ why, pattern }) => {
        const text = describeSearch(pattern)
        return <label key={text} className="check"><input type="radio" name="pattern" checked={text === now} onChange={() => set(pattern)} /> <span>{text}<span className="muted small"> · {why}</span></span></label>
      })}
      {choices.length > 0 ? <label className="check"><input type="radio" name="pattern" checked={!value} onChange={() => set(null)} /> No pattern</label>
        : <details><summary>How to add one</summary><p className="muted small">Open a recording with this problem, search for its signs in the panel <b>Events</b>, and choose <b>Save as case</b>. For a case that is already there, change it while this search is open.</p></details>}
    </fieldset>
  )
}

/** The steps of the assistant that stay with the case. All of its conversation can be chosen, and when that is gone, those that the case has. */
function ProofField({ of, chosen, set, error }: { of?: Evidence; chosen: string[]; set: (ids: string[]) => void; error: Error | null }) {
  const [all, setAll] = useState(false)
  const [atFirst] = useState(chosen) // they do not jump away when they are taken out
  if (error) return <fieldset className="pattern-field"><legend>What proves it</legend><Notice tone="error">{error.message}</Notice></fieldset>
  if (!of) return <fieldset className="pattern-field"><legend>What proves it</legend><Spinner label="Loading the steps" /></fieldset>
  const shown = all ? of.steps : of.steps.filter((x) => atFirst.includes(x.id) || chosen.includes(x.id))
  const names = [...new Set(of.steps.filter((x) => chosen.includes(x.id)).flatMap((x) => x.signals))]
  const kept = of.steps.filter((x) => chosen.includes(x.id)).length
  return (
    <fieldset className="pattern-field proof-field">
      <legend>What proves it</legend>
      <p className="muted small">These steps of the assistant stay with the case, with the names of their signals, also when the recording is deleted. For a similar problem, the assistant checks the same.</p>
      {shown.map((x) => (
        <div key={x.id} className="proof-step">
          <label className="check"><input type="checkbox" checked={chosen.includes(x.id)} disabled={!chosen.includes(x.id) && kept >= MOST_STEPS} onChange={(e) => set(e.target.checked ? [...chosen, x.id] : chosen.filter((y) => y !== x.id))} /> <span><span className="muted">{x.id}</span> {x.title}{x.detail && `: ${x.detail}`}</span></label>
          <details><summary>Result</summary><pre>{x.text}</pre></details>
        </div>
      ))}
      {!shown.length && <p className="small">No step is chosen.</p>}
      {of.steps.length > shown.length && <button type="button" className="link small" onClick={() => setAll(true)}>Choose from all {count(of.steps.length, 'step')} of the conversation</button>}
      {kept >= MOST_STEPS && <p className="muted small">A case keeps {MOST_STEPS} steps at most.</p>}
      {names.length > 0 && <p className="small proof-signals"><b>Signals</b> {names.slice(0, MOST_NAMES).map((x) => <span key={x} className="tag">{x}</span>)}{names.length > MOST_NAMES && ` and ${formatCount(names.length - MOST_NAMES)} more`}</p>}
    </fieldset>
  )
}

/** Rules and terms that the AI proposes. Only the ones that a person ticks are saved. */
export function Proposals({ space, list, set }: { space: string; list: Proposal[]; set: (list: Proposal[]) => void }) {
  const names = useDomains(space)
  const change = (id: number, what: Partial<Proposal>) => set(list.map((x) => (x.id === id ? { ...x, ...what } : x)))
  return (
    <ul className="proposals">
      {list.map((x) => (
        <li key={x.id} className={x.keep ? 'kept' : ''}>
          <input type="checkbox" aria-label={`Save the ${x.kind} “${x.title}”`} checked={x.keep} onChange={(e) => change(x.id, { keep: e.target.checked })} />
          <div>
            <div className="proposal-head">
              <select aria-label="Kind" value={x.kind} onChange={(e) => change(x.id, { kind: e.target.value as Proposal['kind'] })}><option value="rule">Rule</option><option value="term">Term</option></select>
              <input aria-label={`Title of the ${x.kind}`} value={x.title} maxLength={200} onChange={(e) => change(x.id, { title: e.target.value })} />
            </div>
            <textarea aria-label={`Text of the ${x.kind}`} rows={linesOf(x.text, 1)} maxLength={10_000} value={x.text} onChange={(e) => change(x.id, { text: e.target.value })} />
            <p className="muted small"><DomainSelect label={`Domain of the ${x.kind}`} names={names} value={x.domain ?? null} none="Automatic" set={(domain) => change(x.id, { domain })} /> {x.evidence.length ? `Shown by ${x.evidence.join(', ')}` : 'No step shows it. Check it before you save it.'}</p>
            <Similar workspace={space} title={x.title} text={x.text} open={null} />
          </div>
        </li>
      ))}
    </ul>
  )
}

const MOST_WHEN = 400 // letters
const OF_SKILL: Partial<Record<keyof SkillTexts, number>> = { steps: 8, decide: 4 } // lines at least

/** How the assistant finds the reason for one kind of problem. */
function SkillFields({ space, now, change }: { space: string; now: Fill; change: (what: Partial<Fill>) => void }) {
  const steps = useRef<HTMLTextAreaElement>(null)
    const area = now.area ?? 'recording'
  const add = (name: string) => {
    const field = steps.current, text = now.steps ?? ''
    // Before somebody has clicked into the field, the end of the text is the right place.
    const next = withStep(text, field && document.activeElement !== field && !field.selectionEnd ? text.length : (field?.selectionEnd ?? text.length), name)
    change({ steps: next.text })
    requestAnimationFrame(() => { field?.focus(); field?.setSelectionRange(next.at, next.at) })
  }
  return (
    <>
      <fieldset className="skill-areas">
        <legend>What it is for</legend>
        {AREA_NAMES.map((x) => (
          <label key={x}><input type="radio" name="skill-area" checked={area === x} onChange={() => change({ area: x })} /> <span><b>{AREAS[x].title}</b><span className="muted small">{AREAS[x].about}</span></span></label>
        ))}
      </fieldset>
      {SKILL.map(([key, label, hint]) => (
        <div key={key} className="skill-text">
          <LongText label={label} hint={hint} least={OF_SKILL[key]} needed={key === 'when' || key === 'steps'} most={key === 'when' ? MOST_WHEN : undefined} box={key === 'steps' ? steps : undefined} value={now[key] ?? ''} set={(value) => change({ [key]: value })} />
          {key === 'steps' && <StepNames space={space} code={area === 'code'} add={add} />}
        </div>
      ))}
      <p className="muted small">The AI reads all of it again and again, so short skills work better.</p>
      <label className="check"><input type="checkbox" checked={now.draft ?? false} onChange={(e) => change({ draft: e.target.checked })} /> <span>Draft: the assistant only uses it when somebody chooses it for a question</span></label>
    </>
  )
}

/** Above a skill that the AI has written from wrong answers */
const Proposed = ({ of: { missed, improves } }: { of: Pick<SkillDraft, 'missed' | 'improves'> }) => (
  <Notice tone="warning">
    <span className="lines">The AI has written this skill. Read it, correct it and save it as a draft. Then try it with a recording whose cause you know.</span>
    {missed && <span className="lines"><b>What went wrong</b> {missed}</span>}
    {improves && <span className="lines">It improves “{improves.title}”. {improves.builtin ? 'When it is no draft any more, the assistant uses it instead of that one.' : 'When you use it for everybody, mark the old one as outdated.'}</span>}
  </Notice>
)

type Link = Pick<Fill, 'measurement_id' | 'analysis_id'>
/** One after the other. Each leaves the list when it is saved, so that nothing is there twice after an error. */
async function saveProposals(space: string, list: Proposal[], link: Link, tags: string[], saved: (id: number) => void, sharing: Mode = 'local') {
  for (const x of list.filter((y) => y.keep)) {
    await api.saveKnowledge(space, { kind: x.kind, title: x.title, text: x.text, tags, domain: x.domain, sharing, ...link })
    saved(x.id)
  }
}
const complete = (list: Proposal[]) => list.every((x) => !x.keep || (x.title.trim() && x.text.trim()))

const TITLES: Record<KnowledgeKind, string> = { rule: 'Voltage of the 12 V system', term: 'BMS', case: 'Engine stalls at a cold start, because the battery is weak', skill: 'Find out why the pedal feels soft', document: '' }

/** `leave`: without saving. `touched`: something was typed, which would be lost. */
export function EntryForm({ space, old, fill, proposal, patterns = [], recording, groups, done, leave, touched }: { space: string; old?: Old; fill: Fill; proposal?: Pick<SkillDraft, 'missed' | 'improves'>; patterns?: PatternChoice[]; recording: string; groups: Group[]; done: (x: KnowledgeEntry) => void; leave: () => void; touched: (on: boolean) => void }) {
  const client = useQueryClient()
  const ai = useAi()
  const [sharing, setSharing] = useState<Mode>('local')
  const [now, setNow] = useState(fill)
  const [tags, setTags] = useState((fill.tags ?? []).join(', '))
  const [evidence, setEvidence] = useState(old ? (old.evidence?.steps.map((x) => x.id) ?? []) : (fill.evidence ?? []))
  const [before, setBefore] = useState<{ now: Fill; evidence: string[] } | null>(null) // the AI has written it
  const [more, setMore] = useState<Proposal[]>([])
  const saved = useRef(old?.id) // the case, when only one of the proposals could not be saved
  const [here] = useState((): PatternChoice[] => [...(old?.pattern ? [{ why: 'As it is now', pattern: old.pattern }] : []), ...patterns, ...(recording && fill.kind === 'case' ? patternOfEvents(groups) : [])])
  const isCase = now.kind === 'case', isSkill = now.kind === 'skill'
  const { told, share, over } = useLetters(space, isSkill ? now : null)
  const answer = isCase ? ((old ? old.answer : now.analysis_id) ?? undefined) : undefined
  const which = (old ? old.cause : now.cause_number) ?? null // of its causes
  const change = (what: Partial<Fill>) => { touched(true); setNow((x) => ({ ...x, ...what })) }
  const { data: summary } = useQuery({ queryKey: ['knowledge', space, 'summary'], queryFn: () => api.knowledgeSummary(space), staleTime: 0 })
  const steps = useQuery({ queryKey: ['knowledge-steps', space, answer], queryFn: () => api.answerSteps(space, answer!, which), enabled: !!answer, staleTime: Infinity })
  const choices = [...here, ...(steps.data?.patterns ?? [])].filter((x, i, all) => all.findIndex((y) => describeSearch(y.pattern) === describeSearch(x.pattern)) === i)
  const draft = useMutation({
    mutationFn: () => {
      const { title, symptom, cause, proof, not_it, fix, lesson } = now
      // What the form was filled with is from the AI too. Only what a person has changed counts more than the conversation.
      const typed = Object.fromEntries(Object.entries({ title, symptom, cause, proof, not_it, fix, lesson }).filter(([key, text]) => text?.trim() && text !== fill[key as keyof CaseTexts | 'title']))
      return api.draftKnowledge(space, answer!, { ...(which !== null && { cause_number: which }), case: true, ...typed })
    },
    onSuccess: ({ case: written, more: found }: Draft) => {
      touched(true)
      setBefore({ now, evidence })
      setMore(proposed(found))
      if (!written) return
      const { evidence: proves, domain, ...texts } = written
      setNow({ ...now, ...Object.fromEntries(Object.entries(texts).filter(([, text]) => text)), ...(domain && !now.domain && { domain }) })
      if (proves.length) setEvidence([...new Set([...evidence, ...proves])].slice(0, MOST_STEPS))
    },
  })
  const undo = () => { setNow(before!.now); setEvidence(before!.evidence); setMore([]); setBefore(null) }
  const save = useMutation({
    mutationFn: async () => {
      const { kind, title, outdated = false, start_here = false, measurement_id, analysis_id = answer } = now
      const x = { ...now, ...(answer && { analysis_id: answer }), ...(which !== null && { cause_number: which }), tags: readTags(tags), outdated, start_here, evidence: isCase && (answer || old?.evidence) ? evidence : undefined }
      const entry = await (kind === 'document' ? api.describeDocument(old!.id, { title, tags: x.tags, domain: x.domain, outdated, start_here }) : api.saveKnowledge(space, { ...x, kind, ...(!old && !isSkill && { sharing }) }, saved.current))
      saved.current = entry.id
      await saveProposals(space, more, { measurement_id, analysis_id }, x.tags, (id) => setMore((list) => list.filter((y) => y.id !== id)), sharing === 'local' ? 'local' : 'review')
      return entry
    },
    onSuccess: async (x) => { touched(false); await refresh(client, x.id); done(x) },
  })
  const text = (key: keyof CaseTexts | 'text', label: string, hint: string, least = 2, needed = false) => <LongText key={key} label={label} hint={hint} least={least} needed={needed} value={now[key] ?? ''} set={(value) => change({ [key]: value })} />
  const missing = !now.title.trim() ? 'a title' : isCase && !now.symptom?.trim() ? 'the symptom' : isCase && !now.cause?.trim() ? 'the cause'
    : isSkill && !now.when?.trim() ? 'when to use it' : isSkill && !now.steps?.trim() ? 'how to do it'
    : (now.kind === 'rule' || now.kind === 'term') && !now.text?.trim() ? 'a text' : complete(more) ? '' : 'a title and a text for each rule and term'
  const busy = draft.isPending || save.isPending
  const offered = answer ? steps.data : (old?.evidence ?? undefined) // what the knowledge says about others is not offered, although a cause can name it
  const proves = offered?.steps.filter((x) => evidence.includes(x.id)).length ?? 0
  const keeps = [proves > 0 && count(proves, 'step'), more.some((x) => x.keep) && count(more.filter((x) => x.keep).length, 'more entry', 'more entries')].filter(Boolean).join(' and ')
  const rest = (
    <>
      {!old && !isSkill && <label>Sharing <SharingSelect value={sharing} set={setSharing} /><span className="muted small"> It stays in this workspace unless you choose something else. Then all members of the organization can read its title, tags and text.</span></label>}
      <DomainField space={space} value={now.domain ?? null} had={!!old?.domain} set={(domain) => change({ domain })} />
      <TagInput value={tags} set={(x) => { touched(true); setTags(x) }} known={tagsIn(summary?.sets ?? []).map((x) => x.tag)} hint="What it is for, such as the project, the vehicle and the version. Without a tag, it is for everything" />
      <label className="check"><input type="checkbox" checked={now.start_here ?? false} onChange={(e) => change({ start_here: e.target.checked })} /> <span>Start here: new colleagues read it first, in the overview</span></label>
      {old && <label className="check"><input type="checkbox" checked={now.outdated ?? false} onChange={(e) => change({ outdated: e.target.checked })} /> <span>Outdated: people still find it, but the assistant does not use it any more</span></label>}
    </>
  )
  return (
    <form className={`knowledge-form entry-form ${isCase ? 'case-form' : ''}`} onSubmit={(e: FormEvent) => { e.preventDefault(); if (!missing && !over && !busy) save.mutate() }}>
      <header>
        <h3>{old ? `Change this ${now.kind}` : `New ${now.kind}`}</h3>
        {answer && ai && <button type="button" title="The AI reads the whole conversation with all of its steps, and what you have written here. Nothing is saved before you do it" disabled={busy} onClick={() => draft.mutate()}><Icon name="spark" /> Write it with AI</button>}
      </header>
      {draft.isPending && <Spinner label="The AI reads the whole conversation. This can take a minute or two" />}
      {draft.error && <Notice tone="error">{draft.error.message}</Notice>}
      {proposal && <Proposed of={proposal} />}
      {before ? <Notice tone="warning">The AI has written this from the whole conversation. Please read and correct it: the next analysis relies on it. <button type="button" className="link" onClick={undo}>Undo</button></Notice>
        : old?.unread && !draft.isPending && <p className="muted small">Nobody has checked this text yet. Correct what is wrong, or empty a field, and save it: the next analysis relies on it.</p>}
      <fieldset className="plain" disabled={busy}>
        <label className="entry-title">Title<input value={now.title} maxLength={200} placeholder={TITLES[now.kind]} onChange={(e) => change({ title: e.target.value })} /></label>
        {isCase ? (
          <div className="case-columns">
            <div>
              {PARTS.map(([name, keys]) => (
                <section key={name}>
                  <h4>{name}</h4>
                  {keys.map((key) => { const [, label, hint] = CASE.find(([k]) => k === key)!; return text(key, label, hint, 2, key === 'symptom' || key === 'cause') })}
                </section>
              ))}
            </div>
            <div>
              {(answer || !!old?.evidence?.steps.length) && <ProofField of={offered} error={steps.error} chosen={evidence} set={(ids) => { touched(true); setEvidence(ids) }} />}
              <PatternField value={now.pattern ?? null} set={(pattern) => change({ pattern })} choices={choices} />
              {rest}
            </div>
          </div>
        ) : (
          <>
            {isSkill ? <SkillFields space={space} now={now} change={change} />
              : now.kind === 'rule' ? text('text', 'Rule', 'What must be true and when, such as: BatteryVoltage stays above 9 V while EngineState is Cranking.', 4)
              : now.kind === 'term' && text('text', 'What it means', 'In words that a new colleague knows, such as: Battery management system. It watches the cells of the battery.', 3)}
            {(now.kind === 'rule' || now.kind === 'term') && <Similar workspace={space} title={now.title} text={now.text ?? ''} open={null} without={old?.id} />}
            {rest}
          </>
        )}
        {more.length > 0 && (
          <section>
            <h4>Also worth keeping</h4>
            <p className="muted small">The AI has found this in the conversation, and it may help with other recordings too. Tick what is right. It is saved together with the case.</p>
            <Proposals space={space} list={more} set={setMore} />
          </section>
        )}
      </fieldset>
      <footer>
        <p className="small">
          {save.error ? <span className="error-text" role="alert">{save.error.message}</span>
            : missing ? <span className="muted">To save it, enter {missing}.</span>
            : over ? <span className="error-text">To save it, write it shorter, or make two skills of it.</span>
            : <span className="muted">{[now.measurement_id ? `Linked to ${recording === now.measurement_id ? 'this recording' : 'the recording of the question'}.` : !old && answer && 'Linked to the answer in the archive.', keeps && `Saved with ${keeps}.`].filter(Boolean).join(' ')}</span>}
        </p>
        {told && <span className="letters small"><span className={`meter ${over ? 'critical' : ''}`}><i style={{ width: `${Math.min(share, 1) * 100}%` }} /></span> <span className={over ? 'error-text' : 'muted'}>{told}</span></span>}
        <button type="button" disabled={save.isPending} onClick={leave}>Cancel</button>
        <button type="submit" className="primary" disabled={!!missing || over || busy}>Save</button>
      </footer>
    </form>
  )
}

/** Rules and terms from a conversation, without a case. The AI proposes them, and a person chooses. */
export function Learn({ space, from, tags: atFirst, done, leave, touched, children }: { space: string; from: Link & { analysis_id: string }; tags: string[]; done: () => void; leave: () => void; touched: (on: boolean) => void; children?: ReactNode }) {
  const client = useQueryClient()
  const [list, setList] = useState<Proposal[] | null>(null)
  const [tags, setTags] = useState(atFirst.join(', '))
  const { data, error, isFetching, refetch } = useQuery({
    queryKey: ['knowledge-draft', space, from.analysis_id], queryFn: () => api.draftKnowledge(space, from.analysis_id, { case: false }),
    staleTime: Infinity, retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false, // each time costs tokens
  })
  useEffect(() => { if (data) setList(proposed(data.more)) }, [data])
  const { data: summary } = useQuery({ queryKey: ['knowledge', space, 'summary'], queryFn: () => api.knowledgeSummary(space), staleTime: 0 })
  const save = useMutation({
    mutationFn: () => saveProposals(space, list!, from, readTags(tags), (id) => setList((now) => now!.filter((x) => x.id !== id))),
    onSuccess: async () => { touched(false); await refresh(client); done() },
  })
  const kept = list?.filter((x) => x.keep).length ?? 0
  const add = (kind: Proposal['kind']) => { touched(true); setList([...(list ?? []), ...proposed([{ kind, title: '', text: '', evidence: [] }]).map((x) => ({ ...x, keep: true }))]) }
  return (
    <form className="knowledge-form entry-form" onSubmit={(e: FormEvent) => { e.preventDefault(); if (kept && complete(list!)) save.mutate() }}>
      <header>
        <h3>Rules and terms from this conversation</h3>
        {list && !isFetching && <IconButton icon="retry" label="Ask the AI again" onClick={() => { if (!kept || confirm('Ask again? What you have changed here is lost.')) void refetch() }} />}
      </header>
      <p className="muted small">The AI looks for what may help with other recordings too: limits, normal values, how signals depend on each other, and what names mean. Tick what is right, and correct it. The assistant only uses what you save.</p>
      {children}
      {isFetching && <Spinner label="The AI reads the whole conversation. This can take a minute or two" />}
      {error && !isFetching && <Notice tone="error">{error.message} <button type="button" className="link" onClick={() => void refetch()}>Try again</button></Notice>}
      {!isFetching && list?.length === 0 && !save.isPending && <p className="empty">The AI has found nothing that is useful for other recordings.</p>}
      {!isFetching && !!list?.length && <Proposals space={space} list={list} set={(x) => { touched(true); setList(x) }} />}
      {!isFetching && (
        <>
          <p className="question-actions"><button type="button" onClick={() => add('rule')}><Icon name="plus" /> Add a rule</button><button type="button" onClick={() => add('term')}><Icon name="plus" /> Add a term</button></p>
          <TagInput value={tags} set={setTags} known={tagsIn(summary?.sets ?? []).map((x) => x.tag)} hint="What they are for, such as the project, the vehicle and the version. Without a tag, they are for everything" />
        </>
      )}
      <footer>
        <p className="small">{save.error ? <span className="error-text" role="alert">{save.error.message}</span> : kept > 0 && !complete(list!) && <span className="muted">Each needs a title and a text.</span>}</p>
        <button type="button" disabled={save.isPending} onClick={leave}>Cancel</button>
        <button type="submit" className="primary" disabled={!kept || !complete(list!) || save.isPending}>{kept ? `Save ${count(kept, 'entry', 'entries')}` : 'Save'}</button>
      </footer>
    </form>
  )
}
