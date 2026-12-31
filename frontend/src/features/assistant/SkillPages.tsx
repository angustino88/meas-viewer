import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Fragment } from 'react'
import { api } from '../../api/client'
import type { Skill, SkillTexts } from '../../api/types'
import { Choice } from '../../shared/Choice'
import { download } from '../../shared/download'
import { formatCount } from '../../shared/format'
import { Icon, Notice, Spinner } from '../../shared/ui'
import { useAi } from '../analysis/ai'
import { useAssistant } from './assistant'
import type { Fill } from './EntryForm'
import { count, date, type KnowledgeView } from './KnowledgeDialog'
import template from './skill-template.md?raw'
import { AREA_NAMES, AREAS, choosable, importSkills, lettersOf, partsOfText, refreshSkills, SKILL, STATES, trySkill, usageOf, useSkills } from './skills'

type Go = (view: KnowledgeView) => void
/** For the open recording, with an AI. Else there is nothing to try a skill with */
type Try = ((id: string) => void) | null

export const useTry = (recording: string, close: () => void): Try => {
  const ai = useAi()
  return recording && ai ? (id) => { close(); trySkill(id) } : null
}

const State = ({ of }: { of: Skill['state'] }) => (of === 'on' ? null : <span className={`tag ${of === 'outdated' ? 'outdated' : ''}`} title={STATES[of].why}>{STATES[of].tag}</span>)

