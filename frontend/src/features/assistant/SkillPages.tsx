import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Fragment, type ReactNode, useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { Skill, SkillTexts } from '../../api/types'
import { Choice } from '../../shared/Choice'
import { download } from '../../shared/download'
import { formatCount, formatWhen } from '../../shared/format'
import { Icon, IconButton, type IconName, Notice, Spinner } from '../../shared/ui'
import { useAi } from '../analysis/ai'
import { useAssistant } from './assistant'
import type { Fill } from './EntryForm'
import { count, type KnowledgeView } from './KnowledgeDialog'
import template from './skill-template.md?raw'
import { AREA_NAMES, AREAS, blocksOf, choosable, type From, importSkills, lettersOf, partsOfText, refreshSkills, SKILL, skillsWith, STATES, trySkill, usageOf, useSkills } from './skills'

type Go = (view: KnowledgeView) => void
/** For the open recording, with an AI. Else there is nothing to try a skill with */
type Try = ((id: string) => void) | null

export const useTry = (recording: string, close: () => void): Try => {
  const ai = useAi()
  return recording && ai ? (id) => { close(); trySkill(id) } : null
}

const State = ({ of }: { of: Skill['state'] }) => (of === 'on' ? null : <span className={`tag ${of === 'outdated' ? 'outdated' : ''}`} title={STATES[of].why}>{STATES[of].tag}</span>)

/** What the list shows. It stays while somebody reads a skill and comes back. */
export interface Looks { text: string; from: From }
const FROM: Record<From, string> = { all: 'All', own: 'Your team', builtin: 'Meadas' }

const viewOf = (x: Skill): KnowledgeView => (x.builtin ? { show: 'skill', id: x.id } : { show: 'entry', id: x.id, skill: true })
const authorOf = (x: Skill) => (x.builtin ? 'Comes with Meadas' : [x.domain, x.by, x.updated_at && formatWhen(x.updated_at)].filter(Boolean).join(' · '))

