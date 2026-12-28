import type { VehicleData } from '../../api/types'
import { cssVar } from '../../shared/theme'
import { type Alert, alertsOf } from './functions'
import { drawLight, drawSign } from './signs'
import { seenId } from './sources'
import { dashes, liveText, metres, nameOf, type Scene, WALKER } from './surroundings'
import { type Camera, ownSpeed, type Pose, roundLength, type Size, toScreen } from './vehicle'

const CAR = { behind: 0.9, wheelbase: 2.7, ahead: 0.95, width: 1.8 } // m
const RED = '#e5231b'
const AMBER = '#ff9d0a'
/** How the light falls on the road: from which place on each side, how far, how wide. Only a picture: no signal says how far it reaches. */
const BEAMS = { fog_front: { side: 0.62, reach: 9, half: 0.75 }, low_beam: { side: 0.6, reach: 20, half: 0.34 }, high_beam: { side: 0.5, reach: 42, half: 0.17 } } as const
/** With several sensors each one has a color, from those of the signals. Red stays for the brake lamps. */
export const sensorColor = (sensor: string, sensors: string[]) => `--series-${(sensors.indexOf(sensor) % 7) + 1}`
const LENGTH = CAR.behind + CAR.wheelbase + CAR.ahead
const SMALLEST = 46 // px. On a long way a car in its true size could not be seen
/** From here on everything has its true size, so the others can be drawn next to the car. */
export const trueSize = (camera: Camera) => camera.scale * LENGTH >= 18

const NONE: ReadonlyMap<string, string> = new Map()
/** `marked`: the objects under the mouse and those that were clicked, by seenId, and how their signals are called. */
export function drawScene(ctx: CanvasRenderingContext2D, size: Size, camera: Camera, path: VehicleData, pose: Pose | null, t: number | undefined, scene: Scene | null, sensors: string[], marked: ReadonlyMap<string, string> = NONE) {
  const [text, plot, line, grid, muted] = ['--text', '--plot', '--line', '--grid', '--text-2'].map(cssVar) as [string, string, string, string, string]
  const at = (x: number, y: number) => toScreen(camera, size, x, y)

  // The ground moves under the car, so one can see that it drives.
  const step = roundLength(camera.scale)
  ctx.strokeStyle = grid
  ctx.lineWidth = 1
  ctx.beginPath()
  const [w, h] = [size.width / 2 / camera.scale, size.height / 2 / camera.scale]
  if (camera.angle) {
    const r = Math.hypot(w, h)
    const line = (x0: number, y0: number, x1: number, y1: number) => { const [a, b] = [at(x0, y0), at(x1, y1)]; ctx.moveTo(a.left, a.top); ctx.lineTo(b.left, b.top) }
    for (let x = Math.ceil((camera.x - r) / step); x * step <= camera.x + r; x++) line(x * step, camera.y - r, x * step, camera.y + r)
    for (let y = Math.ceil((camera.y - r) / step); y * step <= camera.y + r; y++) line(camera.x - r, y * step, camera.x + r, y * step)
  } else {
    for (let x = Math.ceil((camera.x - w) / step); x * step <= camera.x + w; x++) { const { left } = at(x * step, 0); ctx.moveTo(Math.round(left) + 0.5, 0); ctx.lineTo(Math.round(left) + 0.5, size.height) }
    for (let y = Math.ceil((camera.y - h) / step); y * step <= camera.y + h; y++) { const { top } = at(0, y * step); ctx.moveTo(0, Math.round(top) + 0.5); ctx.lineTo(size.width, Math.round(top) + 0.5) }
  }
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
  if (!pose) return
  const near = scene && trueSize(camera) ? scene : null
  const colorOf = (sensor: string) => (sensors.length > 1 ? cssVar(sensorColor(sensor, sensors)) : null)
  if (near) drawBeams(ctx, at(pose.x, pose.y), camera.scale, pose.heading - (camera.angle ?? 0), pose)
  const own = ownLabel(ctx, at(pose.x, pose.y), camera, pose)
  const watched = near ? drawAround(ctx, size, camera, pose, near, { text, plot, muted }, colorOf, own ? [own] : [], marked) : []
  drawCar(ctx, at(pose.x, pose.y), near ? camera.scale : Math.max(camera.scale, SMALLEST / LENGTH), { ...pose, heading: pose.heading - (camera.angle ?? 0) }, { text, plot, muted })
  if (near) drawSensors(ctx, at(pose.x, pose.y), camera.scale, pose.heading - (camera.angle ?? 0), near, colorOf, muted)
  if (near) drawAlerts(ctx, at(pose.x, pose.y), camera.scale, pose.heading - (camera.angle ?? 0), alertsOf(near.functions))
  if (own && !watched.some((x) => covers(x, own))) drawName(ctx, own.text, own.left, own.top, { text, plot, muted }) // the speed is in the list too
}

