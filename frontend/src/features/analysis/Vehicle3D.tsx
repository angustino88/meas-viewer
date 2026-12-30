import { type PointerEvent, useEffect, useRef, useState } from 'react'
import type { VehicleData } from '../../api/types'
import { cssVar, useTheme } from '../../shared/theme'
import { Notice } from '../../shared/ui'
import { FunctionChips } from './AroundList'
import { ObjectTip, pick, useMarked, usePointed } from './ObjectTip'
import { carFile } from './carModel'
import { CAMERAS, View3D } from './scene3d'
import { seenId, type SourcesOf } from './sources'
import type { Scene } from './surroundings'
import { type Camera3D, type Pose, useVehicle } from './vehicle'
import { sensorColor } from './vehicleDrawing'

interface Props { data: VehicleData; pose: Pose | null; t: number | undefined; scene: Scene | null; sensors: string[]; sourcesFor: SourcesOf }

/** The same as "Around the car", but in 3D. Loaded when it is opened, because three.js is large. */
export default function Vehicle3D({ data, pose, t, scene, sensors, sourcesFor }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const [view, setView] = useState<View3D | null>(null)
  const [failed, setFailed] = useState(false)
  const theme = useTheme((s) => s.theme)
  const camera = useVehicle((s) => s.camera3d)
  const [mouse, setMouse] = useState<{ x: number; y: number } | null>(null)
  const pressed = useRef<{ x: number; y: number } | null>(null)
  const under = (at: { x: number; y: number }) => { const area = box.current!.getBoundingClientRect(); return view?.pick(at.x - area.left, at.y - area.top) ?? [] }
  const objects = mouse && view ? under(mouse) : []
  usePointed(objects.map(seenId))
  const marked = useMarked(scene, sourcesFor)
  const inPicture = (e: PointerEvent) => (e.target as Element).tagName === 'CANVAS' // and not one of the buttons

  useEffect(() => {
    let made: View3D
    try {
      made = new View3D(box.current!, theme, useVehicle.getState().camera3d, (camera3d) => useVehicle.setState({ camera3d }))
    } catch {
      setFailed(true)
      return
    }
    setView(made)
    let gone = false
    void carFile().then((file) => { if (file && !gone) made.drive(file) }).catch(() => undefined) // the simple car stays
    const observer = new ResizeObserver(([entry]) => made.resize(Math.floor(entry!.contentRect.width), Math.floor(entry!.contentRect.height)))
    observer.observe(box.current!)
    return () => { gone = true; observer.disconnect(); made.dispose(); setView(null) }
  }, [theme])
  useEffect(() => { view?.look(camera) }, [view, camera])
  useEffect(() => {
    view?.show({ path: data, pose, t, scene, colorOf: (sensor) => (sensors.length > 1 ? cssVar(sensorColor(sensor, sensors)) : null), marked })
  }, [view, data, pose, t, scene, sensors, marked])

  if (failed) return <Notice tone="error">This browser cannot show 3D, because WebGL is switched off or missing. Use “Around the car”.</Notice>
  return (
    <div className={`vehicle-scene three${objects.length ? ' over' : ''}`} ref={box} onPointerLeave={() => setMouse(null)}
      onPointerMove={(e) => setMouse(e.buttons || !inPicture(e) ? null : { x: e.clientX, y: e.clientY })}
      onPointerDownCapture={(e) => { pressed.current = e.button || !inPicture(e) ? null : { x: e.clientX, y: e.clientY } }}
      onPointerUp={(e) => {
        const from = pressed.current
        pressed.current = null
        if (from && Math.hypot(e.clientX - from.x, e.clientY - from.y) < 4) pick(under(from).map(seenId)) // otherwise the camera was turned
      }}>
      <div className="segmented vehicle-cameras" role="group" aria-label="Camera">
        {Object.entries(CAMERAS).map(([name, { label, title, view: at }]) => {
          const on = camera === at || (!camera && name === 'behind')
          return <button key={name} type="button" title={title} aria-pressed={on} onClick={() => useVehicle.setState({ camera3d: name === 'behind' ? null : (at as Camera3D) })}>{label}</button>
        })}
      </div>
      {scene && <FunctionChips functions={scene.functions} />}
      {mouse && objects.length > 0 && <ObjectTip seen={objects} at={mouse} sensors={sensors} sourcesFor={sourcesFor} />}
      {!pose && <span className="vehicle-hint">The position at P1 is not known.</span>}
    </div>
  )
}
