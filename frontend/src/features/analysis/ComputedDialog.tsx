import { useMutation } from '@tanstack/react-query'
import { useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { Group, SignalInfo } from '../../api/types'
import { Dialog } from '../../shared/ui'
import { signalsOf } from '../workspace/compare'
import { forgetResults, reloadGroups } from '../workspace/groups'
import { type FormulaDraft, useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { searchFor } from './events'
import { FUNCTIONS, nameFor, resolveInputs } from './formula'
import { type Filled, freeName, type QuickFormula } from './quick'
import { QuickFormulas } from './QuickFormulas'
import { SignalPicker } from './SignalPicker'

/** Creates or changes a signal that is calculated from others. */
export function ComputedDialog({ measurementId, groups, mine }: { measurementId: string; groups: Group[]; mine: boolean }) {
  const computing = useLayout((s) => s.computing)
  const close = () => useLayout.setState({ computing: null })
  return (
    <Dialog title={computing?.signal ? 'Change computed signal' : 'New computed signal'} open={!!computing} onClose={close} className="computed-dialog">
      {mine ? <Form key={computing?.signal?.id ?? 'new'} old={computing?.signal ?? null} draft={computing?.draft} measurementId={measurementId} groups={groups} done={close} />
        : <p>You can only view this recording, so you cannot add computed signals.</p>}
    </Dialog>
  )
}

function Form({ old, draft, measurementId, groups, done }: { old: SignalInfo | null; draft?: FormulaDraft; measurementId: string; groups: Group[]; done: () => void }) {
  const [name, setName] = useState((old ?? draft)?.name ?? '')
  const [unit, setUnit] = useState((old ?? draft)?.unit ?? '')
  const [formula, setFormula] = useState((old ?? draft)?.formula ?? '')
  const [chosen, setChosen] = useState<Record<string, string>>((old ?? draft)?.inputs ?? {})
  const [tried, setTried] = useState(false)
  const [quick, setQuick] = useState<{ finds: boolean; missing: string | null } | null>(null)
  const written = useRef({ name: '', unit: '', formula: '' }) // by a quick formula, and not by the user
  const text = useRef<HTMLTextAreaElement>(null)
  const { inputs, problem } = resolveInputs(formula, chosen, groups, old?.id)
  const byId = signalsOf(groups)
  const others = useMemo(() => (old ? groups.filter((g) => !g.signals.some((s) => s.id === old.id)) : groups), [groups, old])
  const missing = !name.trim() ? 'Enter a name.' : !formula.trim() ? 'Enter a formula.' : problem
  const problemNow = (!formula.trim() && quick?.missing) || missing

  const save = useMutation({
    mutationFn: async (find: boolean) => {
      const signal = await api.saveComputed(measurementId, { name: name.trim(), unit: unit.trim(), formula, inputs }, old?.id)
      const now = await reloadGroups(measurementId)
      if (old) forgetResults(measurementId)
      const group = now.find((g) => g.signals.some((s) => s.id === signal.id))
      if (!old && group) useWorkspace.getState().add(signal, group)
      if (!find) return
      searchFor(signal)
      useLayout.setState({ bottom: 'events' })
    },
    onSuccess: done,
  })

  /** At the cursor, or instead of the selected text. Then `select` is selected, or the cursor stands behind. */
  function insert(part: string, select?: [number, number]) {
    const { selectionStart: from, selectionEnd: to } = text.current!
    setFormula(formula.slice(0, from) + part + formula.slice(to))
    const [start, end] = select ?? [part.length, part.length]
    requestAnimationFrame(() => { text.current?.focus(); text.current?.setSelectionRange(from + start, from + end) })
  }
  /** Around the selected text. Otherwise its first value is selected, to be replaced by a signal. */
  function insertFunction(name: string, example: string) {
    const inner = formula.slice(text.current!.selectionStart, text.current!.selectionEnd)
    const rest = example.slice(name.length + 2) // after "name(" and the first letter
    insert(`${name}(${inner || example[name.length + 1]}${rest}`, inner ? undefined : [name.length + 1, name.length + 2])
  }
  function insertSignal(signal: SignalInfo) {
    const alias = nameFor(signal, chosen)
    setChosen({ ...chosen, [alias]: signal.id })
    insert(alias)
  }
  function submit(e: { preventDefault: () => void }, find = !!quick?.finds) {
    e.preventDefault()
    setTried(true)
    if (!problemNow) save.mutate(find)
  }
  /** Name and unit stay as they are when the user has changed them. */
  function onFill({ finds }: QuickFormula, result: Filled | string) {
    const filled = typeof result === 'string' ? { name: '', unit: '', formula: '', inputs: {} } : result
    const before = written.current
    const now = { ...filled, name: filled.name && freeName(filled.name, new Set(groups.filter((g) => g.kind === 'computed').map((g) => g.name))) }
    written.current = now
    if (name === before.name) setName(now.name)
    if (unit === before.unit) setUnit(now.unit)
    setFormula(now.formula)
    setChosen(now.inputs)
    setQuick({ finds, missing: typeof result === 'string' ? result : null })
    save.reset()
  }

  return (
    <form onSubmit={submit}>
      {!old && !draft && <QuickFormulas measurementId={measurementId} groups={groups} onFill={onFill} />}
      <div className="computed-names">
        <label>Name<input value={name} maxLength={200} placeholder="EnginePower" onChange={(e) => setName(e.target.value)} /></label>
        <label>Unit<input value={unit} maxLength={64} placeholder="kW" onChange={(e) => setUnit(e.target.value)} /></label>
      </div>
      <label>Formula
        <textarea ref={text} rows={3} spellCheck={false} maxLength={2000} value={formula} placeholder="EngineSpeed * EngineTorque / 9549" onChange={(e) => { setFormula(e.target.value); save.reset() }}
          onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) submit(e) }} />
      </label>
      <div className="computed-insert">
        <span>Insert</span>
        <SignalPicker groups={others} value={null} onPick={insertSignal} />
        {FUNCTIONS.map(([fn, example, meaning]) => <button key={fn} type="button" title={`${example}\n${meaning}`} onClick={() => insertFunction(fn, example)}>{fn}</button>)}
      </div>
      {Object.keys(inputs).length > 0 && (
        <table className="data-table computed-inputs">
          <thead><tr><th>In the formula</th><th>Signal</th><th>Unit</th><th>Group</th></tr></thead>
          <tbody>
            {Object.entries(inputs).map(([alias, id]) => {
              const { signal, group } = byId.get(id)!
              return <tr key={alias}><td>{alias}</td><td>{signal.name}</td><td className="muted">{signal.unit}</td><td className="muted">{group.name}{group.source && ` · ${group.source}`}</td></tr>
            })}
          </tbody>
        </table>
      )}
      <p className="muted small">Operators: + − * / % ** and &lt; &lt;= == != &gt;= &gt; and or not. Between signals with different sample times, the last value is held.</p>
      <footer>
        <span className="error-text" role="alert">{save.error?.message ?? (tried ? problemNow : null)}</span>
        {quick?.finds && <button type="button" disabled={save.isPending} onClick={(e) => submit(e, false)}>Add signal</button>}
        <button type="submit" className="primary" disabled={save.isPending}>{old ? 'Change signal' : quick?.finds ? 'Add and find' : 'Add signal'}</button>
      </footer>
    </form>
  )
}
