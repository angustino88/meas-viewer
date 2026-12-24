import { useEffect, useRef, useState } from 'react'
import { indexAt, isBraking, type Moment, momentAt, sampleAt } from './drive'

const START = 14.5 // s of the drive: the braking lies ahead
const STILL = 21.6 // s, for people who want no motion: in the middle of the braking
const CAMERA = 3.6 // m above the road
const CAR = 20 // m from the camera. This is also where P1 is.
const FAR = 330
const FLOW = 0.5 // m of the picture for each m of the drive
const ROAD = 2.6 // m to each side
const BANDS = [3, 26, 48, 85, 150, FAR] // m. The lines get thinner and paler from one to the next.

/** From the back to the front, each lower than the one behind it. `x` and `height` in m. */
const SIGNALS: { name: string; unit: string; color: number; x: number; height: number; top: number; digits: number; read: (m: Moment) => number }[] = [
  { name: 'VehicleSpeed', unit: 'km/h', color: 1, x: 14, height: 12.5, top: 112, digits: 1, read: (m) => m.speed },
  { name: 'EngineSpeed', unit: 'rpm', color: 2, x: 10, height: 7.4, top: 2900, digits: 0, read: (m) => m.rpm },
  { name: 'WheelSpeedFL', unit: 'km/h', color: 4, x: 7, height: 3.9, top: 112, digits: 1, read: (m) => m.wheel },
  { name: 'BrakePressure', unit: 'bar', color: 8, x: 4.6, height: 2, top: 95, digits: 1, read: (m) => m.pressure },
]

/** A car that drives through its own recording: the signals stand beside the road, and P1 is where the car is. */
export function DriveScene() {
  const canvas = useRef<HTMLCanvasElement>(null)
  const time = useRef(0)
  const [playing, setPlaying] = useState(() => !matchMedia('(prefers-reduced-motion: reduce)').matches)
  time.current ||= playing ? START : STILL

  useEffect(() => {
    const element = canvas.current!
    const context = element.getContext('2d')
    if (!context) return
    const style = getComputedStyle(element)
    const colors = SIGNALS.map((s) => style.getPropertyValue(`--series-${s.color}`).trim())
    const font = style.fontFamily
    let frame = 0
    let last = 0
    let [aim, side] = [0, 0] // where the camera wants to be, and is
    const draw = () => {
      const { clientWidth: width, clientHeight: height } = element
      const scale = Math.min(devicePixelRatio, 2)
      const size = [Math.round(width * scale), Math.round(height * scale)] as const
      if (element.width !== size[0] || element.height !== size[1]) [element.width, element.height] = size
      context.setTransform(scale, 0, 0, scale, 0, 0)
      paint(context, width, height, time.current, side, colors, font)
    }
    const step = (now: number) => {
      const passed = Math.min((now - (last || now)) / 1000, 0.1)
      last = now
      time.current += passed
      side += (aim - side) * Math.min(passed * 3, 1)
      draw()
      frame = requestAnimationFrame(step)
    }
    const look = (e: PointerEvent) => { aim = (e.clientX / innerWidth - 0.5) * 2.4 }
    const observer = new ResizeObserver(draw)
    observer.observe(element)
    void document.fonts?.ready.then(draw)
    if (playing) {
      frame = requestAnimationFrame(step)
      addEventListener('pointermove', look)
    }
    return () => { cancelAnimationFrame(frame); observer.disconnect(); removeEventListener('pointermove', look) }
  }, [playing])

  return (
    <>
      <canvas ref={canvas} className="scene" aria-hidden="true" />
      <button type="button" className="scene-motion" onClick={() => setPlaying(!playing)}>{playing ? 'Pause' : 'Play'}</button>
    </>
  )
}