/** All skills that the assistant has in this workspace, and those that it does not use now. */
export function SkillList({ space, edit, looks, setLooks, go }: { space: string; edit: boolean; looks: Looks; setLooks: (looks: Looks) => void; go: Go }) {
  const client = useQueryClient()
  const ai = useAi()
  const { data: x, error } = useSkills(space)
  const add = useMutation({ mutationFn: (files: File[]) => importSkills(space, files), onSuccess: ({ added }) => refreshSkills(client, added[0]?.id) })
  const all = x?.skills ?? [], own = skillsWith(all, '', 'own').length
  const found = skillsWith(all, looks.text, looks.from)
  const choose = () => {
    const input = Object.assign(document.createElement('input'), { type: 'file', multiple: true, accept: '.md,.markdown' })
    input.onchange = () => { if (input.files?.length) add.mutate([...input.files]) }
    input.click()
  }
  return (
    <div className="skills">
      <header>
        <h3>Skills</h3>
        {edit && (
          <>
            <button type="button" title="A Markdown file with all parts of a skill and what to write into each, to write one in an editor. Then import it" onClick={() => download(new Blob([template], { type: 'text/markdown' }), 'Meadas skill template.md')}><Icon name="download" /> Download template</button>
            <button type="button" title="Markdown files (.md) of another workspace, or in the format SKILL.md of other tools. Each becomes a draft" disabled={add.isPending} onClick={choose}><Icon name="upload" /> Import files</button>
            {ai && <button type="button" title="The AI compares answers that were wrong with what it really was, and proposes a skill that helps the next time" onClick={() => go({ show: 'wrong' })}><Icon name="spark" /> Learn from wrong answers</button>}
            <button type="button" className="primary" onClick={() => go({ show: 'form', fill: { kind: 'skill', title: '', area: 'recording', draft: true } })}><Icon name="plus" /> New skill</button>
          </>
        )}
      </header>
      <p className="muted small">A skill says how to find the reason for one kind of problem: what to look at, in which order, and how to decide. The assistant chooses the ones that fit to a question, and works as they say. Write down how your team does it, so that everybody gets better answers.</p>
      {error && <Notice tone="error">{error.message}</Notice>}
      {add.data && add.data.added.length > 0 && <p className="small" role="status">{count(add.data.added.length, 'skill was added as a draft. Read it', 'skills were added as drafts. Read them')} before everybody uses {add.data.added.length === 1 ? 'it' : 'them'}.</p>}
      {!!add.data?.failed.length && <Notice tone="error"><span className="lines">{add.data.failed.join('\n')}</span></Notice>}
      {!x && !error && <Spinner label="Loading" />}
      {x && (
        <div className="skill-tools">
          <label className="search"><Icon name="search" /><input type="search" placeholder="Search in the skills" aria-label="Search in the skills" value={looks.text} onChange={(e) => setLooks({ ...looks, text: e.target.value })} /></label>
          <div className="segmented" role="group" aria-label="Who has written them">
            {(Object.keys(FROM) as From[]).map((from) => <button key={from} type="button" aria-pressed={looks.from === from} onClick={() => setLooks({ ...looks, from })}>{FROM[from]} <span className="muted">{formatCount(skillsWith(all, looks.text, from).length)}</span></button>)}
          </div>
        </div>
      )}
      {x && !found.length && <p className="empty" role="status">{looks.text.trim() ? `Nothing matches “${looks.text.trim()}”.` : 'Your team has not written a skill yet.'}</p>}
      {AREA_NAMES.map((area) => ({ area, some: found.filter((s) => s.area === area) })).filter((g) => g.some.length).map(({ area, some }) => (
        <section key={area}>
          <h4>{AREAS[area].title}</h4>
          <p className="muted small">{AREAS[area].about}.</p>
          <ul className="knowledge-list">
            {some.map((s) => (
              <li key={s.id} className={s.state === 'on' || s.state === 'draft' ? '' : 'not-used'}>
                <button type="button" className="entry" onClick={() => go(viewOf(s))}>
                  <span><b>{s.title}</b><State of={s.state} />{s.tags.map((t) => <span key={t} className="tag">{t}</span>)}</span>
                  <span className="excerpt">{s.texts.when}</span>
                  <span className="muted small">{authorOf(s)}</span>
                </button>
                <Icon name="right" />
              </li>
            ))}
          </ul>
        </section>
      ))}
      {x && own > 0 && <p className="muted small">{formatCount(own)} of at most {count(x.most, 'own skill')}.</p>}
    </div>
  )
}

const MOST_AT_ONCE = 5 // answers that the AI reads for one skill

/** Answers that did not name the cause, now that people know it. From some of them the AI writes a skill, which a person reads, corrects and saves. */
export function WrongAnswers({ space, go }: { space: string; go: Go }) {
  const [chosen, setChosen] = useState<string[]>([])
  const { data, error } = useQuery({ queryKey: ['knowledge', space, 'wrong'], queryFn: () => api.wrongAnswers(space), staleTime: 0 })
  const write = useMutation({ mutationFn: () => api.draftSkill(space, chosen) })
  const { data: found } = write
  useEffect(() => {
    if (!found) return
    const { missed, improves, ...fill } = found
    go({ show: 'form', fill: { kind: 'skill', ...fill, replaces: improves?.builtin ? improves.id : undefined, draft: true }, proposal: { missed, improves } })
  }, [found]) // eslint-disable-line react-hooks/exhaustive-deps
  const failed = error ?? write.error
  const turn = (id: string, on: boolean) => setChosen(on ? [...chosen, id] : chosen.filter((x) => x !== id))
  return (
    <>
      <h3>Learn from wrong answers</h3>
      <p className="muted small">The assistant did not name the cause of these problems, or named a wrong one too, and somebody has written down what it really was. Choose answers about the same kind of problem. The AI compares them with the real cause and proposes a skill, so that the assistant looks at the right place the next time. Nothing is saved before you have read it.</p>
      {failed && <Notice tone="error">{failed.message}</Notice>}
      {!data && !error && <Spinner label="Loading" />}
      {data?.length === 0 && <p className="empty">There is no such answer. An answer comes here when its causes were wrong and somebody has said what it was.</p>}
      {!!data?.length && (
        <>
          <ul className="knowledge-list questions">
            {data.map((x) => (
              <li key={x.id}>
                <label className="check"><input type="checkbox" checked={chosen.includes(x.id)} disabled={write.isPending || (!chosen.includes(x.id) && chosen.length >= MOST_AT_ONCE)} onChange={(e) => turn(x.id, e.target.checked)} /> <b className="lines">{x.question}</b></label>
                <span className="muted small">{x.filename} · {x.by} · {formatWhen(x.created_at)}</span>
                <span className="small">{x.said.length ? <>The assistant said{x.named && ' too'}: {x.said.join('; ')}</> : 'The assistant named no cause'}</span>
                <span className="small">What it was: <button type="button" className="link small" onClick={() => go({ show: 'entry', id: x.case.id })}>{x.case.title}</button></span>
                {x.skills.length > 0 && <span className="small">Skill from it: {x.skills.map((s, i) => <Fragment key={s.id}>{i > 0 && ', '}<button type="button" className="link small" onClick={() => go({ show: 'entry', id: s.id, skill: true })}>{s.title}</button></Fragment>)}</span>}
              </li>
            ))}
          </ul>
          <p className="question-actions">
            <button type="button" className="primary" disabled={!chosen.length || write.isPending} onClick={() => write.mutate()}><Icon name="spark" /> Propose a skill</button>
            <span className="muted small">{chosen.length ? `${count(chosen.length, 'answer')} chosen, at most ${MOST_AT_ONCE}` : `Choose 1 to ${MOST_AT_ONCE} answers`}</span>
          </p>
          {write.isPending && <Spinner label="The AI reads these conversations. This can take a minute or two" />}
        </>
      )}
    </>
  )
}

