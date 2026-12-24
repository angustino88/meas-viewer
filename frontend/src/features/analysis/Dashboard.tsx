import { useEffect, useRef, useState } from 'react'
import { CLUSTER, type Cluster, clusterText, drawCluster } from './cluster'

/** The instruments of the car at P1, below the picture. On a canvas, so that a video of the panel has them too. */
export function Dashboard({ cluster }: { cluster: Cluster }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [scale, setScale] = useState(0)
  useEffect(() => {
    // At most two fifths of the height, because the road matters too.
    const observer = new ResizeObserver(([entry]) => { const { width, height } = entry!.contentRect; setScale(Math.max(Math.min((width - 16) / CLUSTER.width, (height * 0.4) / CLUSTER.height, 1.3), 0.3)) })
    observer.observe(canvas.current!.closest('.vehicle-main')!)
    return () => observer.disconnect()
  }, [])
  const [width, height] = [Math.floor(CLUSTER.width * scale), Math.floor(CLUSTER.height * scale)]
  useEffect(() => {
    if (!width) return
    const c = canvas.current!
    const [w, h] = [Math.round(width * devicePixelRatio), Math.round(height * devicePixelRatio)]
    if (c.width !== w || c.height !== h) Object.assign(c, { width: w, height: h })
    const ctx = c.getContext('2d')!
    ctx.setTransform(w / CLUSTER.width, 0, 0, h / CLUSTER.height, 0, 0)
    ctx.clearRect(0, 0, CLUSTER.width, CLUSTER.height)
    drawCluster(ctx, cluster, getComputedStyle(document.body).fontFamily)
  }, [cluster, width, height])
  return <div className="vehicle-dashboard"><canvas ref={canvas} style={{ width, height }} role="img" aria-label={clusterText(cluster)} /></div>
}
