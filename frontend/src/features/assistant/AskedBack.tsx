import { useMutation } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, useState } from 'react'
import { api } from '../../api/client'
import type { Analysis, AnalysisStep } from '../../api/types'
import { Icon, Notice } from '../../shared/ui'
import { askNext, keep } from './assistant'
import { answerOf, forgetTyped, isAnswered, MODES, NOTHING, pointsAnswered, setAskBackMode, type, typedKey, useAskBackMode, useTyped } from './back'

/** For the next question: whether the assistant may ask the user back */
export function AskBackChoice({ disabled }: { disabled: boolean }) {
  const mode = useAskBackMode((x) => x.mode)
  return (
    <div className="ask-setting" role="group" aria-label="Clarifying questions of the assistant">
      <span className="ask-label"><Icon name="question" /> Clarifying questions</span>
      <div className="folder-tags">
        {MODES.map((x) => <button key={x.id} type="button" className="tag" title={x.about} aria-pressed={mode === x.id} disabled={disabled} onClick={() => setAskBackMode(x.id)}>{x.label}</button>)}
      </div>
    </div>
  )
}

const clock = (iso: string) => new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })

/** What the assistant wants to know before it goes on. Only who has asked can answer. */
export function AskedBack({ x, step, measurementId }: { x: Analysis; step: AnalysisStep; measurementId: string }) {
  const typed = useTyped()
  const questions = step.questions!
  const of = (n: number) => typed[typedKey(x.id, step.id, n)] ?? NOTHING
  const send = useMutation({
    mutationFn: (answers: (string | null)[] | null) => api.answerAnalysis(measurementId, x.id, { step: step.id, answers }),
    onSuccess: (now) => { keep(measurementId, now); forgetTyped(typedKey(x.id, step.id, 0).slice(0, -1)) },
  })
  const some = questions.some((_, n) => isAnswered(of(n)))
  const submit = (e?: FormEvent) => { e?.preventDefault(); if (some && !send.isPending) send.mutate(questions.map((_, n) => answerOf(of(n)))) }
  const one = questions.length === 1
  if (!x.mine) return <div className="asked-back"><p><b>The assistant has asked {x.by} back, and waits for the answer.</b></p><ul>{questions.map((q, n) => <li key={n}>{q.question}</li>)}</ul></div>
  return (
    <form className="asked-back" onSubmit={submit} aria-label="The assistant needs more information">
      <p><Icon name="question" /> <b>{one ? 'The assistant has a question' : `The assistant has ${questions.length} questions`}</b></p>
      {questions.map((q, n) => {
        const key = typedKey(x.id, step.id, n), now = of(n)
        return (
          <fieldset key={n} disabled={send.isPending}>
            <legend>{q.question}</legend>
            {q.why && <p className="muted small">{q.why}</p>}
            <div className="folder-tags">
              {q.choices.map((c) => <button key={c} type="button" className="tag" aria-pressed={now.choice === c} onClick={() => type(key, { choice: now.choice === c ? '' : c, unknown: false })}>{c}</button>)}
              <button type="button" className="tag" aria-pressed={now.unknown} onClick={() => type(key, now.unknown ? { unknown: false } : { ...NOTHING, unknown: true })}>Unknown</button>
            </div>
            <textarea rows={1} maxLength={900} aria-label={`Your answer to: ${q.question}`} placeholder={q.choices.length ? 'Other answer or additional information' : 'Your answer'} value={now.text} onChange={(e) => type(key, { text: e.target.value, unknown: false })}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit() } }} />
          </fieldset>
        )
      })}
      {send.error && <Notice tone="error">{send.error.message}</Notice>}
      <div className="asked-row">
        <button type="submit" className="primary" disabled={!some || send.isPending}>Answer</button>
        <button type="button" disabled={send.isPending} title="The assistant continues with the most likely option and states its assumptions in the answer" onClick={() => send.mutate(null)}>Continue without an answer</button>
        <span className="muted small">{x.background && step.until ? `It continues automatically at ${clock(step.until)}.` : 'It continues automatically after 10 minutes while this recording is open.'}</span>
      </div>
    </form>
  )
}

/** What the answer has assumed, and what it could not tell. `ask`: people who know more can say it here, and the assistant goes on with it. */
export function OpenPoints({ x, assumed, open, say, ask, measurementId, head: Head }: { x: Analysis; assumed: string[]; open: string[]; say: (text: string) => ReactNode; ask: boolean; measurementId: string; head: (props: { children: string }) => ReactNode }) {
  const [shown, setShown] = useState<Set<string>>(new Set())
  const typed = useTyped()
  const keyOf = (point: string) => `${x.id} open ${point}`
  const points = [...assumed, ...open].map((point) => ({ point, answer: typed[keyOf(point)]?.text ?? '' }))
  const some = points.some((p) => p.answer.trim())
  const go = useMutation({ mutationFn: () => askNext(measurementId, x, pointsAnswered(points)), onSuccess: () => forgetTyped(`${x.id} open `) })
  const submit = () => { if (some && !go.isPending) go.mutate() }
  const list = (title: string, items: string[], button: string) => !!items.length && (
    <section>
      <Head>{title}</Head>
      <ul>{items.map((point, i) => {
        const text = typed[keyOf(point)]?.text
        return (
          <li key={i}>{say(point)}{ask && (shown.has(point) || text ? (
            <textarea rows={1} maxLength={900} autoFocus={!text} aria-label={`Information about: ${point}`} placeholder="Additional information" value={text ?? ''} disabled={go.isPending} onChange={(e) => type(keyOf(point), { text: e.target.value })}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit() } }} />
          ) : <> <button type="button" className="link" title="Add information, and the assistant continues with it" onClick={() => setShown((now) => new Set(now).add(point))}>{button}</button></>)}</li>
        )
      })}</ul>
    </section>
  )
  return (
    <div className="open-points">
      {list('Assumptions', assumed, 'Correct')}
      {list('Open points', open, 'Answer')}
      {ask && some && <button type="button" className="primary" disabled={go.isPending} onClick={submit}>Continue with my answers</button>}
      {go.error && <Notice tone="error">{go.error.message}</Notice>}
    </div>
  )
}
