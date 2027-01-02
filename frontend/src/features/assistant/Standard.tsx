import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { StandardAnswer, StandardInput, StandardQuestion, Verdict } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { useAi, useAiWhere } from '../analysis/ai'
import { AiWhere } from '../analysis/AiWhere'
import { readTags } from '../files/folders'
import { LIKELIHOOD } from './assistant'
import { tagsIn } from './documents'
import { type KnowledgeView, TagInput } from './KnowledgeDialog'
import { answered, changeOf, keepTest, listKey, runTest, scoreOf, stopTest, testKey, useTesting, VERDICTS } from './testing'

const when = (text: string) => new Date(text).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })
const questions = (n: number) => `${formatCount(n)} question${n === 1 ? '' : 's'}`

/** The questions with a confirmed answer, and the tests with them. */
export function Standard({ space, edit, recording, go }: { space: string; edit: boolean; recording: string; go: (view: KnowledgeView) => void }) {
  const client = useQueryClient()
  const available = useAi()
  const [starting, setStarting] = useState(false)
  const { data, error } = useQuery({ queryKey: listKey(space), queryFn: () => api.standard(space), staleTime: 0 })
  const refresh = () => client.invalidateQueries({ queryKey: ['standard', space] })
  const remove = useMutation({ mutationFn: (id: string) => api.removeStandard(space, id), onSuccess: refresh })
  const forget = useMutation({ mutationFn: (id: string) => api.removeTest(space, id), onSuccess: refresh })
  const failed = error ?? remove.error ?? forget.error
  const asked = data?.questions ?? []
  return (
    <>
      <div className="standard-head">
        <h3>Standard questions</h3>
        {edit && <button type="button" onClick={() => go({ show: 'standard-form', fill: { measurement_id: recording, question: '', expected: '', tags: [] } })}><Icon name="plus" /> New standard question</button>}
        {edit && available && asked.length > 0 && !starting && <button type="button" className="primary" onClick={() => setStarting(true)}>Test the assistant</button>}
      </div>
      <p className="muted small">Real questions with a confirmed answer. A test runs all of them and compares the answers, which shows the effect of new documents or a different AI model.</p>
      {failed && <Notice tone="error">{failed.message}</Notice>}
      {starting && <Start space={space} count={asked.length} cancel={() => setStarting(false)} started={(id) => go({ show: 'test', id })} />}
      {!data && !error && <Spinner label="Loading" />}
      {data && !asked.length && <p className="empty">{edit ? 'No standard questions yet. Start with 5 solved problems: the recording, the question and the actual cause.' : 'No standard questions yet.'}</p>}
      {asked.length > 0 && (
        <ul className="knowledge-list standard">
          {asked.map((x) => (
            <li key={x.id}>
              <div>
                <p><b>{x.question}</b> <span className="muted small"><a href={`#/m/${x.measurement_id}`}>{x.filename}</a> · {x.by}</span>{x.tags.map((t) => <span key={t} className="tag">{t}</span>)}</p>
                <p className="small">Confirmed: {x.expected}</p>
              </div>
              {edit && <IconButton icon="edit" label="Change this question" onClick={() => go({ show: 'standard-form', old: x, fill: x })} />}
              {edit && <IconButton icon="trash" label="Delete this question" disabled={remove.isPending} onClick={() => { if (confirm('Delete this standard question? The tests that have asked it keep its answers.')) remove.mutate(x.id) }} />}
            </li>
          ))}
        </ul>
      )}
      {!!data?.tests.length && (
        <table className="standard-tests">
          <thead><tr><th>Test</th><th>Result</th><th>What was new</th><th>AI model</th><th>Knowledge</th>{edit && <th aria-label="Delete" />}</tr></thead>
          <tbody>
            {data.tests.map((x) => (
              <tr key={x.id}>
                <td><button type="button" className="link" onClick={() => go({ show: 'test', id: x.id })}>{when(x.created_at)}</button></td>
                <td><b>{scoreOf(x)}</b>{answered(x) < x.questions && <span className="muted small"> not finished</span>}</td>
                <td>{x.note}</td>
                <td>{x.model}</td>
                <td>{formatCount(x.entries)} {x.entries === 1 ? 'entry' : 'entries'}</td>
                {edit && <td><IconButton icon="trash" label="Delete this test" disabled={forget.isPending} onClick={() => { if (confirm('Delete this test and its answers?')) forget.mutate(x.id) }} /></td>}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}

/** What a test costs is said before it starts. */
function Start({ space, count, cancel, started }: { space: string; count: number; cancel: () => void; started: (id: string) => void }) {
  const [note, setNote] = useState('')
  const start = useMutation({
    mutationFn: () => api.startTest(space, { note, where: useAiWhere.getState().where }),
    onSuccess: (now) => { keepTest(space, now); void runTest(space, now.id); started(now.id) },
  })
  return (
    <form className="knowledge-form" onSubmit={(e: FormEvent) => { e.preventDefault(); start.mutate() }}>
      <label>Changes since the last test<input autoFocus value={note} maxLength={200} placeholder="200 documents of Release 4 added" onChange={(e) => setNote(e.target.value)} /></label>
      <AiWhere disabled={start.isPending} />
      <p className="muted small">This test sends {formatCount(count * 6)} to {formatCount(count * 20)} times for {questions(count)}to the AI. It consumes tokens and can take some time. Keep this page open until the test is complete. You can continue working.</p>
      {start.error && <Notice tone="error">{start.error.message}</Notice>}
      <footer><button type="button" onClick={cancel}>Cancel</button><button type="submit" className="primary" disabled={start.isPending}>Start test</button></footer>
    </form>
  )
}

export function StandardForm({ space, old, fill, done }: { space: string; old?: StandardQuestion; fill: StandardInput; done: () => void }) {
  const client = useQueryClient()
  const [now, setNow] = useState(fill)
  const [tags, setTags] = useState(fill.tags.join(', '))
  const { data: summary } = useQuery({ queryKey: ['knowledge', space, 'summary'], queryFn: () => api.knowledgeSummary(space), staleTime: 0 })
  const list = useQuery({ queryKey: ['measurements'], queryFn: () => api.measurements(null) })
  const recordings = (list.data ?? []).filter((m) => m.workspace_id === space && m.status === 'READY')
  const save = useMutation({
    mutationFn: () => api.saveStandard(space, { measurement_id: now.measurement_id, question: now.question, expected: now.expected, tags: readTags(tags) }, old?.id),
    onSuccess: async () => { await client.invalidateQueries({ queryKey: listKey(space) }); done() },
  })
  const filled = recordings.some((m) => m.id === now.measurement_id) && now.question.trim() && now.expected.trim()
  return (
    <form className="knowledge-form" onSubmit={(e: FormEvent) => { e.preventDefault(); if (filled) save.mutate() }}>
      <h3>{old ? 'Change this standard question' : 'New standard question'}</h3>
      <label>Recording
        <select value={now.measurement_id} onChange={(e) => setNow({ ...now, measurement_id: e.target.value })}>
          <option value="">Choose a recording</option>
          {recordings.map((m) => <option key={m.id} value={m.id}>{m.filename}</option>)}
        </select>
      </label>
      {list.error && <Notice tone="error">{list.error.message}</Notice>}
      <label>Question<textarea rows={3} maxLength={2000} placeholder="Why does the engine stall after 12 s?" value={now.question} onChange={(e) => setNow({ ...now, question: e.target.value })} /></label>
      <label>Confirmed answer<textarea rows={3} maxLength={4000} placeholder="The voltage falls below 7 V during the start, because the battery is old" value={now.expected} onChange={(e) => setNow({ ...now, expected: e.target.value })} /></label>
      <p className="muted small">Phrase the question without revealing the answer. In a test, the assistant does not receive cases from this recording, its bookmarks or causes that were ruled out.</p>
      <TagInput value={tags} set={setTags} known={tagsIn(summary?.sets ?? []).map((x) => x.tag)} hint="The assistant then uses only knowledge with all of these tags, and knowledge without tags" />
      <footer>
        <span className="error-text" role="alert">{save.error?.message}</span>
        <button type="submit" className="primary" disabled={!filled || save.isPending}>Save</button>
      </footer>
    </form>
  )
}

/** One test: how good it was, and each answer next to the confirmed one. */
export function TestResult({ space, id, edit }: { space: string; id: string; edit: boolean }) {
  const available = useAi()
  const testing = useTesting()
  const runs = testing.id === id
  const { data: x, error } = useQuery({ queryKey: testKey(space, id), queryFn: () => api.test(space, id), staleTime: 0, refetchInterval: (q) => (!runs && q.state.data && !q.state.data.mine && answered(q.state.data) < q.state.data.questions ? 5000 : false) })
  const after = useMutation({ mutationFn: (what: 'again' | 'skip') => api.afterProblem(space, id, what), onSuccess: (now) => { keepTest(space, now); void runTest(space, id) } })
  const correct = useMutation({ mutationFn: ({ answer, verdict }: { answer: string; verdict: Verdict }) => api.correctAnswer(space, id, answer, verdict), onSuccess: (now) => keepTest(space, now) })
  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!x) return <Spinner label="Loading" />
  const done = answered(x)
  const left = done < x.questions
  const mine = x.mine && edit && available
  const failed = after.error ?? correct.error
  const others = (['named', 'wrong', 'none'] as const).filter((v) => x.verdicts[v]).map((v) => `${VERDICTS[v]}: ${x.verdicts[v]}`)
  const changes = x.answers.map((a) => changeOf(a.verdict, a.before))
  const better = changes.filter((c) => c === 'better').length, worse = changes.filter((c) => c === 'worse').length
  return (
    <>
      <div className="standard-head">
        <h3>{scoreOf(x)}</h3>
        {mine && left && !x.problem && (runs ? <button type="button" onClick={stopTest}>Stop</button> : <button type="button" className="primary" disabled={testing.id !== null} title={testing.id ? 'Another test is running' : undefined} onClick={() => void runTest(space, id)}>Continue</button>)}
      </div>
      <p className="small">{[...others, ...(better || worse ? [`Better than before: ${better}, worse: ${worse}`] : [])].join(' · ')}</p>
      <p className="muted small">{[when(x.created_at), x.by, x.model, `${formatCount(x.entries)} ${x.entries === 1 ? 'entry' : 'entries'} in the knowledge`, x.note].filter(Boolean).join(' · ')}</p>
      {left && (
        <div className="knowledge-sending" role="status">
          <span>{runs ? `Question ${done + 1} of ${x.questions}. Keep this page open until the test is finished.` : `${done} of ${questions(x.questions)} answered.`}</span>
          <progress max={x.questions} value={done} />
        </div>
      )}
      {runs && testing.lost && <Notice tone="warning">{testing.lost} It is tried again.</Notice>}
      {!runs && testing.lost && <Notice tone="error">{testing.lost}</Notice>}
      {x.problem && <Notice tone="error">Question {done + 1}: {x.problem}{mine && <span className="question-actions"><button type="button" disabled={after.isPending} onClick={() => after.mutate('again')}>Try again</button><button type="button" disabled={after.isPending} onClick={() => after.mutate('skip')}>Skip this question</button></span>}</Notice>}
      {failed && <Notice tone="error">{failed.message}</Notice>}
      <ul className="knowledge-list standard answers">
        {x.answers.map((a) => <Answer key={a.id} of={a} edit={edit && !correct.isPending} correct={(verdict) => correct.mutate({ answer: a.id, verdict })} />)}
      </ul>
      {!left && <p className="muted small">The AI compares the answers, so check its verdicts. Its answers differ a little each time: a change of one or two questions can be chance.</p>}
    </>
  )
}

function Answer({ of: a, edit, correct }: { of: StandardAnswer; edit: boolean; correct: (verdict: Verdict) => void }) {
  const change = changeOf(a.verdict, a.before)
  return (
    <li>
      <div>
        <p>
          {a.verdict ? <span className={`verdict ${a.verdict}`}>{VERDICTS[a.verdict]}</span> : <span className="muted small">No answer yet</span>} <b>{a.question}</b> <span className="muted small"><a href={`#/m/${a.measurement_id}`}>{a.filename}</a>{change && ` · ${change} than before: ${VERDICTS[a.before!]}`}</span>
        </p>
        <p className="small">Confirmed: {a.expected}</p>
        {a.why && <p className="muted small">{a.why}</p>}
        {a.result && (
          <details>
            <summary className="small">Answer of the assistant</summary>
            <p className="lines">{a.result.summary}</p>
            {a.result.causes.map((c, i) => <p key={i} className="small">{i + 1}. <b>{c.title}</b> ({LIKELIHOOD[c.likelihood].toLowerCase()}) {c.why}</p>)}
            {a.verdict && edit && (
              <p className="small"><label>Verdict <select value={a.verdict} onChange={(e) => correct(e.target.value as Verdict)}>{(a.verdict === 'none' ? ['none', 'right', 'named', 'wrong'] as const : ['right', 'named', 'wrong'] as const).map((v) => <option key={v} value={v} disabled={v === 'none'}>{VERDICTS[v]}</option>)}</select></label></p>
            )}
          </details>
        )}
        {a.by && <p className="muted small">Verdict corrected by {a.by}</p>}
      </div>
    </li>
  )
}
