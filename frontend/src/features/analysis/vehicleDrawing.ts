import type { VehicleData } from '../../api/types'
import { cssVar } from '../../shared/theme'
import { type Camera, type Pose, roundLength, type Size, toScreen } from './vehicle'

const CAR = { behind: 0.9, wheelbase: 2.7, ahead: 0.95, width: 1.8 } // m
const SMALLEST = 46 // px. On a long way a car in its true size could not be seen

export function drawScene(ctx: CanvasRenderingContext2D, size: Size, camera: Camera, path: VehicleData, pose: Pose | null, t: number | undefined) {
  const [text, plot, line, grid, muted] = ['--text', '--plot', '--line', '--grid', '--text-2'].map(cssVar) as [string, string, string, string, string]
  const at = (x: number, y: number) => toScreen(camera, size, x, y)

  // The ground moves under the car, so one can see that it drives.
  const step = roundLength(camera.scale)
  ctx.strokeStyle = grid
  ctx.lineWidth = 1
  ctx.beginPath()
  const [w, h] = [size.width / 2 / camera.scale, size.height / 2 / camera.scale]
  for (let x = Math.ceil((camera.x - w) / step); x * step <= camera.x + w; x++) { const { left } = at(x * step, 0); ctx.moveTo(Math.round(left) + 0.5, 0); ctx.lineTo(Math.round(left) + 0.5, size.height) }
  for (let y = Math.ceil((camera.y - h) / step); y * step <= camera.y + h; y++) { const { top } = at(0, y * step); ctx.moveTo(0, Math.round(top) + 0.5); ctx.lineTo(size.width, Math.round(top) + 0.5) }
  ctx.stroke()

  ctx.lineJoin = ctx.lineCap = 'round'
  const way = (from: number, to: number) => {
    ctx.beginPath()
    let open = false
    for (let i = from; i < to; i++) {
      const [x, y] = [path.x[i], path.y[i]]
      if (x == null || y == null) { open = false; continue }
      const p = at(x, y)
      if (open) ctx.lineTo(p.left, p.top)
      else ctx.moveTo(p.left, p.top)
      open = true
    }
    ctx.stroke()
  }
  // What is still to come is lighter than what was driven.
  const next = path.t_ns.findIndex((x) => x > (t ?? -1))
  const driven = next < 0 ? path.t_ns.length : next
  ctx.lineWidth = 3
  ctx.strokeStyle = line
  way(Math.max(driven - 1, 0), path.t_ns.length)
  ctx.strokeStyle = muted
  way(0, driven)
  if (pose) drawCar(ctx, at(pose.x, pose.y), camera.scale, pose, { text, plot, muted })
}

function drawCar(ctx: CanvasRenderingContext2D, at: { left: number; top: number }, scale: number, pose: Pose, color: { text: string; plot: string; muted: string }) {
  const length = CAR.behind + CAR.wheelbase + CAR.ahead
  const m = Math.max(scale, SMALLEST / length) // px per metre of the car
  const box = (x: number, y: number, w: number, h: number, r: number) => { ctx.beginPath(); ctx.roundRect(x * m, y * m, w * m, h * m, r * m) }
  ctx.save()
  ctx.translate(at.left, at.top) // the middle of the rear axle, which follows the path
  ctx.rotate(-pose.heading)
  ctx.fillStyle = color.text
  for (const [x, angle] of [[0, 0], [CAR.wheelbase, -pose.wheel]] as const) {
    for (const side of [-1, 1]) {
      ctx.save()
      ctx.translate(x * m, side * 0.82 * m)
      ctx.rotate(angle)
      box(-0.36, -0.14, 0.72, 0.28, 0.08)
      ctx.fill()
      ctx.restore()
    }
  }
  const half = CAR.width / 2
  box(-CAR.behind, -half + 0.06, length, CAR.width - 0.12, 0.5)
  ctx.globalAlpha = 0.9 // the wheels can be seen through the body
  ctx.fillStyle = color.plot
  ctx.fill()
  ctx.globalAlpha = 1
  ctx.strokeStyle = color.text
  ctx.lineWidth = 1.5
  ctx.stroke()
  // Front wheels again, because they show where the driver steers.
  ctx.fillStyle = color.text
  for (const side of [-1, 1]) {
    ctx.save()
    ctx.translate(CAR.wheelbase * m, side * 0.72 * m)
    ctx.rotate(-pose.wheel)
    box(-0.36, -0.13, 0.72, 0.26, 0.08)
    ctx.fill()
    ctx.restore()
  }
  ctx.fillStyle = color.muted
  ctx.globalAlpha = 0.45 // windows
  box(1.75, -0.6, 0.45, 1.2, 0.15)
  ctx.fill()
  box(-0.35, -0.55, 0.3, 1.1, 0.12)
  ctx.fill()
  ctx.globalAlpha = 1
  for (const side of [-1, 1]) {
    const y = side < 0 ? -half + 0.1 : half - 0.55
    box(-CAR.behind - 0.06, y, 0.26, 0.45, 0.06)
    ctx.fillStyle = pose.braking ? '#e5231b' : color.muted
    ctx.fill()
    if (pose.braking) {
      ctx.shadowColor = '#e5231b'
      ctx.shadowBlur = 12
      ctx.fill()
      ctx.shadowBlur = 0
    }
    if (pose.backwards) { // white lamps, next to the red ones
      box(-CAR.behind - 0.06, side < 0 ? -0.36 : 0.12, 0.26, 0.24, 0.05)
      ctx.fillStyle = '#ffffff'
      ctx.fill()
      ctx.lineWidth = 1
      ctx.stroke()
    }
  }
  ctx.restore()
}
