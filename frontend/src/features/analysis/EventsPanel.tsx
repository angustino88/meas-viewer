import { useQuery } from '@tanstack/react-query'
import { type FormEvent, useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { Group, Operator } from '../../api/types'
import { formatCount, formatLength, formatSeconds } from '../../shared/format'
import { Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { SaveCheck } from '../checks/SaveCheck'
import { drawn } from '../workspace/data'
import { hint, run } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { changeCondition, changeDraft, type Condition, newCondition, OPERATORS, showEvent, toQuery, useEvents } from './events'
import { useSearch } from './manySearch'
import { type Column, RowList } from './RowList'
import { SignalPicker } from './SignalPicker'

const MOST_CONDITIONS = 10
const COLUMNS: Column[] = [
  { title: 'No.', width: '56px', right: true },
  { title: 'Start (s)', width: '130px', right: true },
  { title: 'End (s)', width: '130px', right: true },
  { title: 'Duration', width: '110px', right: true },
]

/** Finds the times at which conditions on signals are true. */
export function EventsPanel({ measurementId, groups, workspace }: { measurementId: string; groups?: Group[]; workspace: string | null }) {
  const [saving, setSaving] = useState(false)
  const { draft, query, result, current } = useEvents()
  const [problem, setProblem] = useState<string | null>(null)
  const many = useSearch()
  const search = useQuery({
    queryKey: ['events', measurementId, query],
    queryFn: ({ signal }) => api.events(measurementId, query!, signal),
    enabled: !!query,
    staleTime: Infinity,
    refetchInterval: (q) => (q.state.data?.status === 'pending' ? 600 : false),
  })
  const data = search.data
  useEffect(() => {
    const now = useEvents.getState()
    if (data?.status !== 'ready' || data === now.result || query !== now.query) return
    if (data.duration_ns) useWorkspace.getState().setDuration(data.duration_ns)
    // After a hit was opened from a search in many recordings, P1 is already on one of them.
    const p1 = useWorkspace.getState().probes?.p1
    const at = data.events.findIndex((e) => e.start_ns === p1)
    useEvents.setState({ result: data, current: at < 0 ? null : at })
  }, [data, query]) // the same search can be started again, by a display or a check

  // Most searches are about the signal that is already selected in the graph.
  useEffect(() => {
    const { signals, active } = useWorkspace.getState()
    const { conditions } = useEvents.getState().draft
    if (active && !signals[active]!.recording && conditions.length === 1 && !conditions[0]!.signal) changeCondition(conditions[0]!.key, { signal: signals[active]! })
  }, [])

  function submit(e: FormEvent) {
    e.preventDefault()
    const next = toQuery(draft)
    setProblem(typeof next === 'string' ? next : null)
    if (typeof next === 'string') return
    if (JSON.stringify(next) !== JSON.stringify(query)) useEvents.setState({ query: next })
    else if (search.error) search.refetch()
  }
  const { conditions, match, least } = draft
  const busy = !!query && (search.isFetching || data?.status === 'pending')
  const stale = busy || !!search.error || JSON.stringify(toQuery(draft)) !== JSON.stringify(query)

  return (
    <div className="events">
      <form className="event-form" onSubmit={submit}>
        {conditions.map((c, i) => (
          <div key={c.key} className="condition">
            {i === 0 ? <span>Find where</span> : i === 1 ? (
              <select aria-label="Combine the conditions" value={match} onChange={(e) => changeDraft({ match: e.target.value as 'all' | 'any' })}>
                <option value="all">and</option><option value="any">or</option>
              </select>
            ) : <span>{match === 'all' ? 'and' : 'or'}</span>}
            <SignalPicker groups={groups ?? []} value={c.signal} onPick={(signal) => changeCondition(c.key, { signal, value: c.signal?.id === signal.id ? c.value : '' })} />
            <select aria-label="Comparison" value={c.operator} onChange={(e) => changeCondition(c.key, { operator: e.target.value as Operator })}>
              {Object.entries(OPERATORS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
            <Value condition={c} />
            {conditions.length > 1 && <IconButton icon="close" label="Remove this condition" onClick={() => changeDraft({ conditions: conditions.filter((x) => x !== c) })} />}
          </div>
        ))}
        <div className="condition">
          <span>for at least</span>
          <label className="inline"><input className="least" aria-label="Shortest duration in seconds" inputMode="decimal" placeholder="0" value={least} onChange={(e) => changeDraft({ least: e.target.value })} />s</label>
          <button type="button" disabled={conditions.length >= MOST_CONDITIONS} onClick={() => changeDraft({ conditions: [...conditions, newCondition()] })}>Add condition</button>
          <button type="submit" className="primary">Search</button>
          {workspace && !saving && <button type="button" title="Search for this in every new recording of the workspace, and show pass or fail in the list of files" onClick={() => { const missing = toQuery(draft); setProblem(typeof missing === 'string' ? missing : null); setSaving(typeof missing !== 'string') }}><Icon name="checks" /> Save as check</button>}
        </div>
        <div className="condition">
          <span />
          <button type="button" title="Search for the same in any number of recordings" onClick={() => useSearch.setState({ open: true, view: 'setup' })}><Icon name="search" /> Search in other recordings</button>
          {!!many.rows.length && (
            <button type="button" onClick={() => useSearch.setState({ open: true, view: many.view === 'questions' ? 'questions' : 'results' })}>
              {many.busy ? <Spinner label={`${many.rows.filter((r) => r.state !== 'waiting' && r.state !== 'reading').length} of ${many.rows.length}`} /> : `Results of ${many.rows.length} recording${many.rows.length === 1 ? '' : 's'}`}
            </button>
          )}
        </div>
        {problem && <p className="error-text" role="alert">{problem}</p>}
      </form>
      <div className="event-results">
        {workspace && saving && <SaveCheck workspace={workspace} groups={groups ?? []} done={() => setSaving(false)} />}
        {search.error && <Notice tone="error">{search.error.message}</Notice>}
        <div className="results-head">
          {busy ? <Spinner label={data?.status === 'pending' ? 'Reading signals from the file' : 'Searching'} />
            : result && <span><b>{formatCount(result.total)} event{result.total === 1 ? '' : 's'}</b>{result.total > 0 && <span className="muted">, {formatLength(result.total_ns)} in total</span>}</span>}
          {!busy && result && stale && !search.error && <span className="muted">The conditions have changed. Search again.</span>}
          {result && result.total > result.events.length && <span className="muted">Only the first {formatCount(result.events.length)} are listed.</span>}
          <span className="spacer" />
          {!!result?.total && (
            <>
              <IconButton icon="up" label={hint('lastEvent')} onClick={() => run('lastEvent')} />
              <IconButton icon="down" label={hint('nextEvent')} onClick={() => run('nextEvent')} />
            </>
          )}
        </div>
        {!result && !busy && !search.error && <p className="empty">Every time range in which the conditions are true appears here. Click one to put P1 and P2 on it.</p>}
        {result && result.total === 0 && !busy && <p className="empty">The conditions are never true in this recording{query?.min_duration_ns ? ' for that long' : ''}.</p>}
        {!!result?.total && (
          <RowList label="Events" columns={COLUMNS} count={result.events.length} selected={current} stale={stale} pick={showEvent}
            cells={(i) => {
              const { start_ns, end_ns } = result.events[i]!
              return [formatCount(i + 1), formatSeconds(start_ns, 6), formatSeconds(end_ns, 6), formatLength(end_ns - start_ns)]
            }} />
        )}
      </div>
    </div>
  )
}

/** A number, or one of the texts when the signal has some. */
function Value({ condition: { key, signal, operator, value } }: { condition: Condition }) {
  if (operator === 'invalid') return <span className="value" />
  const texts = signal && (signal.value_table ?? drawn.get(signal.id)?.value_table)
  const set = (value: string) => changeCondition(key, { value })
  if (texts) {
    return (
      <select className="value" aria-label="Value" value={value} onChange={(e) => set(e.target.value)}>
        <option value="" disabled>Value</option>
        {Object.entries(texts).map(([number, text]) => <option key={number} value={number}>{text} ({number})</option>)}
      </select>
    )
  }
  return <label className="value inline"><input aria-label="Value" inputMode="decimal" placeholder="Value" value={value} onChange={(e) => set(e.target.value)} />{signal?.unit}</label>
}
