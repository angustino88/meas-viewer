import { useEffect, useRef } from 'react'
import type { LivePointer } from '../../api/types'
import { toX } from '../graph/time'
import { type Pane, type Range, useWorkspace } from '../workspace/store'
import { useLive } from './state'

const inView = (t: number | null | undefined, view: Range | null): t is number => typeof t === 'number' && !!view && t >= view.start && t <= view.end

/** The time at which the others in the live session point. Without a color, because colors belong to the signals. */
export function PointerLayer({ left, width }: { left: number; width: number }) {
  const people = useLive((s) => s.people)
  const client = useLive((s) => s.client)
  const view = useWorkspace((s) => s.view)
  const signals = useWorkspace((s) => s.signals)
  if (!view || width <= 0) return null
  return (
    <div className="pointer-layer" style={{ left, width }}>
      {people.filter((p) => p.client !== client).map(({ client, name, pointer }, i) => inView(pointer?.t, view) && (
        <i key={client} style={{ transform: `translateX(${toX(pointer!.t!, view, width)}px)` }}>
          {!(pointer!.lane && signals[pointer!.lane]) && <b style={{ top: 70 + (i % 6) * 20 }}>{name}</b>}
        </i>
      ))}
    </div>
  )
}

/** The place itself, in the lane with the same signals. A mark is larger, and also there for the one who has made it. */
export function LanePointers({ pane, left, width }: { pane: Pane; left: number; width: number }) {
  const { people, client, following, mark } = useLive()
  const view = useWorkspace((s) => s.view)
  const signals = useWorkspace((s) => s.signals)
  if (!people.length || !view || width <= 0) return null
  const here = (p: LivePointer | null) => !!p?.lane && pane.signals.includes(p.lane) && inView(p.t, view)
  const spot = (key: string, p: LivePointer, name: string, same: boolean, marked: boolean) => {
    const signal = p.signal && signals[p.signal]?.name
    // Who looks around alone can have another scale. Then only the time and the lane are right.
    const exact = same && p.y !== null
    return <Spot key={key} x={toX(p.t!, view, width)} y={exact ? p.y! : null} marked={marked} near={toX(p.t!, view, width) > width * 0.7} text={signal ? `${name}: ${signal}` : name} />
  }
  return (
    <div className="lane-pointers" style={{ left, width }}>
      {people.flatMap((p) => {
        const own = p.client === client
        const same = own || (following && p.following)
        const marked = own ? mark : p.mark
        return [
          !own && !marked && here(p.pointer) && spot(p.client, p.pointer!, p.name, same, false),
          here(marked) && spot(`${p.client} mark ${marked!.t} ${marked!.y}`, marked!, own ? 'You' : p.name, same, true),
        ]
      })}
    </div>
  )
}

function Spot({ x, y, marked, near, text }: { x: number; y: number | null; marked: boolean; near: boolean; text: string }) {
  const element = useRef<HTMLElement>(null)
  // A lane can be out of sight here. Only a mark is worth scrolling to it.
  useEffect(() => { if (marked) element.current!.closest('.lane')?.scrollIntoView({ block: 'nearest' }) }, [marked])
  return (
    <i ref={element} className={`${marked ? 'marked' : ''} ${near ? 'near-end' : ''}`} style={{ left: x }}>
      {y !== null && <span style={{ top: `${y * 100}%` }} />}
      <b style={{ top: y === null ? 12 : `clamp(10px, ${y * 100}%, 100% - 10px)` }}>{text}</b>
    </i>
  )
}