function paint(c: CanvasRenderingContext2D, width: number, height: number, t: number, side: number, colors: string[], font: string) {
  const narrow = width < 760
  const focus = Math.min(height, width * (narrow ? 0.8 : 0.62))
  const [middle, horizon] = [width * (narrow ? 0.4 : 0.55), height * (narrow ? 0.73 : 0.6)]
  const sx = (x: number, z: number) => middle + ((x - side) * focus) / z
  const sy = (y: number, z: number) => horizon + ((CAMERA - y) * focus) / z
  const now = momentAt(t)
  const braking = isBraking(t)
  const away = (way: number) => CAR + (way - now.way) * FLOW
  c.clearRect(0, 0, width, height)

  const ground = c.createLinearGradient(0, horizon, 0, height)
  ground.addColorStop(0, '#1a242d')
  ground.addColorStop(0.25, '#0c1217')
  ground.addColorStop(1, '#07090c')
  c.fillStyle = ground
  c.fillRect(0, horizon, width, height - horizon)

  // The samples in sight, from the camera to the horizon.
  const points: { z: number; m: Moment; i: number }[] = []
  const here = Math.floor(indexAt(t))
  let first = here
  while (away(sampleAt(first).way) > BANDS[0]!) first--
  for (let i = first + 1; ; i++) {
    const m = sampleAt(i)
    const z = away(m.way)
    if (z > FAR) break
    if (z > 120 && i % 2) continue // closer together than the pixels
    points.push({ z, m, i })
  }

  // One line on the ground for each second: the time axis.
  for (const { z, i } of points) {
    if (i % 25) continue
    line(c, [[sx(ROAD, z), sy(0, z)], [sx(SIGNALS[0]!.x, z), sy(0, z)]], '#9fb0be', 1, 0.3 * fade(z))
  }

  SIGNALS.forEach((s, k) => {
    const color = colors[k]!
    const at = points.map((p) => ({ z: p.z, i: p.i, x: sx(s.x, p.z), y: sy((s.read(p.m) / s.top) * s.height, p.z), foot: sy(0, p.z) }))
    const [near, far] = [at[0]!, at.at(-1)!]
    const area = (y: (p: (typeof at)[number]) => number) => {
      c.beginPath()
      c.moveTo(near.x, near.foot)
      smooth(c, at.map((p) => [p.x, y(p)] as const))
      c.lineTo(far.x, far.foot)
      c.closePath()
    }
    // Its reflection on the wet ground, then the mountain itself, which hides what is behind it.
    area((p) => p.foot + (p.foot - p.y) * 0.55)
    c.globalAlpha = 0.06
    c.fillStyle = color
    c.fill()
    area((p) => p.y)
    c.globalAlpha = 0.86
    c.fillStyle = '#080c10'
    c.fill()
    const light = c.createLinearGradient(0, horizon - (s.height / s.x) * (width - middle), 0, horizon + (CAMERA / s.x) * (width - middle))
    light.addColorStop(0, color)
    light.addColorStop(1, `${color}00`)
    c.globalAlpha = 0.62
    c.fillStyle = light
    c.fill()
    for (const p of at) if (!(p.i % 5) && p.z < 150) line(c, [[p.x, p.y], [p.x, p.foot]], color, 1, 0.3 * fade(p.z))
    for (let b = BANDS.length - 1; b > 0; b--) {
      const part = at.filter((p, i) => p.z <= BANDS[b]! && (at[i + 1]?.z ?? FAR) >= BANDS[b - 1]!).map((p) => [p.x, p.y] as const)
      const strength = [1, 1, 0.75, 0.55, 0.4][b - 1]!
      line(c, part, color, 11 * strength, 0.13)
      line(c, part, color, 4.5 * strength, 0.3)
      line(c, part, color, 1.9 * strength, 1)
    }
  })
  c.globalAlpha = 1

  road(c, sx, sy, now, away)

  // P1: a cut through everything where the car is.
  const cut = (x: number, y: number) => [sx(x, CAR), sy(y, CAR)] as const
  line(c, [cut(-ROAD, 0), cut(SIGNALS[0]!.x, 0)], '#fff', 1.5, 0.85)
  SIGNALS.forEach((s, k) => {
    const [x, y] = cut(s.x, (s.read(now) / s.top) * s.height)
    line(c, [cut(s.x, 0), [x, y]], '#fff', 1.2, 0.75)
    c.globalAlpha = 1
    c.fillStyle = '#fff'
    c.beginPath()
    c.arc(x, y, 6, 0, 7)
    c.fill()
    c.fillStyle = colors[k]!
    c.beginPath()
    c.arc(x, y, 3.6, 0, 7)
    c.fill()
  })
  if (!narrow) SIGNALS.forEach((s) => {
    const [x, y] = cut(s.x, (s.read(now) / s.top) * s.height)
    c.textAlign = 'right'
    c.lineJoin = 'round'
    c.lineWidth = 6
    c.strokeStyle = 'rgb(6 9 12 / 80%)'
    for (const [text, size, up, fill] of [[`${s.read(now).toFixed(s.digits)} ${s.unit}`, 21, 8, '#fff'], [s.name, 14, 30, '#b9c5cf']] as const) {
      c.font = `600 ${size}px ${font}`
      c.strokeText(text, x - 14, y - up)
      c.fillStyle = fill
      c.fillText(text, x - 14, y - up)
    }
  })
  car(c, sx(0, CAR), sy(0, CAR), (3.1 * focus) / CAR, braking)
}

const fade = (z: number) => Math.max(1 - z / 160, 0)

function line(c: CanvasRenderingContext2D, points: (readonly [number, number])[], color: string, width: number, alpha: number) {
  c.globalAlpha = alpha
  c.strokeStyle = color
  c.lineWidth = width
  c.lineJoin = 'round'
  c.beginPath()
  if (points[0]) c.moveTo(...points[0])
  smooth(c, points)
  c.stroke()
}