/** All skills that the assistant has in this workspace, and those that it does not use now. */
export function SkillList({ space, edit, go }: { space: string; edit: boolean; go: Go }) {
  const client = useQueryClient()
  const { data: x, error } = useSkills(space)
  const add = useMutation({ mutationFn: (files: File[]) => importSkills(space, files), onSuccess: ({ added }) => refreshSkills(client, added[0]?.id) })
  const own = x?.skills.filter((s) => !s.builtin).length ?? 0
  const choose = () => {
    const input = Object.assign(document.createElement('input'), { type: 'file', multiple: true, accept: '.md,.markdown' })
    input.onchange = () => { if (input.files?.length) add.mutate([...input.files]) }
    input.click()
  }
  const facts = (s: Skill) => [s.builtin ? 'Comes with Meadas' : [s.domain, s.by, s.updated_at && date(s.updated_at)].filter(Boolean).join(' · '), s.answers > 0 && `used in ${count(s.answers, 'answer')}`].filter(Boolean).join(' · ')
  return (
    <div className="skills">
      <h3>Skills</h3>
      <p className="muted small">A skill says how to find the reason for one kind of problem: what to look at, in which order, and how to decide. The assistant chooses the ones that fit to a question, and works as they say. Write down how your team does it, so that everybody gets better answers.</p>
      {edit && (
        <p className="question-actions">
          <button type="button" onClick={() => go({ show: 'form', fill: { kind: 'skill', title: '', area: 'recording', draft: true } })}><Icon name="plus" /> New skill</button>
          <button type="button" title="Markdown files (.md) of another workspace, or in the format SKILL.md of other tools. Each becomes a draft" disabled={add.isPending} onClick={choose}><Icon name="upload" /> Import files</button>
          <button type="button" title="A Markdown file with all parts of a skill and what to write into each, to write one in an editor. Then import it" onClick={() => download(new Blob([template], { type: 'text/markdown' }), 'Meadas skill template.md')}><Icon name="download" /> Download template</button>
        </p>
      )}
      {error && <Notice tone="error">{error.message}</Notice>}
      {add.data && add.data.added.length > 0 && <p className="small" role="status">{count(add.data.added.length, 'skill was added as a draft. Read it', 'skills were added as drafts. Read them')} before everybody uses {add.data.added.length === 1 ? 'it' : 'them'}.</p>}
      {!!add.data?.failed.length && <Notice tone="error"><span className="lines">{add.data.failed.join('\n')}</span></Notice>}
      {!x && !error && <Spinner label="Loading" />}
      {x && AREA_NAMES.map((area) => (
        <section key={area}>
          <h4>{AREAS[area].title}</h4>
          <p className="muted small">{AREAS[area].about}.</p>
          <ul className="knowledge-list">
            {x.skills.filter((s) => s.area === area).map((s) => (
              <li key={s.id} className={s.state === 'on' || s.state === 'draft' ? '' : 'not-used'}>
                <button type="button" className="entry" onClick={() => go(s.builtin ? { show: 'skill', id: s.id } : { show: 'entry', id: s.id, skill: true })}>
                  <b>{s.title}</b> <span className="muted small">{facts(s)}</span><State of={s.state} />{s.tags.map((t) => <span key={t} className="tag">{t}</span>)}
                  <span className="small excerpt">{s.texts.when}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
      {x && own > 0 && <p className="muted small">{formatCount(own)} of at most {count(x.most, 'own skill')}.</p>}
    </div>
  )
}

/** With the names of steps in bold, as people have written them */
const Text = ({ text }: { text: string }) => <p className="lines">{partsOfText(text).map((p, i) => (p.kind === 'bold' ? <b key={i}>{p.text}</b> : p.kind === 'code' ? <code key={i}>{p.text}</code> : <Fragment key={i}>{p.text}</Fragment>))}</p>

export const SkillText = ({ of }: { of: SkillTexts }) => <>{SKILL.filter(([key]) => of[key]).map(([key, name]) => <section key={key}><h4 className="muted small">{name}</h4><Text text={of[key]!} /></section>)}</>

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
  const own = (): Fill => ({ kind: 'skill', title: x.title, ...x.texts, area: x.area, replaces: id, draft: true })
  return (
    <article className="knowledge-entry">
      <header><h3>{x.title}</h3></header>
      <p className="muted small">Comes with Meadas · {AREAS[x.area].title} · {usageOf(x)}</p>
      {x.state !== 'on' && <div className="knowledge-marks"><State of={x.state} /></div>}
      {instead && <p className="small">{instead.state === 'on' ? 'The assistant uses the version of this workspace instead' : 'There is a version of this workspace, which is not in use'}: <button type="button" className="link" onClick={() => go({ show: 'entry', id: instead.id, skill: true })}>{instead.title}</button></p>}
      <p className="question-actions skill-actions">
        {test && x.state === 'on' && <TryButton id={id} test={test} />}
        {edit && !instead && <button type="button" title="A copy that you can change, with your signals and limits. When it is no draft any more, the assistant uses it instead of this one" onClick={() => go({ show: 'form', fill: own() })}><Icon name="edit" /> Make an own version</button>}
        {edit && x.state !== 'replaced' && <button type="button" title={x.state === 'off' ? 'The assistant uses it again in this workspace' : 'The assistant does not use it in this workspace any more'} disabled={turn.isPending} onClick={() => turn.mutate(x.state === 'off')}>{x.state === 'off' ? 'Switch on' : 'Switch off'}</button>}
        <SaveFile space={space} id={id} />
      </p>
      {turn.error && <Notice tone="error">{turn.error.message}</Notice>}
      <div className="text"><SkillText of={x.texts} /></div>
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
      {x.state === 'draft' && <Notice tone="warning">This is a draft. The assistant only uses it when somebody chooses it for a question.{edit && ' Try it with a recording whose cause you know, and then let everybody use it.'}</Notice>}
      <p className="question-actions skill-actions">
        {test && (x.state === 'on' || x.state === 'draft') && <TryButton id={id} test={test} />}
        {edit && x.state === 'draft' && <button type="button" className="primary" title="From now on, the assistant chooses it when it fits to a question" disabled={mark.isPending} onClick={() => mark.mutate(false)}><Icon name="check" /> Use it for everybody</button>}
        {edit && x.state === 'on' && <button type="button" title="The assistant does not choose it by itself any more, for example while you change it" disabled={mark.isPending} onClick={() => mark.mutate(true)}>Back to draft</button>}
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
export function useLetters(space: string, texts: SkillTexts | null): { told: string; over: boolean } {
  const { data } = useSkills(texts ? space : null)
  if (!texts || !data) return { told: '', over: false }
  const n = lettersOf(texts)
  return { told: `${formatCount(n)} of ${formatCount(data.most_letters)} letters`, over: n > data.most_letters }
}

const BY_ITSELF = { id: '', title: 'The assistant chooses', about: 'It takes the skills that fit to your question' }
/** Which skill the next question uses. Most people leave it to the assistant. `code`: the question has source code */
export function SkillChoice({ space, code, know, disabled }: { space: string; code: boolean; know: Go; disabled: boolean }) {
  const { data } = useSkills(space)
  const chosen = useAssistant((s) => s.skill)
  if (!data) return null
  const there = choosable(data.skills, code)
  const x = there.flatMap((g) => g.some).find((s) => s.id === chosen)
  const gone = chosen && !x ? data.skills.find((s) => s.id === chosen) : undefined
  return (
    <div className="ask-setting">
      <span className="ask-label"><Icon name="checks" /> Skill</span>
      <div>
        <div className="ask-field">
          <Choice label="Skill" title="How the assistant works on this question" disabled={disabled} chosen={x?.id ?? ''} now={{ title: x?.title ?? BY_ITSELF.title }}
            options={[BY_ITSELF, ...there.flatMap((g) => g.some.map((s) => ({ id: s.id, title: s.title, about: s.texts.when, group: AREAS[g.area].title, ...(s.state === 'draft' && { tag: STATES.draft.tag }) })))]}
            actions={[{ label: 'All skills', icon: 'book', onClick: () => know({ show: 'skills' }) }]} onPick={(id) => useAssistant.setState({ skill: id || null })} />
          {x && <button type="button" onClick={() => know(x.builtin ? { show: 'skill', id: x.id } : { show: 'entry', id: x.id, skill: true })}>What it says</button>}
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
