import { useEffect, useRef, useState } from 'react'
import { IconButton } from '../../shared/ui'
import { type Cluster, clusterText } from './cluster'
import { drawCluster, sizeOf } from './clusterDrawing'

/** The instruments of the car at P1, below the picture. On a canvas, so that a video of the panel has them too. */
export function Dashboard({ cluster, large, onSize, onClose }: { cluster: Cluster; large: boolean; onSize: () => void; onClose: () => void }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [room, setRoom] = useState({ width: 0, height: 0 })
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => { const { width, height } = entry!.contentRect; setRoom({ width, height }) })
    observer.observe(canvas.current!.closest('.vehicle-main')!)
    return () => observer.disconnect()
  }, [])
  const size = sizeOf(cluster, large)
  // Not more than half of the height, because the road matters too.
  const scale = room.width && Math.max(Math.min((room.width - 16) / size.width, (room.height * 0.5) / size.height, 1.4), 0.3)
  const [width, height] = [Math.floor(size.width * scale), Math.floor(size.height * scale)]
  useEffect(() => {
    if (!width) return
    const c = canvas.current!
    const [w, h] = [Math.round(width * devicePixelRatio), Math.round(height * devicePixelRatio)]
    if (c.width !== w || c.height !== h) Object.assign(c, { width: w, height: h })
    const ctx = c.getContext('2d')!
    const { width: all, height: high } = sizeOf(cluster, large)
    ctx.setTransform(w / all, 0, 0, h / high, 0, 0)
    ctx.clearRect(0, 0, all, high)
    drawCluster(ctx, cluster, large, getComputedStyle(document.body).fontFamily)
  }, [cluster, large, width, height])
  return (
    <div className="vehicle-dashboard">
      <canvas ref={canvas} style={{ width, height }} role="img" aria-label={clusterText(cluster)} />
      <div className="dashboard-buttons">
        <IconButton icon={large ? 'down' : 'up'} label={large ? 'Smaller dashboard' : 'Larger dashboard, with the road'} onClick={onSize} />
        <IconButton icon="close" label="Switch the dashboard off" onClick={onClose} />
      </div>
    </div>
  )
}
