import { type ReactNode, useEffect, useRef, useState } from 'react'
import { useTheme } from '../../shared/theme'
import { Spinner } from '../../shared/ui'
import { chipText, type Does, happens } from './functions'
import type { Light, Sign } from './roadside'
import { drawLight, drawSign } from './signs'
import { useWorkspace } from '../workspace/store'
import { seenId, shortSource, type Source, type SourcesOf } from './sources'
import { heightText, lineText, metres, nameOf, paceText, placeText, type Scene, type Seen, sideText, spread } from './surroundings'
import type { Fact } from './told'
import { useVehicle } from './vehicle'
import { sensorColor } from './vehicleDrawing'
import { SIDES } from './vehicleInputs'

const about = (o: Seen) => [paceText(o), o.ttc !== null && `TTC ${o.ttc.toFixed(1)} s`, o.predicted && 'predicted', o.selected && 'selected', heightText(o)].filter(Boolean).join(', ')
const sensorName = (sensor: string) => sensor || 'no name'
const whereText = (x: Sign | Light) => (x.ahead === null ? '' : [x.ahead < 0 ? `${metres(-x.ahead)} behind` : metres(x.ahead), sideText(x.y ?? 0)].filter(Boolean).join(', '))

/** Written into the picture: which functions warn or control the car now. */
export function FunctionChips({ functions }: { functions: Does[] }) {
  const now = happens(functions)
  if (!now.length) return null
  return <ul className="vehicle-functions" aria-label="What the functions of the car do now">{now.map((x) => <li key={x.key} className={x.tone}>{chipText(x)}</li>)}</ul>
}

/** What the functions of the car do at P1. */
export function FunctionList({ functions, sourcesFor }: { functions: Does[]; sourcesFor: SourcesOf }) {
  return (
    <section className="road-users functions" aria-label="Functions of the car">
      <h3>Functions of the car</h3>
      {!functions.length ? <p className="muted">They say nothing at P1.</p>
        : <ul>{functions.map((x) => <li key={x.key} title={x.title}><Item facts={x.facts} sources={() => sourcesFor('function', x.key, '')}><b>{x.short}</b><span className={`function-state ${x.tone}`}>{x.status || '–'}</span></Item></li>)}</ul>}
    </section>
  )
}

