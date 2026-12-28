import type { Analysis, Cause, Group, LogicCheck, Rule, Setters } from '../../api/types'
import { formatSeconds } from '../../shared/format'
import { Icon, type IconName } from '../../shared/ui'
import { draw, goTo, timeOf } from '../assistant/assistant'
import { AREAS, KINDS, left, LOGIC, nameOf, type OpenCode, ORIGINS, ruleSays, setName, SETTERS, whyUnknown } from './code'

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

interface Shown { code: Code; read: OpenCode; groups: Group[]; gone?: boolean } // `gone`: the recording was deleted

const Moment = ({ at, gone }: { at: number; gone: boolean }) => {
  const time = `${formatSeconds(at, 3)} s`
  return gone ? time : <button type="button" className="link small" onClick={() => goTo({ start_ns: at, end_ns: at })}>{time}</button>
}

/** `place`: if it is not clear without it */
const Check = ({ check: c, place = false, code, read, groups, gone = false }: { check: LogicCheck; place?: boolean } & Shown) => (
  <li>
    <span className={`logic-state ${c.state}`}><Icon name={ICONS[c.state]} size={14} /> {LOGIC[c.state]}</span>
    <div>
      {place && c.code && <code>{c.code}</code>}
      {c.formula && <p><b>{c.formula}</b>{c.values.length > 0 && <span className="muted"> {c.values.map((v) => `${v.name}: ${v.value}`).join(', ')}</span>}</p>}
      {whyUnknown(c) && <p className="muted small">{whyUnknown(c)}</p>}
      {c.state !== 'unknown' && <p className="small">{c.ranges.length ? <>True: {c.ranges.map((r, n) => <span key={n}>{n > 0 && ', '}{gone ? timeOf({ start: r.start_ns, end: r.end_ns }) : <button type="button" className="link small" title="Show it in the graph" onClick={() => { draw(c.signals, groups); goTo(r) }}>{timeOf({ start: r.start_ns, end: r.end_ns })}</button>}</span>)}</> : <span className="muted">Never true in this recording</span>}</p>}
      {place && <p className="small"><Place path={c.path} line={c.line} code={code} read={read} /></p>}
    </div>
  </li>
)

/** The conditions of the source code, as the recording says that they were */
export const Logic = ({ checks, ...shown }: { checks: LogicCheck[] } & Shown) => (
  <div className="logic">
    <p className="muted small">What the recording says about these conditions at <Moment at={checks[0]!.at_ns} gone={!!shown.gone} /></p>
    <ul>{checks.map((c, i) => <Check key={i} check={c} place {...shown} />)}</ul>
  </div>
)

/** Every time when the recording did not follow a rule */
export function RuleCheck({ rule: x, code, read, groups, gone = false }: { rule: Rule } & Shown) {
  const signals = [...new Set(x.differences.flatMap((d) => d.values.map((v) => v.signal)))]
  return (
    <div className="logic rule">
      <p><b>{ruleSays(x)}</b></p>
      <dl>
        <dt>{ORIGINS[x.origin]}</dt>
        <dd>{x.checks.map((c, i) => <div key={i}>{i > 0 && <span className="muted">{x.match === 'all' ? 'and ' : 'or '}</span>}{c.formula ? <b>{c.formula}</b> : <span className="muted">{c.why || 'A condition'}, not recorded</span>} <Place path={c.path} line={c.line} code={code} read={read} /></div>)}</dd>
        <dt>The recording</dt>
        <dd><b>{x.seen}</b></dd>
      </dl>
      {x.differences.length > 0 && <ul>
        {x.differences.map((d, i) => (
          <li key={i}>
            <span className={`logic-state ${d.kind}`}>{KINDS[d.kind]}</span>
            <div>
              <p>{gone ? timeOf({ start: d.start_ns, end: d.end_ns }) : <button type="button" className="link" title="Show it in the graph" onClick={() => { draw(signals, groups); goTo(d) }}>{timeOf({ start: d.start_ns, end: d.end_ns })}</button>}</p>
              <p className="muted small">{d.values.map((v) => `${v.name}: ${v.value}`).join(', ')}</p>
            </div>
          </li>
        ))}
      </ul>}
      {x.total > x.differences.length && <p className="muted small">These are the {x.differences.length} longest ones.</p>}
      {x.short > 0 && <p className="muted small">{x.short === 1 ? 'One difference' : `${x.short} differences`} of up to {formatSeconds(x.delay_ns, 2)} s left out, because the bus tells of a decision later.</p>}
    </div>
  )
}

const MOST_SETTERS = 30

/** All places that set something, because the first one that fits does not have to be the right one */
export function WhoSet({ setters: x, ...shown }: { setters: Setters } & Shown) {
  const { code, read } = shown
  const places = x.places.filter((p) => p.state !== 'other'), others = x.places.filter((p) => p.state === 'other')
  return (
    <div className="logic setters">
      <p><b>{setName(x)}</b> at <Moment at={x.at_ns} gone={!!shown.gone} />. {left(x)}</p>
      <ul>
        {places.slice(0, MOST_SETTERS).map((p, i) => (
          <li key={i} className="setter">
            <span className={`logic-state ${p.state}`}>{SETTERS[p.state]}</span>
            <div>
              <p><Place path={p.path} line={p.line} code={code} read={read} />{p.function && <span className="muted"> in {p.function}</span>}</p>
              {p.code && <code>{p.code}</code>}
              {p.why && <p className="muted small">{p.why}</p>}
              {p.checks.length > 0 && <ul>{p.checks.map((c, n) => <Check key={n} check={c} {...shown} />)}</ul>}
            </div>
          </li>
        ))}
      </ul>
      {places.length > MOST_SETTERS && <p className="muted small">and {places.length - MOST_SETTERS} more</p>}
      {others.length > 0 && <div className="code-places"><span className="muted small">These set another value:</span><PlaceLinks places={others} code={code} read={read} /></div>}
    </div>
  )
}