/** With the names of steps in bold, as people have written them */
const Line = ({ text }: { text: string }) => <>{partsOfText(text).map((p, i) => (p.kind === 'bold' ? <b key={i}>{p.text}</b> : p.kind === 'code' ? <code key={i}>{p.text}</code> : <Fragment key={i}>{p.text}</Fragment>))}</>

const Text = ({ text }: { text: string }) => <>{blocksOf(text).map((x, i) => (
  x.kind === 'text' ? <p key={i} className="lines"><Line text={x.text} /></p>
    : x.kind === 'steps' ? <ol key={i}>{x.items.map((y, n) => <li key={n} value={y.number} className="lines"><Line text={y.text} /></li>)}</ol>
    : <ul key={i}>{x.items.map((y, n) => <li key={n} className="lines"><Line text={y.text} /></li>)}</ul>
))}</>

export const SkillText = ({ of }: { of: SkillTexts }) => <div className="skill-parts">{SKILL.filter(([key]) => of[key]).map(([key, name]) => <section key={key}><h4>{name}</h4><div><Text text={of[key]!} /></div></section>)}</div>

const LOOK: Record<Skill['state'], IconName> = { on: 'check', draft: 'edit', outdated: 'warning', off: 'pause', replaced: 'swap' }
/** Whether the assistant uses a skill, with the button that changes it */
const InUse = ({ of, action, children }: { of: Skill['state']; action?: ReactNode; children: ReactNode }) => (
  <div className={`skill-state ${of}`} role="status">
    <Icon name={LOOK[of]} />
    <p><b>{of === 'on' ? 'In use' : STATES[of].tag}</b> <span>{children}</span></p>
    {action}
  </div>
)

function SaveFile({ space, id }: { space: string; id: string }) {
  const save = useMutation({ mutationFn: () => api.skillFile(space, id), onSuccess: ({ name, text }) => download(new Blob([text], { type: 'text/markdown' }), name) })
  return (
    <>
      <button type="button" title="As a Markdown file, for another workspace or to keep it with the source code" disabled={save.isPending} onClick={() => save.mutate()}><Icon name="download" /> Save as file</button>
      {save.error && <Notice tone="error">{save.error.message}</Notice>}
    </>
  )
}

const TryButton = ({ id, test }: { id: string; test: (id: string) => void }) => <button type="button" title="Asks the next question in this recording with this skill" onClick={() => test(id)}><Icon name="play" /> Try it in this recording</button>

const CHOSEN = 'The assistant chooses it when it fits to a question.'