/** Everything that the sensors tell at P1. */
export function AroundList({ scene, sensors, sourcesFor }: { scene: Scene | null; sensors: string[]; sourcesFor: SourcesOf }) {
  const hidden = useVehicle((s) => s.hidden)
  /** How the signals of an object are called. The ID that the sensor gives it does not say it. */
  const called = (o: Seen) => <span className="muted" title="How the signals of this object are called">{shortSource(sourcesFor('object', o.slot, o.sensor), o.slot) || o.key}</span>
  const several = sensors.length > 1
  const dot = (sensor: string) => several && <i className="sensor-dot" title={sensorName(sensor)} style={{ background: `var(${sensorColor(sensor, sensors)})` }} />
  if (!scene) return <section className="road-users" aria-label="Around the car"><h3>Around the car</h3><Spinner label="Reading" /></section>
  const { groups, signs, lights, limits, health, roads } = scene
  const lines = scene.lines.filter((x) => x.facts.length || x.guessed)
  const seenBy = (sensor: string) => scene.objects.filter((o) => o.sensor === sensor).length
  return (
    <section className="road-users" aria-label="Around the car">
      <h3>Around the car</h3>
      {limits.map(({ sensor, text, from }) => (
        <div key={sensor} className="speed-limit" title="As the sensor or the map says. It is not the same as a sign that is seen."><Icon kind="limit" label={text} /><span><b>Speed limit {text}</b><span className="muted">{dot(sensor)}{from}</span></span></div>
      ))}
      {(several || health.length > 0) && (
        <div className="sensors" role="group" aria-label="Sensors">
          {(several ? sensors : ['']).map((x) => {
            const state = health.find((h) => h.sensor === (several ? x : h.sensor))
            return (
              <Item key={x} facts={state ? [...state.facts, ...(state.count === null ? [] : [['Number of objects', `${state.count} sent, ${seenBy(state.sensor)} here`] as Fact])] : []} button="State">
                {several && (
                  <label>
                    <input type="checkbox" checked={!hidden.includes(x)} onChange={(e) => useVehicle.setState({ hidden: e.target.checked ? hidden.filter((h) => h !== x) : [...hidden, x] })} />
                    {dot(x)}{sensorName(x)}
                  </label>
                )}
                {state && state.problems.length > 0 && <p className="sensor-problem">The sensor {state.problems.join(', ')}.</p>}
              </Item>
            )
          })}
        </div>
      )}
      {!groups.length ? <p className="muted">No road user is seen at P1.</p> : (
        <ul>
          {groups.map((group) => {
            const [o] = group as [Seen]
            const id = (x: Seen) => `${x.sensor}/${x.key}/${x.slot}`
            const from = (x: Seen) => ({ id: seenId(x), sources: () => sourcesFor('object', x.slot, x.sensor) })
            if (!several) return <li key={id(o)}><Item facts={o.facts} {...from(o)}><b>{o.name} {called(o)}</b><span>{placeText(o)}</span><span className="muted">{about(o)}</span></Item></li>
            return (
              <li key={id(o)}>
                <div className="item">
                  <b>{nameOf(group)}</b>
                  <span className="muted" title={group.length > 1 ? 'The largest distance between the places that the sensors report' : undefined}>{group.length > 1 ? `${metres(spread(group))} apart` : 'one sensor'}</span>
                </div>
                <ul>
                  {sensors.flatMap((x) => group.filter((one) => one.sensor === x)).map((one) => (
                    <li key={id(one)}><Item facts={one.facts} {...from(one)}><span>{dot(one.sensor)}{sensorName(one.sensor)} {called(one)}</span><span>{placeText(one)}</span>{about(one) && <span className="muted">{about(one)}</span>}</Item></li>
                  ))}
                </ul>
              </li>
            )
          })}
        </ul>
      )}
      <Part title="Traffic lights" all={lights}>{(x) => <Item facts={x.facts} sources={() => sourcesFor('light', x.slot, x.sensor)}><b className="with-icon"><Icon lamps={x} />{dot(x.sensor)}{x.name}{x.flashing && ', flashing'}</b><span>{whereText(x)}</span></Item>}</Part>
      <Part title="Traffic signs" all={signs}>{(x) => <Item facts={x.facts} sources={() => sourcesFor('sign', x.slot, x.sensor)}><b className="with-icon"><Icon kind={x.kind} label={x.label} />{dot(x.sensor)}{x.name}{x.label && ` ${x.label}`}</b><span>{whereText(x)}</span></Item>}</Part>
      <Part title="Lines" all={lines}>{(x) => <Item facts={x.facts} sources={() => sourcesFor('lane', x.side, x.sensor)}><b>{dot(x.sensor)}{SIDES[x.side]}</b><span>{lineText(x)}</span></Item>}</Part>
      {lines.some((x) => x.guessed) && (
        <p className="muted small">Lines with an unknown type are drawn solid, also when they are dashed. If the camera sends the type, choose it under <b>Signals</b>, Lane lines, <b>Type</b>. The pencil next to it says which number is dashed.</p>
      )}
      <Part title="Road" all={roads}>{(x) => <><b>{dot(x.sensor)}Road</b><Facts facts={x.facts} /></>}</Part>
    </section>
  )
}

function Part<T extends { sensor: string; key?: string; side?: string }>({ title, all, children }: { title: string; all: T[]; children: (one: T) => ReactNode }) {
  if (!all.length) return null
  return <><h4>{title}</h4><ul>{all.map((x, i) => <li key={`${x.sensor}/${x.key ?? x.side ?? ''}/${x.key ? i : ''}`}>{children(x)}</li>)}</ul></>
}

const Facts = ({ facts }: { facts: Fact[] }) => <dl className="told">{facts.map(([name, text]) => <div key={name}><dt>{name}</dt><dd>{text}</dd></div>)}</dl>

