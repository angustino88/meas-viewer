import { type PointerEvent, useEffect, useRef, useState } from 'react'
import { cssVar, useTheme } from '../../shared/theme'
import { Notice, Spinner } from '../../shared/ui'
import { useProbeValues } from '../workspace/data'
import { carFile } from './carModel'
import { type Chosen, NOT_THERE, partNames, type PartRow, partsOfChosen } from './carParts'
import { look } from './models3d'
import { PartsView } from './partsView'
import { simpleCar } from './simpleCar'
import { readout, useVehicle } from './vehicle'

interface Props { measurementId: string; rows: PartRow[]; there: ReadonlySet<string>; onCar: (there: ReadonlySet<string>) => void }

/** The car alone, with a line from the chosen signal to its parts. Loaded when it is opened, because three.js is large. */
export default function CarPicture({ measurementId, rows, there, onCar }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const [view, setView] = useState<PartsView | null>(null)
  const [loaded, setLoaded] = useState(0)
  const [problem, setProblem] = useState<'webgl' | 'file' | null>(null)
  const theme = useTheme((s) => s.theme)
  const { part, apart, through } = useVehicle()
  const pressed = useRef<{ x: number; y: number } | null>(null)
  const chosen = partsOfChosen(part, rows, there)

  useEffect(() => {
    let [made, gone]: [PartsView | null, boolean] = [null, false]
    const observer = new ResizeObserver(([entry]) => made?.resize(Math.floor(entry!.contentRect.width), Math.floor(entry!.contentRect.height)))
    void carFile((x) => { if (!gone) setLoaded(x) }).catch(() => { if (!gone) setProblem('file'); return null }).then((file) => {
      if (gone) return
      try {
        made = new PartsView(box.current!, theme, file ?? simpleCar(look('#5f7f9e')), cssVar('--on-text'))
      } catch {
        return setProblem('webgl')
      }
      onCar(made.there)
      setView(made)
      observer.observe(box.current!)
    })
    return () => { gone = true; observer.disconnect(); made?.dispose(); setView(null) }
  }, [theme])
  useEffect(() => { view?.show({ chosen, far: apart, through }) }, [view, chosen.join(), apart, through])

  if (problem === 'webgl') return <Notice tone="error">This browser cannot show 3D, because WebGL is switched off or missing. The list of signals still shows the part to which each signal belongs.</Notice>
  const place = (e: PointerEvent) => { const area = box.current!.getBoundingClientRect(); return [e.clientX - area.left, e.clientY - area.top] as const }
  const inPicture = (e: PointerEvent) => (e.target as Element).tagName === 'CANVAS'
  return (
    <>
      <div className="vehicle-scene car-picture" ref={box}
        onPointerDownCapture={(e) => { pressed.current = e.button || !inPicture(e) ? null : { x: e.clientX, y: e.clientY } }}
        onPointerUp={(e) => {
          const from = pressed.current
          pressed.current = null
          if (!from || Math.hypot(e.clientX - from.x, e.clientY - from.y) >= 4) return // the car was turned
          const id = view?.pick(...place(e))
          if (id) useVehicle.setState({ part: { kind: 'part', id } })
        }}>
        {view ? part && <Tag key={`${part.kind}${part.id}`} {...{ measurementId, rows, part, there }} /> : (
          <div className="car-loading"><Spinner label="Loading the car" />{loaded > 0 && <progress max={1} value={loaded} />}</div>
        )}
      </div>
      {problem === 'file' && <Notice tone="warning">The car on the server could not be loaded, so a simple one is shown. An administrator can check the file.</Notice>}
      <div className="car-bar">
        <label>Take apart <input type="range" min={0} max={100} value={Math.round(apart * 100)} onChange={(e) => useVehicle.setState({ apart: Number(e.target.value) / 100 })} /></label>
        <label title="While a part is selected, all other parts are shown pale"><input type="checkbox" checked={through} onChange={(e) => useVehicle.setState({ through: e.target.checked })} /> See through the rest</label>
        <button type="button" title="Assemble the car and clear the selection" onClick={() => { useVehicle.setState({ part: null, apart: 0 }); view?.look() }}>Whole car</button>
      </div>
    </>
  )
}

/** What the lines come from. */
function Tag({ measurementId, rows, part, there }: { measurementId: string; rows: PartRow[]; part: Chosen; there: ReadonlySet<string> }) {
  const row = part.kind === 'signal' ? rows.find((x) => x.signal.id === part.id) : undefined
  const { values } = useProbeValues(measurementId, row ? [row.signal.id] : [])
  const parts = partsOfChosen(part, rows, there)
  if (part.kind === 'signal' && !row) return null // it was taken away under "Signals"
  const own = rows.filter((x) => (part.kind === 'message' ? x.group.id === part.id : (x.parts as string[] | null)?.includes(part.id)))
  const exact = row && values.get(row.signal.id)
  const at = exact?.status === 'ready' ? readout(exact.p1.value, row!.signal.value_table, row!.signal.unit) : ''
  const none = part.kind === 'signal' ? row!.parts === null : part.kind === 'message' && own.every((x) => x.parts === null)
  return (
    <div className="car-tag" role="status">
      <b>{none ? NOT_THERE : partNames(parts)}</b>
      <span>{row ? <>{row.signal.name}{at && <> {at}</>}</> : part.kind === 'message' ? `Message ${own[0]?.group.name ?? ''}` : own.length === 1 ? '1 signal' : `${own.length || 'No'} signals`}</span>
    </div>
  )
}
