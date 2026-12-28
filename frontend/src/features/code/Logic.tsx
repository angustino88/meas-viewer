import type { Analysis, Cause, Group, LogicCheck } from '../../api/types'
import { formatSeconds } from '../../shared/format'
import { Icon, type IconName } from '../../shared/ui'
import { draw, goTo, timeOf } from '../assistant/assistant'
import { AREAS, LOGIC, nameOf, type OpenCode, whyUnknown } from './code'

type Code = Analysis['code']
const MOST = 12 // places of a step

/** A line of the source code, to click for who may see it */
function Place({ path, line, end, code, read }: { path: string; line: number; end?: number; code: Code; read: OpenCode }) {
  const text = `${path}:${line}`
  if (!read || !code) return <span className="code-place">{text}</span>
  return <button type="button" className="link code-place" title={`Show it in ${nameOf(code)}`} onClick={() => read({ show: 'code', id: code.id, name: nameOf(code), path, line, end })}>{text}</button>
}

export const PlaceLinks = ({ places, code, read }: { places: { path: string; line: number; end?: number }[]; code: Code; read: OpenCode }) => (
  <p className="code-places">{places.slice(0, MOST).map((p, i) => <Place key={i} {...p} code={code} read={read} />)}{places.length > MOST && <span className="muted small">and {places.length - MOST} more</span>}</p>
)

/** Whether a cause is in the software, and in which lines */
export const CausePlaces = ({ cause: c, code, read }: { cause: Cause; code: Code; read: OpenCode }) => (c.area || c.places?.length ? (
  <p className="code-places">{c.area && <span className="tag">{AREAS[c.area]}</span>}{c.places?.map((p, i) => <Place key={i} {...p} code={code} read={read} />)}</p>
) : null)

const ICONS: Record<LogicCheck['state'], IconName> = { true: 'check', false: 'close', unclear: 'question', unknown: 'question' }

/** The conditions of the source code, as the recording says that they were. `gone`: the recording was deleted. */
export function Logic({ checks, code, read, groups, gone = false }: { checks: LogicCheck[]; code: Code; read: OpenCode; groups: Group[]; gone?: boolean }) {
  const at = checks[0]!.at_ns
  const time = `${formatSeconds(at, 3)} s`
  return (
    <div className="logic">
      <p className="muted small">What the recording says about these conditions at {gone ? time : <button type="button" className="link small" onClick={() => goTo({ start_ns: at, end_ns: at })}>{time}</button>}</p>
      <ul>
        {checks.map((c, i) => (
          <li key={i}>
            <span className={`logic-state ${c.state}`}><Icon name={ICONS[c.state]} size={14} /> {LOGIC[c.state]}</span>
            <div>
              {c.code && <code>{c.code}</code>}
              {c.formula && <p><b>{c.formula}</b>{c.values.length > 0 && <span className="muted"> {c.values.map((v) => `${v.name}: ${v.value}`).join(', ')}</span>}</p>}
              {whyUnknown(c) && <p className="muted small">{whyUnknown(c)}</p>}
              {c.state !== 'unknown' && <p className="small">{c.ranges.length ? <>True: {c.ranges.map((r, n) => <span key={n}>{n > 0 && ', '}{gone ? timeOf({ start: r.start_ns, end: r.end_ns }) : <button type="button" className="link small" title="Show it in the graph" onClick={() => { draw(c.signals, groups); goTo(r) }}>{timeOf({ start: r.start_ns, end: r.end_ns })}</button>}</span>)}</> : <span className="muted">Never true in this recording</span>}</p>}
              <p className="small"><Place path={c.path} line={c.line} code={code} read={read} /></p>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}
