import { useEffect, useMemo, useRef, useState } from 'react'
import { useWorkspace } from '../workspace/store'
import { CAR_PARTS, type Chosen, findRows, partNames, type PartId, type PartRow } from './carParts'
import { useVehicle } from './vehicle'

const MOST = 400 // rows. A radar can have thousands of signals

/** The signals that are chosen under "Signals", by their message, and the part that each one is about. */
export function PartsList({ rows }: { rows: PartRow[] }) {
  const part = useVehicle((s) => s.part)
  const plotted = useWorkspace((s) => s.signals)
  const [text, setText] = useState('')
  const list = useRef<HTMLUListElement>(null)
  const [only, setOnly] = useState<PartId | null>(null)
  // The part that was clicked in the picture. Its list stays while its signals are clicked, else other rows would come below the mouse
  const clicked = !part ? null : part.kind === 'part' ? (part.id as PartId) : only
  if (clicked !== only) setOnly(clicked)
  const found = useMemo(() => findRows(clicked ? rows.filter((x) => x.parts?.includes(clicked)) : rows, text), [rows, clicked, text])
  const messages = useMemo(() => {
    const all = new Map<string, PartRow[]>()
    for (const x of found.slice(0, MOST)) { const own = all.get(x.group.id); if (own) own.push(x); else all.set(x.group.id, [x]) }
    return [...all.values()]
  }, [found])
  const chosen = part?.kind === 'signal' ? rows.find((x) => x.signal.id === part.id) : undefined
  // Only when the list opens: after a click, the rows stay where they are, so that the next click hits the row that the mouse is on
  const filled = rows.length > 0
  useEffect(() => { list.current?.querySelector('[aria-pressed=true]')?.scrollIntoView({ block: 'nearest' }) }, [filled])
  const pressed = (kind: Chosen['kind'], id: string) => part?.kind === kind && part.id === id
  /** The same click again takes the choice back. */
  const choose = (kind: Chosen['kind'], id: string) => useVehicle.setState({ part: !pressed(kind, id) ? { kind, id } : clicked && { kind: 'part', id: clicked } })
  return (
    <section className="car-parts" aria-label="Signals and car parts">
      <h3>Signals and car parts</h3>
      <input type="search" placeholder="Search signals or parts" aria-label="Search signals or parts" value={text} onChange={(e) => setText(e.target.value)} />
      {clicked && <p><b>{CAR_PARTS[clicked].label}</b> <button type="button" className="link" onClick={() => useVehicle.setState({ part: null })}>Show all signals</button></p>}
      {!found.length && <p className="muted">{!rows.length ? <>No signals are chosen yet. Choose them under <b>Signals</b>.</> : text ? 'No signal or part has this name.' : 'No signal is about this part.'}</p>}
      <ul ref={list}>
        {messages.map((all) => {
          const { group } = all[0]!
          return (
            <li key={group.id}>
              <button type="button" className="message" aria-pressed={pressed('message', group.id)} title={[group.source, 'Click to show all parts of this message'].filter(Boolean).join('\n')} onClick={() => choose('message', group.id)}>{group.name || 'No message'}</button>
              <ul>
                {all.map(({ signal, about, parts }) => (
                  <li key={signal.id}>
                    <button type="button" aria-pressed={pressed('signal', signal.id)} title={about} onClick={() => choose('signal', signal.id)}><span>{signal.name}</span><small>{partNames(parts)}</small></button>
                  </li>
                ))}
              </ul>
            </li>
          )
        })}
      </ul>
      {found.length > MOST && <p className="muted small">and {found.length - MOST} more. Search for them.</p>}
      {rows.length > 0 && (
        <div className="car-chosen">{/* always there, and not at the chosen row, where it would move the rows below it */}
          {!chosen ? <span className="muted">Click a signal to see its part</span> : (
            <>
              <b title={chosen.signal.name}>{chosen.signal.name}</b>
              {plotted[chosen.signal.id] ? <span className="muted">Is in the graph</span> : <button type="button" className="link" onClick={() => useWorkspace.getState().add(chosen.signal, chosen.group)}>Show it in the graph</button>}
            </>
          )}
        </div>
      )}
    </section>
  )
}