type Place = { left: number; top: number; width: number }
const covers = (a: Place, b: Place) => Math.abs(a.left - b.left) < (a.width + b.width) / 2 + 6 && Math.abs(a.top - b.top) < 17
const nameFont = () => `600 13px ${getComputedStyle(document.body).fontFamily}`
function drawName(ctx: CanvasRenderingContext2D, text: string, left: number, top: number, color: Colors) {
  Object.assign(ctx, { font: nameFont(), textAlign: 'center', textBaseline: 'alphabetic', lineJoin: 'round', lineWidth: 4, strokeStyle: color.plot, fillStyle: color.text })
  ctx.strokeText(text, left, top)
  ctx.fillText(text, left, top)
}

/** The speed of the own car, above it. */
function ownLabel(ctx: CanvasRenderingContext2D, at: { left: number; top: number }, camera: Camera, pose: Pose) {
  const text = ownSpeed(pose)
  if (text === null) return null
  const m = Math.max(camera.scale, SMALLEST / LENGTH)
  const heading = pose.heading - (camera.angle ?? 0)
  const middle = (LENGTH / 2 - CAR.behind) * m
  const half = (Math.abs(Math.sin(heading)) * LENGTH + Math.abs(Math.cos(heading)) * CAR.width) * m / 2
  ctx.font = nameFont()
  return { text, left: at.left + middle * Math.cos(heading), top: at.top - middle * Math.sin(heading) - half - 12, width: ctx.measureText(text).width } // the marks of the sensors stick out a bit
}

/** Where the sensors are on the car, and where they look. So a wrong angle in the mapping can be seen. */
function drawSensors(ctx: CanvasRenderingContext2D, at: { left: number; top: number }, m: number, heading: number, { mounted, health }: Scene, colorOf: (sensor: string) => string | null, other: string) {
  ctx.save()
  ctx.translate(at.left, at.top)
  ctx.rotate(-heading)
  for (const { sensor, x, y, yaw } of mounted) {
    ctx.fillStyle = colorOf(sensor) ?? other
    ctx.beginPath()
    ctx.moveTo(x * m, -y * m)
    ctx.arc(x * m, -y * m, Math.max(0.7 * m, 7), -yaw - 0.45, -yaw + 0.45)
    ctx.closePath()
    if (health.some((h) => h.sensor === sensor && h.problems.length)) { // not to be trusted now
      ctx.strokeStyle = ctx.fillStyle
      ctx.lineWidth = 1.5
      ctx.stroke()
    } else ctx.fill()
  }
  ctx.restore()
}

/** Where a function warns or brakes: beside the car, or in front of it or behind it like waves. */
function drawAlerts(ctx: CanvasRenderingContext2D, at: { left: number; top: number }, m: number, heading: number, alerts: Alert[]) {
  ctx.save()
  ctx.translate(at.left, at.top)
  ctx.rotate(-heading)
  ctx.lineCap = 'round'
  const [front, side] = [LENGTH - CAR.behind, CAR.width / 2 + 0.4]
  for (const { where, strong } of alerts) {
    ctx.strokeStyle = strong ? RED : AMBER
    const waves = (x: number, y: number, angle: number, half: number) => {
      for (const [r, alpha] of [[0.9, 1], [1.5, 0.7], [2.1, 0.4]] as const) {
        ctx.globalAlpha = alpha
        ctx.lineWidth = Math.max(0.2 * m, 3)
        ctx.beginPath()
        ctx.arc(x * m, y * m, r * m, angle - half, angle + half)
        ctx.stroke()
      }
    }
    const bar = (from: number, to: number, y: number) => {
      ctx.lineWidth = Math.max(0.3 * m, 4)
      ctx.beginPath()
      ctx.moveTo(from * m, y * m)
      ctx.lineTo(to * m, y * m)
      ctx.stroke()
    }
    if (where === 'front') waves(front - 0.3, 0, 0, 0.75)
    else if (where === 'rear') waves(-CAR.behind + 0.3, 0, Math.PI, 0.75)
    else {
      const y = where.endsWith('left') ? -1 : 1
      if (where.startsWith('rear_')) waves(-CAR.behind + 0.2, 0.6 * y, y * 2.1, 0.5)
      else if (where.startsWith('line_')) bar(CAR.wheelbase - 0.6, front - 0.1, side * y) // beside the front wheels, where the line is crossed
      else bar(-CAR.behind + 0.1, 0.9, side * y)
    }
    ctx.globalAlpha = 1
  }
  ctx.restore()
}

