import { toX } from '../graph/time'
import { useWorkspace } from '../workspace/store'
import { useLive } from './state'

/** Where the others in the live session point in the graph. Without a color, because colors belong to the signals. */
export function PointerLayer({ left, width }: { left: number; width: number }) {
  const people = useLive((s) => s.people)
  const client = useLive((s) => s.client)
  const view = useWorkspace((s) => s.view)
  if (!view || width <= 0) return null
  const others = people.filter((p) => p.client !== client)
  return (
    <div className="pointer-layer" style={{ left, width }}>
      {others.map(({ client, name, pointer_ns: t }, i) => (
        t !== null && t >= view.start && t <= view.end && <i key={client} style={{ transform: `translateX(${toX(t, view, width)}px)` }}><b style={{ top: 70 + (i % 6) * 20 }}>{name}</b></i>
      ))}
    </div>
  )
}
