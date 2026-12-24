import type { Door, Telltale } from '../../api/types'

/** The usual symbols of the warning lamps, drawn around 0 and about 26 high. Their colors are those of UN R121. */
type Ctx = CanvasRenderingContext2D
type Write = (text: string, x: number, y: number, size: number, color: string, how?: { weight?: number }) => void
const [RED, AMBER, GREEN, DARK] = ['#ff3b30', '#ffb020', '#2fe07a', '#0a0e12']
export const TELLTALE_COLORS: Record<Telltale, string> = {
  ready: GREEN, parking_brake: RED, brake_system: RED, seat_belt: RED, airbag: RED, door_open: RED, oil_pressure: RED, coolant_hot: RED, charging: RED,
  check_engine: AMBER, abs: AMBER, esc: AMBER, tyre_pressure: AMBER, fuel_low: AMBER, power_limited: AMBER, ev_system: AMBER,
}
export const TELLTALE_WIDTH = (name: Telltale) => (name === 'ready' ? 76 : 46)

const path = (ctx: Ctx, points: readonly (readonly [number, number])[], close = false) => {
  ctx.beginPath()
  points.forEach(([x, y]) => ctx.lineTo(x, y))
  if (close) ctx.closePath()
}
const stroke = (ctx: Ctx, ...points: (readonly [number, number])[]) => { path(ctx, points); ctx.stroke() }
const outline = (ctx: Ctx, ...points: (readonly [number, number])[]) => { path(ctx, points, true); ctx.stroke() }
const fill = (ctx: Ctx, ...points: (readonly [number, number])[]) => { path(ctx, points, true); ctx.fill() }
const ring = (ctx: Ctx, x: number, y: number, r: number, from = 0, to = 7) => { ctx.beginPath(); ctx.arc(x, y, r, from, to); ctx.stroke() }
const dot = (ctx: Ctx, x: number, y: number, r: number) => { ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill() }
const wave = (ctx: Ctx, y: number) => { ctx.beginPath(); ctx.moveTo(-12, y); for (let x = -12; x < 12; x += 6) { ctx.quadraticCurveTo(x + 1.5, y - 3, x + 3, y); ctx.quadraticCurveTo(x + 4.5, y + 3, x + 6, y) } ctx.stroke() }
/** The drum of a brake with its two shoes. */
const brake = (ctx: Ctx) => {
  ring(ctx, 0, 0, 9)
  ring(ctx, 0, 0, 13.5, -0.75, 0.75)
  ring(ctx, 0, 0, 13.5, Math.PI - 0.75, Math.PI + 0.75)
}

/** The own car from above, its front at the top, about 26 high. What is open stands out. */
export function openCar(ctx: Ctx, color: string, open: Door[]) {
  Object.assign(ctx, { strokeStyle: color, fillStyle: color, lineWidth: 1.6, lineCap: 'round', lineJoin: 'round' })
  ctx.beginPath()
  ctx.roundRect(-5.5, -12, 11, 24, 4)
  ctx.stroke()
  stroke(ctx, [-3.8, -4.5], [3.8, -4.5])
  stroke(ctx, [-3.8, 6.5], [3.8, 6.5])
  ctx.lineWidth = 2.6
  for (const [name, side, y] of [['door_fl', -1, -4], ['door_fr', 1, -4], ['door_rl', -1, 2], ['door_rr', 1, 2]] as const) if (open.includes(name)) stroke(ctx, [side * 6, y], [side * 12.5, y + 4.5])
  if (open.includes('hood')) fill(ctx, [-3.6, -6.5], [3.6, -6.5], [3, -14.5], [-3, -14.5])
  if (open.includes('trunk')) fill(ctx, [-3.6, 8.5], [3.6, 8.5], [3, 15], [-3, 15])
}