/** One that comes with Meadas. It is the same in every workspace, so nobody can change it, but a workspace can have an own version. */
export function BuiltIn({ space, id, edit, go, test }: { space: string; id: string; edit: boolean; go: Go; test: Try }) {
  const client = useQueryClient()
  const { data, error } = useSkills(space)
  const turn = useMutation({ mutationFn: (on: boolean) => api.switchSkill(space, id, on), onSuccess: () => refreshSkills(client) })
  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!data) return <Spinner label="Loading" />
  const x = data.skills.find((s) => s.id === id)
  if (!x) return <p className="empty">This skill does not come with this version of Meadas.</p>
  const instead = data.skills.find((s) => s.replaces === id)
  const own = (s: Skill) => <button type="button" className="link" onClick={() => go(viewOf(s))}>{s.title}</button>
  const copy = (): Fill => ({ kind: 'skill', title: x.title, ...x.texts, area: x.area, replaces: id, draft: true })
  return (
    <article className="knowledge-entry">
      <header><h3>{x.title}</h3></header>
      <p className="muted small">Comes with Meadas · {AREAS[x.area].title} · {usageOf(x)}</p>
      <InUse of={x.state} action={edit && x.state !== 'replaced' && <button type="button" title={x.state === 'off' ? 'The assistant uses it again in this workspace' : 'The assistant does not use it in this workspace any more'} disabled={turn.isPending} onClick={() => turn.mutate(x.state === 'off')}>{x.state === 'off' ? 'Switch on' : 'Switch off'}</button>}>
        {x.state === 'on' ? CHOSEN : x.state === 'replaced' && instead ? <>The assistant uses the version of this workspace instead: {own(instead)}</> : `${STATES[x.state].why}.`}
        {instead && x.state !== 'replaced' && <> There is a version of this workspace, which is not in use: {own(instead)}</>}
      </InUse>
      <p className="question-actions skill-actions">
        {test && x.state === 'on' && <TryButton id={id} test={test} />}
        {edit && !instead && <button type="button" title="A copy that you can change, with your signals and limits. When it is no draft any more, the assistant uses it instead of this one" onClick={() => go({ show: 'form', fill: copy() })}><Icon name="edit" /> Make an own version</button>}
        <SaveFile space={space} id={id} />
      </p>
      {turn.error && <Notice tone="error">{turn.error.message}</Notice>}
      <SkillText of={x.texts} />
    </article>
  )
}

/** Above the texts of an own skill: whether the assistant uses it, and whether it has helped. */
export function OwnSkill({ space, id, edit, go, test }: { space: string; id: string; edit: boolean; go: Go; test: Try }) {
  const client = useQueryClient()
  const { data } = useSkills(space)
  const mark = useMutation({ mutationFn: (draft: boolean) => api.markKnowledge(space, { ids: [id], draft }), onSuccess: () => refreshSkills(client, id) })
  const x = data?.skills.find((s) => s.id === id)
  if (!x) return null
  const from = data!.skills.find((s) => s.builtin && s.id === x.replaces)
  return (
    <>
      <p className="muted small skill-facts">{AREAS[x.area].title} · {usageOf(x)}{from && <> Made from <button type="button" className="link small" onClick={() => go({ show: 'skill', id: from.id })}>{from.title}</button>.</>}</p>
      <InUse of={x.state} action={edit && (x.state === 'draft' ? <button type="button" className="primary" title="From now on, the assistant chooses it when it fits to a question" disabled={mark.isPending} onClick={() => mark.mutate(false)}><Icon name="check" /> Use it for everybody</button>
        : x.state === 'on' && <button type="button" title="The assistant does not choose it by itself any more, for example while you change it" disabled={mark.isPending} onClick={() => mark.mutate(true)}>Back to draft</button>)}>
        {x.state === 'on' ? CHOSEN : `${STATES[x.state].why}.`}{edit && x.state === 'draft' && ' Try it with a recording whose cause you know, and then let everybody use it.'}
      </InUse>
      <p className="question-actions skill-actions">
        {test && (x.state === 'on' || x.state === 'draft') && <TryButton id={id} test={test} />}
        <SaveFile space={space} id={id} />
      </p>
      {mark.error && <Notice tone="error">{mark.error.message}</Notice>}
    </>
  )
}