const MAIN = 8 // An object can have 30 signals. The place, the speed and the type come first
/** The signals that something comes from. A click puts one into the graph. */
function Sources({ sources }: { sources: Source[] }) {
  const plotted = useWorkspace((s) => s.signals)
  const [all, setAll] = useState(false)
  if (!sources.length) return null
  const shown = all ? sources : sources.slice(0, MAIN)
  const missing = shown.filter((x) => !plotted[x.signal.id])
  return (
    <div className="told sources">
      <h5>Signals {missing.length > 1 && <button type="button" className="link" onClick={() => useWorkspace.getState().addMany(missing)}>Show these in the graph</button>}</h5>
      <dl>{shown.map(({ value, label, signal, group }) => {
        const where = [signal.name, [group.name, group.source].filter(Boolean).join(' · ')].filter(Boolean).join('\n')
        return <div key={value}><dt>{label}</dt><dd>{plotted[signal.id] ? <span title={`${where}\nIs in the graph`}>{signal.name}</span> : <button type="button" className="link" title={`${where}\nClick to show it in the graph`} onClick={() => useWorkspace.getState().add(signal, group)}>{signal.name}</button>}</dd></div>
      })}</dl>
      {sources.length > MAIN && <button type="button" className="link" onClick={() => setAll(!all)}>{all ? 'Fewer signals' : `${sources.length - MAIN} more signals`}</button>}
    </div>
  )
}

/** A row that shows everything else with a click. With `button`, only this word is clicked, because the row has controls of its own.
 *  `id`: the object in the picture. It is marked there while the mouse is on the row, and a click on it opens the row. */
function Item({ facts, sources, id, button, children }: { facts: Fact[]; sources?: () => Source[]; id?: string; button?: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const row = useRef<HTMLDivElement>(null)
  const [pointed, picked] = [useVehicle((s) => !!id && s.pointed.includes(id)), useVehicle((s) => !!id && s.picked.includes(id))]
  useEffect(() => {
    if (!id) return
    setOpen(picked)
  }, [picked])
  // When several were clicked, the first one is the closest to the mouse.
  useEffect(() => { if (open && picked && useVehicle.getState().picked[0] === id) row.current!.scrollIntoView({ block: 'start' }) }, [open, picked])
  const toggle = () => {
    setOpen(!open)
    if (open && picked) useVehicle.setState((s) => ({ picked: s.picked.filter((x) => x !== id) }))
  }
  const about = { type: 'button', 'aria-expanded': open, title: open ? 'Hide the details' : 'Show the details', onClick: toggle } as const
  const more = facts.length > 0 || !!sources
  return (
    <div ref={row} className={pointed || picked ? 'pointed' : undefined} {...(id && { onPointerEnter: () => useVehicle.setState({ pointed: [id] }), onPointerLeave: () => useVehicle.setState({ pointed: [] }) })}>
      {more && !button ? <button {...about} className="item">{children}</button>
        : <div className="item">{children}{button && more && <button {...about} className="link">{button}</button>}</div>}
      {open && sources && <Sources sources={sources()} />}
      {open && facts.length > 0 && <Facts facts={facts} />}
    </div>
  )
}

/** The same drawing as in the picture. */
function Icon(props: { kind: Sign['kind']; label: string } | { lamps: Light }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const theme = useTheme((s) => s.theme)
  const [kind, label, lamps] = 'kind' in props ? [props.kind, props.label, ''] : [null, '', props.lamps.lamps.join()]
  useEffect(() => {
    const ctx = canvas.current!.getContext('2d')!
    ctx.setTransform(2, 0, 0, 2, 26, 26)
    ctx.clearRect(-13, -13, 26, 26)
    if (kind) drawSign(ctx, kind, label, 12.5)
    else drawLight(ctx, { lamps: lamps.split(',').filter(Boolean) as Light['lamps'] }, 25, 'transparent')
  }, [kind, label, lamps, theme])
  return <canvas ref={canvas} width={52} height={52} style={{ width: 26, height: 26 }} aria-hidden />
}