const DRAW: Record<Telltale, (ctx: Ctx, color: string, write: Write, open?: Door[]) => void> = {
  ready: (_, color, write) => write('READY', 0, 6, 17, color, { weight: 700 }),
  parking_brake(ctx, color, write) { brake(ctx); write('P', 0.4, 5, 14, color, { weight: 700 }) },
  brake_system(ctx) { brake(ctx); stroke(ctx, [0, -4.5], [0, 1.2]); dot(ctx, 0, 4.8, 1.4) },
  abs(ctx, color, write) { brake(ctx); write('ABS', 0, 3, 8, color, { weight: 700 }) },
  seat_belt(ctx) {
    dot(ctx, 0, -9, 3.6)
    ctx.beginPath()
    ctx.moveTo(-7, 11)
    ctx.bezierCurveTo(-8, -2, -7, -4, 0, -4)
    ctx.bezierCurveTo(7, -4, 8, -2, 7, 11)
    ctx.stroke()
    stroke(ctx, [5, -2.5], [-7, 9])
  },
  airbag(ctx) {
    dot(ctx, -4, -9, 3.2)
    ctx.lineWidth = 3.4
    stroke(ctx, [-6, -3.5], [-4, 5], [4, 5], [6, 11])
    ctx.lineWidth = 2
    ring(ctx, 6.5, -2.5, 5)
  },
  door_open(ctx, color, _write, open = []) { // from above, with those doors open that are
    openCar(ctx, color, open.length ? open : ['door_fl', 'door_fr'])
  },
  oil_pressure(ctx) { // a can with a drop
    outline(ctx, [-9, -2], [3, -2], [6, 1], [13, -4], [4, 7], [-9, 7])
    stroke(ctx, [-9, 1], [-14, -3], [-14, 1])
    stroke(ctx, [-3, -2], [-3, -6])
    stroke(ctx, [-6.5, -6], [0.5, -6])
    dot(ctx, 14, 3.6, 1.8)
  },
  coolant_hot(ctx) {
    stroke(ctx, [0, -12], [0, 1])
    for (const y of [-11, -7, -3]) stroke(ctx, [0, y], [5, y])
    dot(ctx, 0, 3, 3.6)
    wave(ctx, 10)
    stroke(ctx, [-12, 4], [-6, 4])
    stroke(ctx, [6, 4], [12, 4])
  },
  charging(ctx) {
    ctx.strokeRect(-12, -6, 24, 15)
    for (const s of [-1, 1]) ctx.fillRect(s * 7 - 2.5, -10, 5, 4)
    stroke(ctx, [-8.5, 1.5], [-3.5, 1.5])
    stroke(ctx, [3.5, 1.5], [8.5, 1.5])
    stroke(ctx, [6, -1], [6, 4])
  },
  check_engine(ctx) {
    outline(ctx, [-8, -5], [3, -5], [7, -1], [10, -1], [10, -4], [13, -4], [13, 7], [10, 7], [10, 4], [7, 9], [-4, 9], [-8, 5])
    stroke(ctx, [-3, -5], [-3, -9])
    stroke(ctx, [-7, -9], [2, -9])
    stroke(ctx, [-12.5, -4], [-12.5, 5])
    stroke(ctx, [-12.5, 0], [-8, 0])
  },
  esc(ctx) { // a car that skids
    outline(ctx, [-7, -1], [-5, -9], [5, -9], [7, -1], [7, 3], [-7, 3])
    stroke(ctx, [-7, -2], [7, -2])
    for (const x of [-6, 5]) { ctx.beginPath(); ctx.moveTo(x, 5); ctx.bezierCurveTo(x + 8, 7, x - 6, 10, x + 2, 13); ctx.stroke() }
  },
  tyre_pressure(ctx) {
    ctx.beginPath()
    ctx.moveTo(-6, 9)
    ctx.bezierCurveTo(-15, 1, -11, -8, -8, -11)
    ctx.moveTo(6, 9)
    ctx.bezierCurveTo(15, 1, 11, -8, 8, -11)
    ctx.moveTo(-8, 9)
    ctx.lineTo(8, 9)
    ctx.stroke()
    for (const x of [-6, -2, 2, 6]) stroke(ctx, [x, 9], [x, 12])
    stroke(ctx, [0, -8], [0, 0])
    dot(ctx, 0, 4.4, 1.5)
  },
  fuel_low(ctx, color) {
    ctx.beginPath()
    ctx.roundRect(-9, -11, 13, 22, 2)
    ctx.fill()
    ctx.fillStyle = DARK
    ctx.fillRect(-6, -8, 7, 6)
    ctx.strokeStyle = color
    stroke(ctx, [4, 2], [8, 2], [8, 8], [11.5, 8], [11.5, -5], [7.5, -9])
  },
  power_limited(ctx) { // a turtle, as for a car that can only drive slowly
    ctx.beginPath()
    ctx.moveTo(-10, 4)
    ctx.bezierCurveTo(-9, -11, 7, -11, 8, 4)
    ctx.closePath()
    ctx.fill()
    ctx.beginPath()
    ctx.ellipse(11.5, 0, 3.6, 2.8, -0.3, 0, 7)
    ctx.fill()
    fill(ctx, [-8, 4], [-3, 4], [-4, 9], [-8, 9])
    fill(ctx, [2, 4], [7, 4], [7, 9], [3, 9])
    stroke(ctx, [-10, 4], [-13.5, 5.5])
  },
  ev_system(ctx, color, write) { // a car with a warning in it
    outline(ctx, [-14, 6], [-14, 0], [-9, -1.5], [-5, -8], [5, -8], [9, -1.5], [14, 0], [14, 6])
    for (const x of [-8, 8]) dot(ctx, x, 7, 3)
    write('!', 0, 5, 13, color, { weight: 700 })
  },
}

export function telltale(ctx: Ctx, name: Telltale, color: string, write: Write, open: Door[] = []) {
  Object.assign(ctx, { strokeStyle: color, fillStyle: color, lineWidth: 2, lineCap: 'round', lineJoin: 'round' })
  DRAW[name](ctx, color, write, open)
}