/** The light of the headlights and the front fog lights on the road. */
function drawBeams(ctx: CanvasRenderingContext2D, at: { left: number; top: number }, m: number, heading: number, { lamps }: Pose) {
  ctx.save()
  ctx.translate(at.left, at.top)
  ctx.rotate(-heading)
  for (const name of ['fog_front', 'low_beam', 'high_beam'] as const) {
    if (!lamps.includes(name)) continue
    const { side, reach, half } = BEAMS[name]
    for (const y of [-side, side]) {
      const [x0, y0, r] = [(LENGTH - CAR.behind - 0.1) * m, y * m, reach * m]
      const light = ctx.createRadialGradient(x0, y0, 0, x0, y0, r)
      light.addColorStop(0, 'rgba(255, 214, 92, 0.42)')
      light.addColorStop(1, 'rgba(255, 214, 92, 0)')
      ctx.fillStyle = light
      ctx.beginPath()
      ctx.moveTo(x0, y0)
      ctx.arc(x0, y0, r, -half, half)
      ctx.closePath()
      ctx.fill()
    }
  }
  ctx.restore()
}

interface Colors { text: string; plot: string; muted: string }

/** What the sensors see now: the lane lines, and the others on the road in their true size. */
function drawAround(ctx: CanvasRenderingContext2D, size: Size, camera: Camera, pose: Pose, scene: Scene, color: Colors, colorOf: (sensor: string) => string | null, taken: Place[], marked: ReadonlyMap<string, string>): Place[] {
  const [cos, sin] = [Math.cos(pose.heading), Math.sin(pose.heading)]
  const at = (x: number, y: number) => toScreen(camera, size, pose.x + x * cos - y * sin, pose.y + x * sin + y * cos)
  const m = camera.scale
  const draw = (points: { x: number; y: number }[]) => {
    ctx.beginPath()
    points.forEach((p, i) => { const { left, top } = at(p.x, p.y); if (i) ctx.lineTo(left, top); else ctx.moveTo(left, top) })
  }
  for (const { points, sensor } of scene.spaces) {
    draw(points)
    ctx.closePath()
    ctx.globalAlpha = 0.12
    ctx.fillStyle = colorOf(sensor) ?? color.muted
    ctx.fill()
    ctx.globalAlpha = 1
  }
  for (const { points, sensor, dashed, width, edge } of scene.lines) {
    ctx.strokeStyle = colorOf(sensor) ?? color.text
    // An edge of the road is wider than any line on it.
    ctx.lineWidth = edge === null ? Math.max(width * m, 1.5) : Math.max(0.3 * m, 3.5)
    ctx.globalAlpha = edge === null ? 1 : 0.55
    ctx.lineCap = dashed || edge !== null ? 'butt' : 'round'
    for (const part of dashed ? dashes(points, pose.way) : [points]) { draw(part); ctx.stroke() }
    ctx.globalAlpha = 1
  }
  ctx.lineWidth = 1.5
  for (const o of scene.objects) {
    const own = colorOf(o.sensor)
    const p = at(o.x, o.y)
    ctx.save()
    ctx.translate(p.left, p.top)
    ctx.rotate((camera.angle ?? 0) - pose.heading - (o.heading ?? 0))
    ctx.beginPath()
    if (o.round) ctx.arc(0, 0, Math.max(WALKER * m, 4), 0, 7)
    else {
      const [length, width] = [Math.max(o.length * m, 6), Math.max(o.width * m, 4)]
      ctx.roundRect(-length / 2, -width / 2, length, width, Math.min(0.35 * m, width / 3))
    }
    if (!own) { // covers the path and the lines, but not what another sensor sees there
      ctx.fillStyle = color.plot
      ctx.fill()
    }
    ctx.strokeStyle = own ?? color.text
    ctx.lineWidth = (own ? 2 : 1.5) + (o.selected ? 1.75 : 0)
    ctx.fillStyle = own ?? color.muted
    ctx.globalAlpha = (own ? 0.18 : o.round ? 1 : 0.35) * (o.predicted ? 0.3 : 1)
    ctx.fill()
    ctx.globalAlpha = 1
    if (o.predicted) { ctx.setLineDash([5, 4]); ctx.lineCap = 'butt' } // it is not seen now
    ctx.stroke()
    if (marked.has(seenId(o))) { // a second frame around it
      ctx.beginPath()
      if (o.round) ctx.arc(0, 0, Math.max(WALKER * m, 4) + 5, 0, 7)
      else ctx.roundRect(-Math.max(o.length * m, 6) / 2 - 5, -Math.max(o.width * m, 4) / 2 - 5, Math.max(o.length * m, 6) + 10, Math.max(o.width * m, 4) + 10, 5)
      ctx.setLineDash([])
      ctx.lineWidth = 2.5
      ctx.strokeStyle = color.text
      ctx.stroke()
    }
    ctx.restore()
  }
  for (const x of scene.lights) if (x.x !== null && x.y !== null) {
    const p = at(x.x, x.y)
    ctx.save()
    ctx.translate(p.left, p.top)
    drawLight(ctx, x, 30, colorOf(x.sensor) ?? color.text)
    ctx.restore()
    taken.push({ left: p.left, top: p.top + 5, width: 16 })
  }
  for (const x of scene.signs) if (x.x !== null && x.y !== null) {
    const p = at(x.x, x.y)
    ctx.save()
    ctx.translate(p.left, p.top)
    const own = colorOf(x.sensor)
    if (own) { ctx.beginPath(); ctx.arc(0, 0, 15.5, 0, 7); ctx.strokeStyle = own; ctx.lineWidth = 2; ctx.stroke() }
    drawSign(ctx, x.kind, x.label, 13)
    ctx.restore()
    taken.push({ left: p.left, top: p.top + 5, width: 28 })
  }
  // The closest ones first. A name that would cover another one is only in the list.
  const watched: Place[] = []
  ctx.font = nameFont()
  const isMarked = (group: Scene['groups'][number]) => group.some((o) => marked.has(seenId(o)))
  for (const group of marked.size ? [...scene.groups].sort((a, b) => Number(isMarked(b)) - Number(isMarked(a))) : scene.groups) { // one name for what several sensors see
    const o = group[0]!
    const p = at(o.x, o.y)
    const from = [...new Set(group.flatMap((x) => marked.get(seenId(x)) || []))]
    const text = [`${nameOf(group)} ${metres(Math.hypot(o.ahead, o.side))}`, ...from].join(' · ')
    const more = isMarked(group) ? liveText(o) : ''
    const width = Math.max(ctx.measureText(text).width, more ? ctx.measureText(more).width : 0)
    const half = o.round ? Math.max(WALKER * m, 4) : (Math.hypot(o.length * sinOf(o, pose, camera), o.width) * m) / 2
    const usual = o.side < -0.5 ? p.top + half + (more ? 21 : 16) : p.top - half - (more ? 28 : 6) // away from what is on the other side
    if (more) { // somebody watches it, so it stays inside of the picture, also when that is small
      const [left, top] = [keepIn(p.left, width / 2 + 6, size.width - width / 2 - 6), keepIn(usual, 16, size.height - 25)]
      watched.push({ left, top, width }, { left, top: top + 17, width })
      taken.push(...watched.slice(-2))
      drawName(ctx, text, left, top, color)
      drawName(ctx, more, left, top + 17, color)
      continue
    }
    if (p.left < 0 || p.left > size.width || taken.some((x) => covers(x, { left: p.left, top: usual, width }))) continue
    taken.push({ left: p.left, top: usual, width })
    drawName(ctx, text, p.left, usual, color)
  }
  return watched
}

