import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { Group, SignalInfo } from '../../api/types'
import { useWorkspace } from '../workspace/store'
import { arrange, fill, type Filled, QUICK, type QuickFormula } from './quick'
import { SignalPicker } from './SignalPicker'

const ROWS: [string, QuickFormula[]][] = [
  ['Find', QUICK.filter((q) => q.finds)],
  ['Calculate', QUICK.filter((q) => !q.finds)],
]

/** Signals of the open recording that are selected in the graph: most formulas are about them. */
function selectedSignals(): SignalInfo[] {
  const { signals, selected } = useWorkspace.getState()
  return selected.map((id) => signals[id]!).filter((s) => s && !s.recording && s.kind === 'numeric')
}

/** Ready formulas with fields for what they need. `onFill` gets the formula, or what is still missing. */
export function QuickFormulas({ measurementId, groups, onFill }: { measurementId: string; groups: Group[]; onFill: (quick: QuickFormula, result: Filled | string) => void }) {
  const [quick, setQuick] = useState<QuickFormula | null>(null)
  const [signals, setSignals] = useState<(SignalInfo | null)[]>(selectedSignals)
  const [numbers, setNumbers] = useState<Record<string, string>>({})
  const [first] = signals

  const counting = quick?.id === 'counter' && !!first
  const range = useQuery({
    queryKey: ['counter', measurementId, first?.id],
    queryFn: () => api.counterRange(measurementId, first!.id),
    enabled: counting,
    staleTime: Infinity,
    refetchInterval: (q) => (q.state.data?.status === 'pending' ? 400 : false),
  })
  const limits = counting && range.data?.status === 'ready' && range.data.low !== null && range.data.high !== null ? range.data : null
  useEffect(() => {
    if (counting) setNumbers((old) => ({ ...old, low: limits ? String(limits.low) : '', high: limits ? String(limits.high) : '' }))
  }, [counting, first?.id, limits?.low, limits?.high])

  useEffect(() => { if (quick) onFill(quick, fill(quick, signals, numbers)) }, [quick, signals, numbers])

  function choose(next: QuickFormula) {
    setQuick(next)
    setSignals((old) => arrange(next, old))
    setNumbers(Object.fromEntries(next.numbers.map((n) => [n.key, n.start ?? ''])))
  }
  const texts = first?.value_table

  return (
    <fieldset className="quick">
      <legend>Quick formulas</legend>
      {ROWS.map(([title, list]) => (
        <div key={title} className="quick-row" role="group" aria-label={title}>
          <span>{title}</span>
          <div>{list.map((q) => <button key={q.id} type="button" aria-pressed={q === quick} title={q.hint} onClick={() => choose(q)}>{q.title}</button>)}</div>
        </div>
      ))}
      {quick && (
        <div className="quick-fields">
          <p className="muted small">{quick.hint}</p>
          {quick.signals.map((label, i) => (
            // Not a <label>: it would pass a click in the list on to the field, which opens the list again.
            <div key={label} className="quick-signal"><span>{label}</span>
              <SignalPicker groups={groups} value={signals[i] ?? null} onPick={(s) => setSignals((old) => quick.signals.map((_, k) => (k === i ? s : old[k] ?? null)))} />
            </div>
          ))}
          {quick.numbers.map(({ key, label, seconds }) => (
            <label key={key}>{label}
              {key === 'value' && texts ? (
                <select value={numbers[key] ?? ''} onChange={(e) => setNumbers({ ...numbers, [key]: e.target.value })}>
                  <option value="" disabled>Value</option>
                  {Object.entries(texts).map(([number, text]) => <option key={number} value={number}>{text} ({number})</option>)}
                </select>
              ) : (
                <span className="inline"><input inputMode="decimal" value={numbers[key] ?? ''} onChange={(e) => setNumbers({ ...numbers, [key]: e.target.value })} />{seconds ? 's' : quick.id === 'counter' ? '' : first?.unit}</span>
              )}
            </label>
          ))}
          {counting && <p className="muted small" role="status">{range.error ? range.error.message : range.data?.status !== 'ready' ? 'Reading the range from the database …' : limits ? `${first!.name} counts from ${limits.low} to ${limits.high}, from the database.` : 'There is no range for this signal in a DBC. Enter it.'}</p>}
        </div>
      )}
    </fieldset>
  )
}
