import { useEffect, useMemo } from 'react'
import { createPortal } from 'react-dom'
import { seenId, shortSource, type SourcesOf } from './sources'
import { liveText, metres, type Scene, type Seen } from './surroundings'
import { useVehicle } from './vehicle'
import { sensorColor } from './vehicleDrawing'

const MOST = 8 // signals of one object
const FEW = 3 // of each one, when several sensors see something there
const ALONE = 20 // without the list, this is the only place
const OBJECTS = 4

/** Next to the mouse: which sensor has sent this object, and in which signals. Above everything, because the picture is often low. */
export function ObjectTip({ seen, at, sensors, sourcesFor }: { seen: Seen[]; at: { x: number; y: number }; sensors: string[]; sourcesFor: SourcesOf }) {
  const hasList = !!document.querySelector<HTMLElement>('.vehicle aside')?.offsetWidth // next to the video there can be no room for it
  const most = seen.length > 1 ? (hasList ? FEW : MOST) : hasList ? MOST : ALONE
  const place = { ...(at.x > innerWidth / 2 ? { right: innerWidth - at.x + 14 } : { left: at.x + 14 }), ...(at.y > innerHeight / 2 ? { bottom: innerHeight - at.y + 10 } : { top: at.y + 10 }) }
  return createPortal(
    <div className="object-tip" role="tooltip" style={place}>
      {seen.slice(0, OBJECTS).map((o) => {
        const sources = sourcesFor('object', o.slot, o.sensor)
        const messages = [...new Set(sources.map(({ group }) => [group.name, group.source].filter(Boolean).join(' · ')))]
        return (
          <section key={`${o.sensor}/${o.slot}`}>
            <p>{sensors.length > 1 && <i className="sensor-dot" style={{ background: `var(${sensorColor(o.sensor, sensors)})` }} />}<b>{o.name} {metres(Math.hypot(o.ahead, o.side))}</b> {[o.sensor && `from ${o.sensor}`, o.key !== o.slot && `ID ${o.key}`].filter(Boolean).join(', ')}</p>
            <p>{liveText(o)}</p>
            <p className="muted">{[shortSource(sources, o.slot), messages.length === 1 && messages[0] !== shortSource(sources, o.slot) && messages[0]].filter(Boolean).join(' in ')}</p>
            <dl>{sources.slice(0, most).map((x) => <div key={x.value}><dt>{x.label}</dt><dd>{x.signal.name}</dd></div>)}</dl>
            {sources.length > most && <p className="muted small">and {sources.length - most} more</p>}
          </section>
        )
      })}
      {seen.length > OBJECTS && <p className="muted small">and {seen.length - OBJECTS} more objects</p>}
      {hasList && <p className="muted small">Click to see all signals in the list</p>}
    </div>,
    document.fullscreenElement ?? document.body)
}

/** Tells the list what is under the mouse in the picture. */
export function usePointed(ids: string[]) {
  useEffect(() => { useVehicle.setState({ pointed: ids }) }, [ids.join('\n')])
  useEffect(() => () => useVehicle.setState({ pointed: [] }), [])
}
/** The objects under the mouse and those that were clicked, by seenId, and how their signals are called. */
export function useMarked(scene: Scene | null, sourcesFor: SourcesOf): ReadonlyMap<string, string> {
  const ids = useVehicle((s) => [...new Set([...s.pointed, ...s.picked])].join('\n'))
  return useMemo(() => {
    const all = ids.split('\n')
    return new Map((scene?.objects ?? []).filter((o) => all.includes(seenId(o))).map((o) => [seenId(o), shortSource(sourcesFor('object', o.slot, o.sensor), o.slot)]))
  }, [ids, scene, sourcesFor])
}
/** A click on objects opens their rows in the list. The same click again closes them. */
export const pick = (ids: string[]) => useVehicle.setState((s) => ({ picked: ids.join() === s.picked.join() ? [] : ids }))