/** Rounded between the points: close to the camera they are far apart. */
function smooth(c: CanvasRenderingContext2D, points: (readonly [number, number])[]) {
  if (points[0]) c.lineTo(...points[0])
  for (let i = 1; i < points.length - 1; i++) {
    const [[x, y], [nextX, nextY]] = [points[i]!, points[i + 1]!]
    c.quadraticCurveTo(x, y, (x + nextX) / 2, (y + nextY) / 2)
  }
  if (points.length > 1) c.lineTo(...points.at(-1)!)
}

type Project = (at: number, z: number) => number
function road(c: CanvasRenderingContext2D, sx: Project, sy: Project, now: Moment, away: (way: number) => number) {
  const stripe = (x: number, half: number, from: number, to: number, fill: string | CanvasGradient, alpha: number, end = half) => {
    c.globalAlpha = alpha
    c.fillStyle = fill
    c.beginPath()
    c.moveTo(sx(x - half, from), sy(0, from))
    c.lineTo(sx(x + half, from), sy(0, from))
    c.lineTo(sx(x + end, to), sy(0, to))
    c.lineTo(sx(x - end, to), sy(0, to))
    c.fill()
  }
  stripe(0, ROAD, 3, FAR, '#151c22', 0.92)
  stripe(ROAD, 0.07, 3, FAR, '#dfe7ee', 0.8)
  const GAP = 16 // m of the drive from one mark to the next
  for (let way = Math.ceil((now.way - 40) / GAP) * GAP; away(way) < 200; way += GAP) if (away(way) > 3) stripe(-ROAD, 0.07, away(way), away(way + 6), '#dfe7ee', 0.8)
  const beam = c.createLinearGradient(0, sy(0, CAR), 0, sy(0, 75))
  beam.addColorStop(0, 'rgb(225 238 255 / 0%)')
  beam.addColorStop(0.3, 'rgb(225 238 255 / 45%)')
  beam.addColorStop(1, 'rgb(225 238 255 / 0%)')
  stripe(0, 1, CAR, 75, beam, 0.6, 3)
  stripe(0, 0.8, CAR, 75, beam, 0.6, 1.8)
  c.globalAlpha = 1
}

const BODY = 'M13 64C15 53 27 48 45 45L59 21C63 13 72 11 100 11S137 13 141 21L155 45C173 48 185 53 187 64L189 95Q189 108 178 108H22Q11 108 11 95Z'
/** From behind, in a box of 200 × 122. */
function car(c: CanvasRenderingContext2D, x: number, y: number, width: number, braking: boolean) {
  const glow = (radius: number, alpha: number, flat: number, at: number) => {
    c.save()
    c.translate(100, at)
    c.scale(1, flat)
    const red = c.createRadialGradient(0, 0, 0, 0, 0, radius)
    red.addColorStop(0, `rgb(255 45 35 / ${alpha}%)`)
    red.addColorStop(1, 'rgb(255 45 35 / 0%)')
    c.fillStyle = red
    c.fillRect(-radius, -radius, 2 * radius, 2 * radius)
    c.restore()
  }
  const shape = (path: string, fill: string | CanvasGradient) => { c.fillStyle = fill; c.fill(new Path2D(path)) }
  c.save()
  c.translate(x - width / 2, y - (120 * width) / 200)
  c.scale(width / 200, width / 200)
  c.globalAlpha = 1
  glow(210, braking ? 62 : 20, 0.34, 140)
  shape('M8 116Q100 104 192 116Q196 126 100 127Q4 126 8 116Z', 'rgb(0 0 0 / 75%)')
  shape('M19 98H49V118Q49 122 45 122H23Q19 122 19 118ZM151 98H181V118Q181 122 177 122H155Q151 122 151 118Z', '#030405')
  shape('M44 43Q29 33 27 40Q27 46 42 47ZM156 43Q171 33 173 40Q173 46 158 47Z', '#1b242c')
  const metal = c.createLinearGradient(0, 11, 0, 108)
  metal.addColorStop(0, '#5a6976')
  metal.addColorStop(0.35, '#3c4954')
  metal.addColorStop(0.55, '#222b33')
  metal.addColorStop(1, '#0a0e12')
  shape(BODY, metal)
  c.strokeStyle = '#a9b8c5'
  c.lineWidth = 1.2
  c.stroke(new Path2D('M13 64C15 53 27 48 45 45L59 21C63 13 72 11 100 11S137 13 141 21L155 45C173 48 185 53 187 64'))
  shape('M60 44L71 24Q74 19 100 19T129 24L140 44Q100 48 60 44Z', '#070b0f')
  shape('M72 41L80 24Q90 21 98 21L84 43Z', 'rgb(190 210 228 / 14%)')
  shape('M80 76H120V89H80Z', '#0b1014')
  shape('M50 98H150L143 108H57Z', '#040608')
  if (braking) glow(120, 70, 0.4, 63)
  shape('M16 60Q100 52 184 60L183 69Q160 64 100 63T17 69Z', braking ? '#ff3a2e' : '#a81f19')
  if (braking) shape('M20 62Q100 55 180 62L179 65Q100 58 21 65Z', '#ffd9d3')
  c.restore()
}
