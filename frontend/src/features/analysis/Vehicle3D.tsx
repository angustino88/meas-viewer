import { useEffect, useRef, useState } from 'react'
import type { VehicleData } from '../../api/types'
import { cssVar, useTheme } from '../../shared/theme'
import { Notice } from '../../shared/ui'
import { FunctionChips } from './AroundList'
import { CAMERAS, View3D } from './scene3d'
import type { Scene } from './surroundings'
import { type Camera3D, type Pose, useVehicle } from './vehicle'
import { sensorColor } from './vehicleDrawing'

interface Props { data: VehicleData; pose: Pose | null; t: number | undefined; scene: Scene | null; sensors: string[] }

/** The same as "Around the car", but in 3D. Loaded when it is opened, because three.js is large. */
export default function Vehicle3D({ data, pose, t, scene, sensors }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const [view, setView] = useState<View3D | null>(null)
  const [failed, setFailed] = useState(false)
  const theme = useTheme((s) => s.theme)
  const camera = useVehicle((s) => s.camera3d)

  useEffect(() => {
    let made: View3D
    try {
      made = new View3D(box.current!, theme, useVehicle.getState().camera3d, (camera3d) => useVehicle.setState({ camera3d }))
    } catch {
      setFailed(true)
      return
    }
    setView(made)
    const observer = new ResizeObserver(([entry]) => made.resize(Math.floor(entry!.contentRect.width), Math.floor(entry!.contentRect.height)))
    observer.observe(box.current!)
    return () => { observer.disconnect(); made.dispose(); setView(null) }
  }, [theme])
  useEffect(() => { view?.look(camera) }, [view, camera])
  useEffect(() => {
    view?.show({ path: data, pose, t, scene, colorOf: (sensor) => (sensors.length > 1 ? cssVar(sensorColor(sensor, sensors)) : null) })
  }, [view, data, pose, t, scene, sensors])

  if (failed) return <Notice tone="error">This browser cannot show 3D, because WebGL is switched off or missing. Use “Around the car”.</Notice>
  return (
    <div className="vehicle-scene three" ref={box}>
      <div className="segmented vehicle-cameras" role="group" aria-label="Camera">
        {Object.entries(CAMERAS).map(([name, { label, title, view: at }]) => {
          const on = camera === at || (!camera && name === 'behind')
          return <button key={name} type="button" title={title} aria-pressed={on} onClick={() => useVehicle.setState({ camera3d: name === 'behind' ? null : (at as Camera3D) })}>{label}</button>
        })}
      </div>
      {scene && <FunctionChips functions={scene.functions} />}
      {!pose && <span className="vehicle-hint">The position at P1 is not known.</span>}
    </div>
  )
}