export const keepIn = (x: number, least: number, most: number) => Math.max(Math.min(x, most), least)
const sinOf = (o: { heading: number | null }, pose: Pose, camera: Camera) => Math.abs(Math.sin(pose.heading + (o.heading ?? 0) - (camera.angle ?? 0)))

function drawCar(ctx: CanvasRenderingContext2D, at: { left: number; top: number }, m: number, pose: Pose, color: Colors) {
  const length = LENGTH
  const box = (x: number, y: number, w: number, h: number, r: number) => { ctx.beginPath(); ctx.roundRect(x * m, y * m, w * m, h * m, r * m) }
  ctx.save()
  ctx.translate(at.left, at.top) // the middle of the rear axle, which follows the path
  ctx.rotate(-pose.heading)
  // A wheel that locks or spins is red.
  const wheelColor = (axle: 'f' | 'r', side: number) => (pose.slips.includes(`wheel_speed_${axle}${side < 0 ? 'l' : 'r'}`) ? RED : color.text)
  for (const [x, angle] of [[0, 0], [CAR.wheelbase, -pose.wheel]] as const) {
    for (const side of [-1, 1]) {
      ctx.save()
      ctx.translate(x * m, side * 0.82 * m)
      ctx.rotate(angle)
      ctx.fillStyle = wheelColor(x ? 'f' : 'r', side)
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
  for (const side of [-1, 1]) {
    ctx.fillStyle = wheelColor('f', side)
    ctx.save()
    ctx.translate(CAR.wheelbase * m, side * 0.72 * m)
    ctx.rotate(-pose.wheel)
    box(-0.36, -0.13, 0.72, 0.26, 0.08)
    ctx.fill()
    ctx.restore()
  }
  // What is open: a door turns around its front edge, which is where it is in the 3D model.
  const wide = (points: [number, number][]) => {
    ctx.beginPath()
    points.forEach(([x, y]) => ctx.lineTo(x * m, y * m))
    ctx.lineWidth = Math.max(0.12 * m, 3)
    ctx.lineCap = 'round'
    ctx.strokeStyle = RED
    ctx.stroke()
  }
  for (const name of pose.open) {
    const side = name.endsWith('l') ? -1 : 1
    if (name.startsWith('door')) { const x = name[5] === 'f' ? 2.1 : 1; wide([[x, side * half], [x - 0.5, side * (half + 0.86)]]) }
    else if (name === 'hood') wide([[2.75, -0.6], [2.75, 0.6]])
    else wide([[-0.5, -0.6], [-0.5, 0.6]])
  }
  ctx.lineWidth = 1.5
  ctx.fillStyle = color.muted
  ctx.globalAlpha = 0.45 // windows
  box(1.75, -0.6, 0.45, 1.2, 0.15)
  ctx.fill()
  box(-0.35, -0.55, 0.3, 1.1, 0.12)
  ctx.fill()
  ctx.globalAlpha = 1
  const lamp = (on: boolean, light: string, glow = 12) => {
    ctx.fillStyle = on ? light : color.muted
    ctx.fill()
    if (!on) return
    ctx.shadowColor = light
    ctx.shadowBlur = glow
    ctx.fill()
    ctx.shadowBlur = 0
  }
  const front = length - CAR.behind
  for (const side of [-1, 1]) {
    const beam = pose.lamps.includes('low_beam') || pose.lamps.includes('high_beam')
    if (beam) { box(front - 0.34, side < 0 ? -half + 0.24 : half - 0.64, 0.26, 0.4, 0.08); lamp(true, '#ffe9a3') }
    if (pose.lamps.includes('fog_front')) { box(front - 0.16, side < 0 ? -0.5 : 0.28, 0.14, 0.22, 0.05); lamp(true, '#ffe9a3', 8) }
    if (pose.lamps.includes(side < 0 ? 'left' : 'right')) for (const x of [front - 0.62, -CAR.behind + 0.22]) {
      box(x, side < 0 ? -half - 0.02 : half - 0.24, 0.42, 0.26, 0.08)
      lamp(true, AMBER, 16)
    }
  }
  if (pose.lamps.includes('fog_rear')) { box(-CAR.behind - 0.06, -0.11, 0.2, 0.22, 0.05); lamp(true, RED) }
  for (const side of [-1, 1]) {
    const y = side < 0 ? -half + 0.1 : half - 0.55
    box(-CAR.behind - 0.06, y, 0.26, 0.45, 0.06)
    lamp(pose.braking, RED)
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