/** Below the field with the steps: the names of what the assistant can do, so that it knows what is meant. */
export function StepNames({ space, code, add }: { space: string; code: boolean; add: (step: string) => void }) {
  const { data } = useSkills(space)
  if (!data) return null
  return (
    <div className="folder-tags" role="group" aria-label="Steps of the assistant">
      <span className="muted small">Put in a step of the assistant</span>
      {data.actions.filter((x) => code || !x.code).map((x) => <button key={x.title} type="button" className="tag" onClick={() => add(x.title)}>{x.title}</button>)}
    </div>
  )
}

/** The limits of a skill: the AI reads all of it in each step. */
export function useLetters(space: string, texts: SkillTexts | null): { told: string; share: number; over: boolean } {
  const { data } = useSkills(texts ? space : null)
  if (!texts || !data) return { told: '', share: 0, over: false }
  const n = lettersOf(texts)
  return { told: `${formatCount(n)} of ${formatCount(data.most_letters)} letters`, share: n / data.most_letters, over: n > data.most_letters }
}

const BY_ITSELF = { id: '', title: 'The assistant chooses', about: 'It takes the skills that fit to your question' }
/** Beside the list, so that people can choose without opening each skill */
const About = ({ of }: { of?: Skill }) => (of ? (
  <>
    <h4>{of.title}</h4>
    <p className="muted small">{authorOf(of)}</p>
    {of.state === 'draft' && <p className="small"><State of="draft" /> Only used when somebody chooses it</p>}
    <SkillText of={of.texts} />
  </>
) : (
  <>
    <h4>{BY_ITSELF.title}</h4>
    <p>The assistant reads the title and “When to use it” of each skill, and works with those that fit to your question. This is right for most questions.</p>
    <p>Choose a skill yourself when you know which method is right, or to try a new one. The assistant then only uses this one.</p>
  </>
))
/** Which skill the next question uses. Most people leave it to the assistant. `code`: the question has source code */
export function SkillChoice({ space, code, know, disabled }: { space: string; code: boolean; know: Go; disabled: boolean }) {
  const { data } = useSkills(space)
  const chosen = useAssistant((s) => s.skill)
  if (!data) return null
  const there = choosable(data.skills, code)
  const all = there.flatMap((g) => g.some), x = all.find((s) => s.id === chosen)
  const option = (group: string) => (s: Skill) => ({ id: s.id, title: s.title, about: s.texts.when, group, ...(s.state === 'draft' && { tag: STATES.draft.tag }) })
  const gone = chosen && !x ? data.skills.find((s) => s.id === chosen) : undefined
  return (
    <div className="ask-setting">
      <span className="ask-label"><Icon name="checks" /> Skill</span>
      <div>
        <div className="ask-field">
          <Choice label="Skill" title="How the assistant works on this question" disabled={disabled} chosen={x?.id ?? ''} now={{ title: x?.title ?? BY_ITSELF.title }}
            options={[BY_ITSELF, ...skillsWith(all, '', 'own').map(option(FROM.own)), ...there.flatMap((g) => skillsWith(g.some, '', 'builtin').map(option(AREAS[g.area].title)))]}
            details={(id) => <About of={all.find((s) => s.id === id)} />}
            actions={[{ label: 'All skills', icon: 'book', onClick: () => know({ show: 'skills' }) }]} onPick={(id) => useAssistant.setState({ skill: id || null })} />
          {x && <button type="button" onClick={() => know(viewOf(x))}>What it says</button>}
          {x && <IconButton icon="close" label="Let the assistant choose" disabled={disabled} onClick={() => useAssistant.setState({ skill: null })} />}
        </div>
        {gone?.area === 'code' && !code && <span className="small">“{gone.title}” needs source code. Choose it too.</span>}
      </div>
    </div>
  )
}

/** The chosen skill, if the question can use it now */
export function useChosenSkill(space: string | null, code: boolean): string | undefined {
  const { data } = useSkills(space)
  const chosen = useAssistant((s) => s.skill)
  return choosable(data?.skills ?? [], code).flatMap((g) => g.some).find((s) => s.id === chosen)?.id
}
