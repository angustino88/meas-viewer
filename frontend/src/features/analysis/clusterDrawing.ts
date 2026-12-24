import type { CarLamp } from '../../api/types'
import { type Acc, type Cluster, grouped, type Sign, steeringText, TURNING } from './cluster'
import { openCar, TELLTALE_COLORS, telltale, TELLTALE_WIDTH } from './telltales'
import type { Tone } from './functions'
import { drawSign, written } from './signs'
import { dashes } from './surroundings'

/**
 * The dashboard, laid out as the ones of real cars: the speed on the left, what the driver assistance sees in the middle
 * with the cruise control above it, and symbols that light up. It is dark in both themes, and a drawing of its own.
 */
export const CLUSTER = { width: 1000, height: 290 } // It is drawn in this size, and then made larger or smaller
type Ctx = CanvasRenderingContext2D
const [WHITE, MUTED, FAINT, DARK] = ['#f4f7fa', '#8c9aa8', '#2a343e', '#0a0e12']
const [RED, AMBER, GREEN, BLUE, CYAN] = ['#ff3b30', '#ffb020', '#2fe07a', '#3d8bff', '#46c8ff']
const TONES: Record<Tone, string> = { strong: RED, warning: AMBER, fault: AMBER, active: GREEN, quiet: FAINT }
const LAMP_COLORS: Record<CarLamp, string> = { low_beam: GREEN, high_beam: BLUE, fog_front: GREEN, fog_rear: AMBER, brake_light: RED, left: GREEN, right: GREEN }
const MIDDLE = CLUSTER.width / 2
const DIAL = { left: 146, right: CLUSTER.width - 146, y: 146, r: 124 }
const [FROM, SWEEP] = [(140 * Math.PI) / 180, (260 * Math.PI) / 180]
const ROW = { lamps: 36, info: 32 } // the height of what is below the dials, if there is any
/** Only as high as it needs to be. */
export const sizeOf = (c: Cluster, large: boolean) => (!large ? { width: CLUSTER.width, height: hasInfo(c) ? SLIM.height : SLIM.info } : { width: CLUSTER.width, height: CLUSTER.height + (c.telltales.length ? ROW.lamps : 0) + (hasInfo(c) ? ROW.info : 0) })
/** Without the road, which the picture above shows too: a third of the height, and only the lamps that are lit. */
const SLIM = { height: 126, info: 98, r: 51, left: 64, y: 61 }
const hasInfo = (c: Cluster) => !!c.clock || c.range !== undefined || c.outside !== undefined || c.odometer !== undefined
const MOST = 240 // km/h. The dial is always the same, so that the needle can be compared
const HARD = 10 // m/s²
const FAST = 8000 // rpm
const FULL = 120 // bar, about what an emergency stop on a dry road needs
const HEAT = { coolant: [50, 130], battery: [-20, 60] } as const // degC, from C to H
const WARM = 60 // degC. Below it the engine is cold
const [CHARGES, DRIVES, NOTHING] = [150, 400, 0.3] // kW, and where the scale has its 0, as in the cars of Hyundai and Kia

export function drawCluster(ctx: Ctx, c: Cluster, large: boolean, font: string) {
  const text: Write = (t, x, y, size, color, { weight = 600, align = 'center', most } = {}) => {
    Object.assign(ctx, { font: `${weight} ${size}px ${font}`, fillStyle: color, textAlign: align, textBaseline: 'alphabetic' })
    ctx.fillText(t, x, y, most)
  }
  ctx.save()
  ctx.beginPath()
  const { width, height } = sizeOf(c, large)
  ctx.roundRect(0, 0, width, height, large ? 26 : 16)
  ctx.clip()
  ctx.fillStyle = background(ctx)
  ctx.fillRect(0, 0, width, height)
  if (large) whole(ctx, c, height, text)
  else slim(ctx, c, height, text)
  ctx.restore()
}
function whole(ctx: Ctx, c: Cluster, height: number, text: Write) {
  road(ctx, c, text)
  top(ctx, c, text)
  speedDial(ctx, c, text)
  rightDial(ctx, c, text)
  symbols(ctx, c, text)
  if (c.message) box(ctx, c.message, text)
  if (c.telltales.length) warnings(ctx, c, text)
  if (hasInfo(c)) info(ctx, c, height, text)
}
function background(ctx: Ctx) {
  const back = ctx.createLinearGradient(0, 0, 0, CLUSTER.height)
  back.addColorStop(0, '#0b1016')
  back.addColorStop(1, '#05070a')
  return back
}
type Write = (text: string, x: number, y: number, size: number, color: string, how?: { weight?: number; align?: CanvasTextAlign; most?: number }) => void

const at = (ctx: Ctx, x: number, y: number, draw: () => void) => { ctx.save(); ctx.translate(x, y); draw(); ctx.restore() }
const glow = (ctx: Ctx, color: string, blur: number, draw: () => void) => { ctx.save(); ctx.shadowColor = color; ctx.shadowBlur = blur * ctx.getTransform().a; draw(); ctx.restore() }
function line(ctx: Ctx, width: number, color: string | CanvasGradient, ...points: (readonly [number, number])[]) {
  Object.assign(ctx, { lineWidth: width, strokeStyle: color, lineCap: 'round', lineJoin: 'round' })
  ctx.beginPath()
  points.forEach(([x, y]) => ctx.lineTo(x, y))
  ctx.stroke()
}
function shape(ctx: Ctx, color: string | CanvasGradient, ...points: (readonly [number, number])[]) {
  ctx.fillStyle = color
  ctx.beginPath()
  points.forEach(([x, y]) => ctx.lineTo(x, y))
  ctx.closePath()
  ctx.fill()
}
function arc(ctx: Ctx, r: number, width: number, color: string | CanvasGradient, from: number, to: number) {
  Object.assign(ctx, { lineWidth: width, strokeStyle: color, lineCap: 'butt' })
  ctx.beginPath()
  ctx.arc(0, 0, r, Math.min(from, to), Math.max(from, to))
  ctx.stroke()
}

/* ---- The two dials ---- */

function face(ctx: Ctx) {
  const { r } = DIAL
  const inner = ctx.createRadialGradient(0, 0, 0, 0, 0, r)
  inner.addColorStop(0, '#05080b')
  inner.addColorStop(0.72, '#0b1118')
  inner.addColorStop(1, '#1a242f')
  ctx.fillStyle = inner
  ctx.beginPath()
  ctx.arc(0, 0, r, 0, 7)
  ctx.fill()
  const rim = ctx.createLinearGradient(0, -r, 0, r)
  rim.addColorStop(0, '#76869a')
  rim.addColorStop(0.5, '#2b3643')
  rim.addColorStop(1, '#141b23')
  arc(ctx, r, 2.5, rim, 0, 7)
}
/** Lit from one place of the scale to another, with a needle at its end. */
function lit(ctx: Ctx, from: number, to: number, color: string) {
  if (Math.abs(to - from) > 0.004) glow(ctx, color, 14, () => arc(ctx, DIAL.r - 7, 7, color, from, to))
  ctx.save()
  ctx.rotate(to)
  const needle = ctx.createLinearGradient(58, 0, DIAL.r - 4, 0)
  needle.addColorStop(0, 'rgba(255, 255, 255, 0)')
  needle.addColorStop(0.5, WHITE)
  glow(ctx, color, 8, () => shape(ctx, needle, [58, -1], [DIAL.r - 4, -2.2], [DIAL.r - 4, 2.2], [58, 1]))
  ctx.restore()
}
function ticks(ctx: Ctx, count: number, every: number, name: (i: number) => string, write: Write, color = (_: number) => MUTED) {
  for (let i = 0; i <= count; i++) {
    const a = FROM + (i / count) * SWEEP
    const [x, y] = [Math.cos(a), Math.sin(a)]
    const large = i % every === 0
    line(ctx, large ? 2.4 : 1.2, large ? color(i) : '#46535f', [x * (DIAL.r - 14), y * (DIAL.r - 14)], [x * (DIAL.r - (large ? 25 : 20)), y * (DIAL.r - (large ? 25 : 20))])
    if (large) write(name(i), x * (DIAL.r - 39), y * (DIAL.r - 39) + 4.5, 13, color(i), { weight: 500 })
  }
}

function speedDial(ctx: Ctx, c: Cluster, text: Write) {
  const angle = (v: number) => FROM + (Math.min(v, MOST) / MOST) * SWEEP
  at(ctx, DIAL.left, DIAL.y, () => {
    face(ctx)
    ticks(ctx, 24, 2, (i) => String(i * 10), text)
    const most = Number(/^\d+/.exec(written(c.limit))?.[0] ?? 0)
    if (most && !/mph/i.test(c.limit)) arc(ctx, DIAL.r - 17, 6, RED, angle(most) - 0.018, angle(most) + 0.018)
    if (c.speed !== null) lit(ctx, FROM, angle(c.speed), BLUE)
    text(c.speed === null ? '– –' : String(Math.round(c.speed)), 0, 17, 58, WHITE, { weight: 600 })
    text('km/h', 0, 37, 15, MUTED, { weight: 500 })
    if (c.limit) at(ctx, 0, c.store ? 65 : 84, () => drawSign(ctx, 'limit', c.limit, c.store ? 18 : 21))
    if (c.store) {
      const { kind, level, low } = c.store
      small100(ctx, level === null ? null : level / 100, ['E', 'F'], low ? AMBER : kind === 'battery' ? GREEN : WHITE, text)
      beside(ctx, level === null ? '– %' : `${Math.round(level)} %`, (color) => (kind === 'fuel' ? pump(ctx, color) : battery(ctx, color)), low ? AMBER : MUTED, text)
    }
  })
}

/** The small gauge in the open part of a dial, from the left to the right. */
function small100(ctx: Ctx, part: number | null, [low, high]: [string, string], color: string, text: Write, hot = 1) {
  const [from, to, r] = [(125 * Math.PI) / 180, (55 * Math.PI) / 180, DIAL.r - 11]
  const angle = (x: number) => from + (to - from) * Math.min(Math.max(x, 0), 1)
  arc(ctx, r, 6, FAINT, from, to)
  if (hot < 1) arc(ctx, r, 6, '#7a241f', angle(hot), to)
  if (part !== null && part > 0.004) glow(ctx, color, 6, () => arc(ctx, r, 6, color, from, angle(part)))
  text(low, r * Math.cos(from) - 10, r * Math.sin(from) + 1, 12, MUTED)
  text(high, r * Math.cos(to) + 10, r * Math.sin(to) + 1, 12, MUTED)
}
/** Its number, with the symbol that says what it is. */
function beside(ctx: Ctx, value: string, symbol: (color: string) => void, color: string, text: Write) {
  at(ctx, -24, 95, () => symbol(color))
  text(value, -11, 100, 14, color === MUTED ? WHITE : color, { align: 'left' })
}
function pump(ctx: Ctx, color: string) {
  ctx.fillStyle = color
  ctx.beginPath()
  ctx.roundRect(-7, -7, 9, 14, 1.5)
  ctx.fill()
  ctx.fillStyle = DARK
  ctx.fillRect(-5, -5, 5, 4)
  line(ctx, 1.6, color, [2, 1], [5, 1], [5, 5], [7.5, 5], [7.5, -3], [4.5, -6])
}
function battery(ctx: Ctx, color: string) {
  Object.assign(ctx, { strokeStyle: color, lineWidth: 1.8 })
  ctx.strokeRect(-9, -5, 15, 10)
  ctx.fillStyle = color
  ctx.fillRect(7, -2, 2.5, 4)
  shape(ctx, color, [0, -4], [-5, 1], [-2, 1], [-3, 4], [2, -1], [-1, -1])
}
function thermometer(ctx: Ctx, color: string) {
  line(ctx, 3.4, color, [0, -7], [0, 3])
  ctx.fillStyle = color
  ctx.beginPath()
  ctx.arc(0, 4, 3.8, 0, 7)
  ctx.fill()
  for (const y of [-6, -2.5, 1]) line(ctx, 1.4, color, [3.6, y], [6.5, y])
}

/** The engine speed. An electric car has none, so it shows its power, as real ones do. Without both it is the acceleration. */
function rightDial(ctx: Ctx, c: Cluster, text: Write) {
  at(ctx, DIAL.right, DIAL.y, () => {
    face(ctx)
    if (c.dial === 'engine') engineScale(ctx, c.engine, text)
    else if (c.dial === 'power') powerScale(ctx, c.power, text)
    else accelerationScale(ctx, c.acceleration, text)
    if (c.brake) at(ctx, 0, c.dial === 'power' ? -50 : -33, () => brake(ctx, c, 15, text))
    const tight = c.dial !== 'acceleration' || !!c.heat
    const turns = c.turns != null && c.turns >= TURNING ? `${Math.round(c.turns)}°/s` : ''
    if (c.steering !== null) {
      at(ctx, tight ? -29 : 0, tight ? 51 : 64, () => {
        const r = tight ? 13 : 17
        ctx.rotate((-c.steering! * Math.PI) / 180)
        wheel(ctx, r, WHITE)
        arc(ctx, r, 4, CYAN, -Math.PI / 2 - 0.22, -Math.PI / 2 + 0.22) // the top, so that a full turn can be seen
      })
      text(steeringText(c.steering) + (turns && !tight ? ` · ${turns}` : ''), tight ? -9 : 0, tight ? 56 : 102, 14, WHITE, { weight: 500, align: tight ? 'left' : 'center' })
    }
    // An engine that runs in a hybrid is worth more than the acceleration, which can be seen from the speed.
    const more = c.dial === 'power' && c.engine !== null ? `${grouped(c.engine)} rpm` : c.dial !== 'acceleration' && c.acceleration !== null ? `${signed(c.acceleration)} m/s²` : ''
    text([turns && tight && turns, more].filter(Boolean).join(' · '), 0, 77, 13, MUTED, { weight: 500, most: 116 })
    if (!c.heat) return
    const { kind, degrees, hot } = c.heat
    const [cold, warm] = HEAT[kind]
    small100(ctx, degrees === null ? null : (degrees - cold) / (warm - cold), ['C', 'H'], hot ? RED : kind === 'coolant' && degrees !== null && degrees < WARM ? BLUE : WHITE, text, kind === 'coolant' ? (120 - cold) / (warm - cold) : 1)
    beside(ctx, degrees === null ? '– °C' : `${Math.round(degrees)} °C`, (color) => thermometer(ctx, color), hot ? RED : MUTED, text)
  })
}
/** How hard the car brakes: the bar is the pressure in the brakes, and the white mark the one from the foot of the driver. */
function brake(ctx: Ctx, c: Cluster, size: number, text: Write) {
  const known = c.pressure ?? c.foot
  const [half, up] = [size * 1.8, known == null ? 0 : -5]
  glow(ctx, RED, 8, () => text('BRAKE', 0, up, size, RED, { weight: 700 }))
  if (known == null) return
  const place = (bar: number) => -half + 2 * half * Math.min(Math.max(bar / FULL, 0), 1)
  line(ctx, 3.5, FAINT, [-half, 0], [half, 0])
  if (known >= 1) line(ctx, 3.5, RED, [-half, 0], [place(known), 0])
  if (c.pressure != null && c.foot != null && c.foot >= 1) line(ctx, 2, WHITE, [place(c.foot), -3], [place(c.foot), 3])
}
const signed = (a: number) => `${a < -0.05 ? '−' : ''}${Math.abs(a).toFixed(1)}`

function engineScale(ctx: Ctx, rpm: number | null, text: Write) {
  ticks(ctx, 16, 2, (i) => String(i / 2), text)
  if (rpm !== null) lit(ctx, FROM, FROM + (Math.min(Math.max(rpm, 0), FAST) / FAST) * SWEEP, BLUE)
  text(rpm === null ? '– –' : grouped(rpm), 0, 9, 38, WHITE)
  text('rpm', 0, 27, 14, MUTED, { weight: 500 })
  text('×1000', 0, -58, 11, MUTED, { weight: 500 })
}

/** Small powers get more room, because a car needs only 20 kW most of the time. */
const powerPart = (kw: number) => NOTHING + (kw < 0 ? -Math.sqrt(Math.min(-kw / CHARGES, 1)) * NOTHING : Math.sqrt(Math.min(kw / DRIVES, 1)) * (1 - NOTHING))
function powerScale(ctx: Ctx, power: number | null, text: Write) {
  const zero = FROM + NOTHING * SWEEP
  const angle = (kw: number) => FROM + powerPart(kw) * SWEEP
  arc(ctx, DIAL.r - 7, 7, 'rgba(47, 224, 122, 0.22)', FROM, zero - 0.02)
  arc(ctx, DIAL.r - 7, 7, 'rgba(61, 139, 255, 0.22)', zero + 0.02, FROM + SWEEP)
  for (const kw of [-150, -100, -50, -20, 0, 20, 50, 100, 150, 200, 300, 400]) {
    const [x, y] = [Math.cos(angle(kw)), Math.sin(angle(kw))]
    const large = [-150, -50, 0, 50, 100, 200, 400].includes(kw)
    const color = kw < 0 ? '#7fc7a4' : MUTED
    line(ctx, large ? 2.4 : 1.2, large ? color : '#46535f', [x * (DIAL.r - 14), y * (DIAL.r - 14)], [x * (DIAL.r - (large ? 25 : 20)), y * (DIAL.r - (large ? 25 : 20))])
    if (large) text(String(Math.abs(kw)), x * (DIAL.r - 41), y * (DIAL.r - 41) + 4.5, 13, color, { weight: 500 })
  }
  if (power !== null) lit(ctx, zero, angle(power), power < 0 ? GREEN : BLUE)
  text(power === null ? '– –' : String(Math.abs(Math.round(power))), 0, 9, 40, WHITE)
  text('kW', 0, 27, 14, MUTED, { weight: 500 })
  const charges = power !== null && power <= -0.5
  text(charges ? 'CHARGE' : 'POWER', 0, -30, 12, charges ? GREEN : MUTED, { weight: 700 })
}

/** How strongly the car gets faster or slower. */
function accelerationScale(ctx: Ctx, a: number | null, text: Write) {
  const zero = FROM + SWEEP / 2
  ticks(ctx, 20, 2, (i) => String(Math.abs(i - 10)), text, (i) => (i < 10 ? '#d98c86' : i > 10 ? '#7fc7a4' : MUTED))
  if (a !== null) lit(ctx, zero, zero + (Math.min(Math.max(a, -HARD), HARD) / HARD) * (SWEEP / 2), a < 0 ? RED : GREEN)
  text(a === null ? '–' : signed(a), 0, 9, 40, WHITE)
  text('m/s²', 0, 27, 14, MUTED, { weight: 500 })
}

/* ---- The slim one ---- */

function slim(ctx: Ctx, c: Cluster, height: number, text: Write) {
  const { r, left, y } = SLIM
  const right = CLUSTER.width - left
  const angle = (part: number) => FROM + Math.min(Math.max(part, 0), 1) * SWEEP
  /** Only a scale that is lit, because its numbers would be too small to be read. */
  const dial = (x: number, from: number, to: number | null, color: string, value: string, unit: string, below?: () => unknown) => at(ctx, x, y, () => {
    arc(ctx, r, 6, FAINT, FROM, FROM + SWEEP)
    if (to !== null && Math.abs(angle(to) - angle(from)) > 0.004) glow(ctx, color, 8, () => arc(ctx, r, 6, color, angle(from), angle(to)))
    if (from) line(ctx, 2, MUTED, [Math.cos(angle(from)) * (r - 5), Math.sin(angle(from)) * (r - 5)], [Math.cos(angle(from)) * (r + 4), Math.sin(angle(from)) * (r + 4)])
    text(value, 0, 10, value.length > 4 ? 29 : 35, WHITE, { most: 2 * r - 16 })
    text(unit, 0, 25, 12, MUTED, { weight: 500 })
    below?.()
  })
  dial(left, 0, c.speed === null ? null : c.speed / MOST, BLUE, c.speed === null ? '– –' : String(Math.round(c.speed)), 'km/h', () => c.brake && at(ctx, 0, -23, () => brake(ctx, c, 12, text)))
  if (c.dial === 'engine') dial(right, 0, c.engine === null ? null : c.engine / FAST, BLUE, c.engine === null ? '– –' : grouped(c.engine), 'rpm')
  else if (c.dial === 'power') {
    const charges = c.power !== null && c.power <= -0.5
    dial(right, NOTHING, c.power === null ? null : powerPart(c.power), charges ? GREEN : BLUE, c.power === null ? '– –' : String(Math.abs(Math.round(c.power))), 'kW', () => text(c.engine !== null ? `${grouped(c.engine)} rpm` : charges ? 'CHARGE' : 'POWER', 0, 37, 10, charges ? GREEN : MUTED, { weight: 700 }))
  } else dial(right, 0.5, c.acceleration === null ? null : 0.5 + c.acceleration / HARD / 2, (c.acceleration ?? 0) < 0 ? RED : GREEN, c.acceleration === null ? '–' : signed(c.acceleration), 'm/s²')

  // Beside the dials: what belongs to them.
  if (c.limit) at(ctx, 146, 27, () => drawSign(ctx, 'limit', c.limit, 18))
  if (c.store) {
    const { kind, level, low } = c.store
    level100(ctx, 178, 12, kind === 'fuel' ? pump : battery, level === null ? '– %' : `${Math.round(level)} %`, level === null ? null : level / 100, low ? AMBER : kind === 'battery' ? GREEN : WHITE, low ? AMBER : WHITE, text)
  }
  if (c.heat) {
    const { kind, degrees, hot } = c.heat
    const [cold, warm] = HEAT[kind]
    level100(ctx, 754, 12, thermometer, degrees === null ? '– °C' : `${Math.round(degrees)} °C`, degrees === null ? null : (degrees - cold) / (warm - cold), hot ? RED : kind === 'coolant' && degrees !== null && degrees < WARM ? BLUE : WHITE, hot ? RED : WHITE, text)
  }
  if (c.steering !== null) at(ctx, 856, 25, () => {
    ctx.rotate((-c.steering! * Math.PI) / 180)
    wheel(ctx, 13, WHITE)
    arc(ctx, 13, 4, CYAN, -Math.PI / 2 - 0.22, -Math.PI / 2 + 0.22)
  })

  // The top is the one of the large dashboard, with a bit more room.
  turnArrows(ctx, c, 226)
  if (c.gear) text(c.gear, MIDDLE - 174, 36, 30, WHITE)
  if (c.acc) at(ctx, -26, 0, () => cruise(ctx, c.acc!, c.others.some((x) => x.target), text, true))

  // Then one row: what is lit, with the message in its middle.
  const row = 73
  if (c.message) at(ctx, 0, row - 76, () => box(ctx, c.message!, text))
  const lamps = [
    ...c.lamps.filter((x) => x.on && x.name !== 'left' && x.name !== 'right').map(({ name }) => () => glow(ctx, LAMP_COLORS[name], 9, () => lampSymbol(ctx, name, LAMP_COLORS[name]))),
    ...c.telltales.filter((x) => x.on).map(({ name }) => () => { if (name === 'ready') ctx.scale(0.7, 0.7); glow(ctx, TELLTALE_COLORS[name], 9, () => telltale(ctx, name, TELLTALE_COLORS[name], text, c.open)) }),
  ]
  const signs = c.signs.filter((x) => x.tone !== 'quiet').map(({ sign, name, tone }) => () => {
    glow(ctx, TONES[tone], 9, () => at(ctx, 0, -5, () => SYMBOLS[sign](ctx, TONES[tone])))
    text(name, 0, 20, 12, TONES[tone])
  })
  const [step, first] = [36, 146]
  const places = 6 // on each side of the message
  const over = lamps.splice(places) // Right after the start all of them are lit. Then nothing is on the right.
  const draw = (all: (() => void)[], x: (i: number) => number) => all.forEach((one, i) => at(ctx, x(i), row, () => { ctx.scale(0.88, 0.88); one() }))
  draw(lamps, (i) => first + i * step)
  const others = [...signs, ...over]
  draw(others, (i) => CLUSTER.width - first - i * Math.min(step, (c.message ? 212 : 480) / others.length)) // up to the message
  if (hasInfo(c)) info(ctx, c, height, text, 24)
}
/** A number with its symbol, and a bar below it. */
function level100(ctx: Ctx, x: number, y: number, symbol: (ctx: Ctx, color: string) => void, value: string, part: number | null, bar: string, color: string, text: Write) {
  at(ctx, x + 9, y + 9, () => symbol(ctx, color === WHITE ? MUTED : color))
  text(value, x + 22, y + 14, 15, color, { align: 'left' })
  line(ctx, 4, FAINT, [x + 2, y + 25], [x + 66, y + 25])
  if (part !== null) line(ctx, 4, bar, [x + 2, y + 25], [x + 2 + 64 * Math.min(Math.max(part, 0), 1), y + 25])
}

/* ---- Below: the warning lamps, and what the car knows about its trip ---- */

function warnings(ctx: Ctx, { telltales: lamps, open }: Cluster, text: Write) {
  const all = lamps.reduce((sum, x) => sum + TELLTALE_WIDTH(x.name), 0)
  let x = MIDDLE - all / 2
  for (const { name, on } of lamps) {
    const wide = TELLTALE_WIDTH(name)
    const color = on ? TELLTALE_COLORS[name] : '#33404c'
    const draw = () => telltale(ctx, name, color, text, open)
    at(ctx, x + wide / 2, CLUSTER.height + 15, () => (on ? glow(ctx, color, 9, draw) : draw()))
    x += wide
  }
}

function info(ctx: Ctx, c: Cluster, height: number, text: Write, high = ROW.info) {
  ctx.fillStyle = 'rgba(120, 150, 180, 0.09)'
  ctx.fillRect(0, height - high, CLUSTER.width, high)
  const y = height - (high - 12) / 2
  const value = (n: number | null, unit: string) => `${n === null ? '– – –' : grouped(n)} ${unit}`
  const symbol = c.store?.kind ?? (c.dial === 'power' ? 'battery' : 'fuel')
  if (c.range !== undefined) {
    at(ctx, 44, y - 5, () => (symbol === 'fuel' ? pump : battery)(ctx, MUTED))
    text(value(c.range, 'km'), 58, y, 16, WHITE, { align: 'left' })
    text('range', 66 + ctx.measureText(value(c.range, 'km')).width, y, 13, MUTED, { align: 'left', weight: 500 })
  }
  if (c.other) {
    at(ctx, 214, y - 5, () => (c.other!.kind === 'fuel' ? pump : battery)(ctx, MUTED))
    text(c.other.level === null ? '– %' : `${Math.round(c.other.level)} %`, 228, y, 16, WHITE, { align: 'left' })
  }
  if (c.outside !== undefined) text(c.outside === null ? '– °C' : `${c.outside < -0.5 ? '−' : ''}${Math.abs(Math.round(c.outside))} °C`, c.clock ? MIDDLE - 112 : MIDDLE, y, 16, WHITE, { align: c.clock ? 'right' : 'center' })
  if (c.clock) {
    text(c.clock.date, c.outside === undefined ? MIDDLE - 5 : MIDDLE + 15, y, 16, MUTED, { align: 'right', weight: 500 })
    text(c.clock.time, c.outside === undefined ? MIDDLE + 11 : MIDDLE + 31, y, 16, WHITE, { align: 'left' })
  }
  if (c.odometer !== undefined) {
    text(value(c.odometer, 'km'), CLUSTER.width - 34, y, 16, WHITE, { align: 'right' })
    text('total', CLUSTER.width - 42 - ctx.measureText(value(c.odometer, 'km')).width, y, 13, MUTED, { align: 'right', weight: 500 })
  }
}
function wheel(ctx: Ctx, r: number, color: string) {
  arc(ctx, r, r * 0.2, color, 0, 7)
  line(ctx, r * 0.18, color, [-r * 0.9, 0], [r * 0.9, 0])
  line(ctx, r * 0.18, color, [0, 0], [0, r * 0.9])
  ctx.fillStyle = color
  ctx.beginPath()
  ctx.arc(0, 0, r * 0.3, 0, 7)
  ctx.fill()
}

/* ---- Above the road: turn signals, gear, and the cruise control ---- */

function turnArrows(ctx: Ctx, c: Cluster, away: number) {
  for (const { name, on } of c.lamps) if (name === 'left' || name === 'right') at(ctx, MIDDLE + (name === 'left' ? -away : away), 26, () => {
    if (name === 'right') ctx.scale(-1, 1)
    const arrow = () => shape(ctx, on ? GREEN : FAINT, [-16, 0], [0, -14], [0, -6.5], [15, -6.5], [15, 6.5], [0, 6.5], [0, 14])
    if (on) glow(ctx, GREEN, 14, arrow)
    else arrow()
  })
}
function top(ctx: Ctx, c: Cluster, text: Write) {
  turnArrows(ctx, c, 196)
  if (c.gear) text(c.gear, MIDDLE - 146, 36, 30, WHITE)
  if (c.acc) cruise(ctx, c.acc, c.others.some((x) => x.target), text)
  const across = ctx.createLinearGradient(MIDDLE - 210, 0, MIDDLE + 210, 0)
  for (const [part, color] of [[0, 'rgba(120, 150, 180, 0)'], [0.5, 'rgba(120, 150, 180, 0.6)'], [1, 'rgba(120, 150, 180, 0)']] as const) across.addColorStop(part, color)
  ctx.fillStyle = across
  ctx.fillRect(MIDDLE - 210, 50, 420, 1.2)
}

/** The own car, the bars of the distance with the time gap that is set, the car ahead and the set speed. Without color while it does not control the car. */
function cruise(ctx: Ctx, { state, speed, gap, tau, distance, now }: Acc, target: boolean, text: Write, wide = false) {
  const on = state === 'active'
  const color = on ? WHITE : state === 'fault' ? AMBER : state === 'off' ? '#3a4652' : MUTED
  if (on || state === 'paused') {
    const sign = on ? GREEN : MUTED
    at(ctx, MIDDLE - 108, 17, () => (on ? glow(ctx, GREEN, 8, () => gauge(ctx, sign)) : gauge(ctx, sign)))
    text('ACC', MIDDLE - 108, 42, 12, sign, { weight: 700 })
    const y = tau || (wide && target) ? 20 : 27
    at(ctx, MIDDLE - 66, y, () => sideCar(ctx, color))
    const bars = gap ?? 0
    for (let i = 0; i < bars; i++) {
      const [x, high] = [MIDDLE - 39 + i * 9, 5 + i * 1.1]
      shape(ctx, on ? CYAN : '#4d5a67', [x, y + 3 - high], [x + 6.6, y + 2.2 - high], [x + 6.6, y + 4 + i * 0.4], [x, y + 3.6 + i * 0.3])
    }
    if (target) at(ctx, MIDDLE - 39 + bars * 9 + 25, y, () => sideCar(ctx, color))
    if (wide && target && on) text(gapNow(distance, now), MIDDLE - 16 + bars * 9, 46, 15, WHITE, { align: 'left' }) // there is no road for it
    if (tau) text(tau, MIDDLE - 39 + (bars * 9 - 2) / 2, 46, 15, on ? CYAN : MUTED, { weight: 700 })
  } else {
    const waits = state === 'ready' && !!tau
    at(ctx, MIDDLE - 72, 26, () => gauge(ctx, color))
    text(`ACC ${state}`, MIDDLE - 52, waits ? 26 : 33, 19, color, { align: 'left' })
    if (waits) text(`gap ${tau}`, MIDDLE - 52, 44, 14, color, { align: 'left' })
  }
  const [value, unit] = speed.split(' ')
  const end = MIDDLE + (wide ? 222 : 142)
  if (value && state !== 'off') {
    text(unit ?? '', end, 35, 13, on ? MUTED : '#5a6773', { align: 'right', weight: 500 })
    text(value, end - 30, 36, 29, on ? GREEN : MUTED, { align: 'right' })
  }
}
const gapNow = (distance: string, now: number | null) => [distance, now !== null && `${now.toFixed(1)} s`].filter(Boolean).join(' · ')
/** Seen from the side, driving to the right. */
function sideCar(ctx: Ctx, color: string) {
  ctx.fillStyle = color
  ctx.beginPath()
  ctx.moveTo(-22, 5)
  ctx.bezierCurveTo(-23, -2, -19, -3, -15, -4)
  ctx.bezierCurveTo(-9, -11, 3, -11, 9, -4)
  ctx.bezierCurveTo(17, -3, 22, -1, 22, 5)
  ctx.closePath()
  ctx.fill()
  for (const x of [-12.5, 12.5]) {
    ctx.beginPath()
    ctx.arc(x, 5, 5.4, 0, 7)
    ctx.fillStyle = DARK
    ctx.fill()
    ctx.beginPath()
    ctx.arc(x, 5, 3.6, 0, 7)
    ctx.fillStyle = color
    ctx.fill()
  }
}
/** The usual symbol of a cruise control: a speedometer with an arrow. */
function gauge(ctx: Ctx, color: string) {
  at(ctx, 0, 2, () => arc(ctx, 11, 2.4, color, (150 * Math.PI) / 180, (390 * Math.PI) / 180))
  line(ctx, 2.4, color, [0, 2], [5, -4])
  shape(ctx, color, [14, -9], [7, -8], [12, -3])
}

/* ---- The road from behind, as the driver assistance shows it ---- */

const HORIZON = 72
const ROAD = 214 // half of the width of the picture of the road
/** Far away everything is closer than it is, so that a car at 80 m can still be seen. */
function place(x: number, y: number, up = 0): [number, number, number] {
  const depth = 9 + (x > 0 ? x / (1 + x / 45) : x * 0.15) // what is beside the car stays in the picture
  const m = 400 / depth
  return [MIDDLE - y * m, HORIZON + (4 - up) * m, m]
}

function road(ctx: Ctx, c: Cluster, text: Write) {
  ctx.save()
  ctx.beginPath()
  ctx.rect(MIDDLE - ROAD, 51, 2 * ROAD, CLUSTER.height - 51)
  ctx.clip()
  const ground = ctx.createRadialGradient(MIDDLE, 240, 10, MIDDLE, 240, 230)
  ground.addColorStop(0, '#22303d')
  ground.addColorStop(1, 'rgba(10, 15, 20, 0)')
  ctx.fillStyle = ground
  ctx.fillRect(0, HORIZON + 22, CLUSTER.width, CLUSTER.height)
  const lights = c.lamps.filter((x) => x.on).map((x) => x.name)
  if (lights.includes('low_beam') || lights.includes('high_beam')) {
    const reach = lights.includes('high_beam') ? 60 : 28
    const [near, far] = [place(4, 0)[1], place(reach, 0)[1]]
    const beam = ctx.createLinearGradient(0, near, 0, far)
    beam.addColorStop(0, 'rgba(255, 236, 180, 0.13)')
    beam.addColorStop(1, 'rgba(255, 236, 180, 0)')
    shape(ctx, beam, ...([[4, 0.9], [reach, 4.5], [reach, -4.5], [4, -0.9]] as const).map(([x, y]) => { const [a, b] = place(x, y); return [a, b] as const }))
  }

  // The lines of the camera, or a lane in the usual width.
  const lines: Cluster['lines'] = c.lines.some((x) => x.own) ? c.lines : [1.8, -1.8].map((y) => ({ points: [{ x: 3, y }, { x: 90, y }], dashed: false, own: y > 0 ? 'left' : 'right' }))
  for (const { points, dashed, own } of lines) {
    const warned = own && c.alerts.find((x) => x.where === `line_${own}`)
    const color = warned ? (warned.strong ? RED : AMBER) : own && c.keepsLane ? GREEN : own ? '#dfe7ee' : '#7b8996'
    const start = points[0]!
    const whole = [...(own ? [-14, -6, 0, 3].filter((x) => x < start.x).map((x) => ({ x, y: start.y })) : []), ...points].filter((p) => p.x < 60)
    const draw = (part: { x: number; y: number }[]) => {
      const half = (own ? 0.1 : 0.06) * (warned ? 1.7 : 1)
      const edge = (side: number) => part.map((p) => { const [a, b] = place(p.x, p.y + side * half); return [a, b] as const })
      shape(ctx, color, ...edge(1), ...edge(-1).reverse())
    }
    ctx.globalAlpha = own ? 0.95 : 0.5
    // The dashes of the own lane are drawn as one line: here they only say where the lane is.
    if (warned || (own && c.keepsLane)) glow(ctx, color, 12, () => draw(whole))
    else if (dashed && !own) dashes(points, c.way).forEach(draw)
    else draw(whole)
    ctx.globalAlpha = 1
  }

  const target = c.others.find((x) => x.target)
  let farther: [number, number] | null = null // where the distance is written
  if (target && c.acc?.state === 'active') { // where it keeps the distance
    const [a, b] = [place(target.x - 0.6, target.y + 1.35), place(target.x - 0.6, target.y - 1.35)]
    glow(ctx, CYAN, 8, () => line(ctx, 3, CYAN, [a[0], a[1]], [b[0], b[1]]))
    farther = [b[0] + 8, b[1] + 5]
  }
  const [ahead, behind] = [c.others.filter((x) => x.x >= -0.9), c.others.filter((x) => x.x < -0.9)]
  for (const o of ahead) other(ctx, o)
  if (farther && c.acc?.distance) glow(ctx, '#000000', 5, () => text(gapNow(c.acc!.distance, c.acc!.now), ...farther!, 14, CYAN, { align: 'left' }))
  waves(ctx, c)
  const [x, y, m] = place(-0.9, 0)
  at(ctx, x, y, () => rearOf(ctx, 1.85 * m, { body: ['#ffffff', '#aeb9c4', '#5d6873'], brake: !!c.brake, reverse: c.gear === 'R', left: lights.includes('left'), right: lights.includes('right'), tail: lights.length > 0 }))
  for (const o of behind) other(ctx, o)
  ctx.restore()
  // The road goes under the message and the dials softly.
  const fade = ctx.createLinearGradient(0, 51, 0, HORIZON + 30)
  fade.addColorStop(0, '#0a0f14')
  fade.addColorStop(1, 'rgba(10, 15, 20, 0)')
  ctx.fillStyle = fade
  ctx.fillRect(MIDDLE - ROAD, 51, 2 * ROAD, HORIZON - 21)
  // At its sides it gets lost in the background.
  ctx.fillStyle = background(ctx)
  for (let i = 0; i < 26; i++) {
    ctx.globalAlpha = Math.min(1, 1.15 * (1 - i / 26))
    for (const x of [MIDDLE - ROAD + i * 3, MIDDLE + ROAD - (i + 1) * 3]) ctx.fillRect(x, 51, 3, CLUSTER.height)
  }
  ctx.globalAlpha = 1
}

/** In front of the car, behind it, or beside it, for what a function warns of. */
function waves(ctx: Ctx, { alerts }: Cluster) {
  for (const { where, strong } of alerts) {
    const color = strong ? RED : AMBER
    if (where === 'front' || where === 'rear') {
      const [x, way] = where === 'front' ? [4.4, 1] : [-1.6, -1]
      for (let i = 0; i < 3; i++) {
        const bow = Array.from({ length: 13 }, (_, k) => { const a = ((k - 6) / 6) * 0.95; const r = 2 + i * 0.35; const [px, py] = place(x + way * (i * 1.5 - 1 + Math.cos(a) * 1.4), Math.sin(a) * r); return [px, py] as const })
        ctx.globalAlpha = 1 - i * 0.28
        glow(ctx, color, 14, () => line(ctx, 7 - i * 1.6, color, ...bow))
      }
    } else if (where === 'left' || where === 'right') { // the blind spot
      const s = where === 'left' ? 1 : -1
      for (let i = 0; i < 3; i++) {
        const bow = Array.from({ length: 9 }, (_, k) => { const a = ((k - 4) / 4) * 0.75; const r = 0.7 + i * 0.55; const [px, py] = place(0.2 + Math.sin(a) * r * 1.6, s * (0.8 + Math.cos(a) * r)); return [px, py] as const })
        ctx.globalAlpha = 1 - i * 0.28
        glow(ctx, color, 12, () => line(ctx, 5, color, ...bow))
      }
    } else if (where.startsWith('rear_')) { // somebody crosses behind: arrows to the car
      const s = where === 'rear_left' ? 1 : -1
      for (let i = 0; i < 3; i++) {
        const [px, py] = place(-1.8, s * (1.75 + i * 0.6))
        ctx.globalAlpha = 0.45 + i * 0.27
        glow(ctx, color, 12, () => line(ctx, 6, color, [px - s * 8, py - 13], [px + s * 5, py], [px - s * 8, py + 13]))
      }
    }
    ctx.globalAlpha = 1
  }
}

function other(ctx: Ctx, o: Cluster['others'][number]) {
  const [x, y, m] = place(o.x, o.y)
  ctx.save()
  ctx.translate(x, y)
  ctx.globalAlpha = o.pale ? 0.35 : 1
  const w = o.width * m
  if (o.kind === 'car') rearOf(ctx, Math.max(w, 9), { body: o.target ? ['#e8f6ff', '#8fb9d3', '#41617a'] : ['#b9c4ce', '#76838f', '#3c4751'], front: o.oncoming, tail: true })
  else if (o.kind === 'person') {
    const h = Math.max(o.height * m, 9)
    line(ctx, h * 0.2, '#d5dee6', [0, -h * 0.7], [0, -h * 0.42])
    line(ctx, h * 0.1, '#d5dee6', [-h * 0.1, 0], [0, -h * 0.42], [h * 0.1, 0])
    ctx.fillStyle = '#d5dee6'
    ctx.beginPath()
    ctx.arc(0, -h * 0.9, h * 0.1, 0, 7)
    ctx.fill()
  } else if (o.kind === 'bike') {
    const h = Math.max(1.75 * m, 9)
    line(ctx, h * 0.07, '#5b6772', [0, 0], [0, -h * 0.38])
    line(ctx, h * 0.24, '#c9d3dc', [0, -h * 0.72], [0, -h * 0.45])
    line(ctx, h * 0.06, '#c9d3dc', [-h * 0.2, -h * 0.55], [h * 0.2, -h * 0.55])
    ctx.fillStyle = '#c9d3dc'
    ctx.beginPath()
    ctx.arc(0, -h * 0.92, h * 0.1, 0, 7)
    ctx.fill()
  } else {
    const h = Math.max((o.kind === 'truck' ? Math.max(o.height, 3) : o.height) * m, 7)
    const side = ctx.createLinearGradient(0, -h, 0, 0)
    side.addColorStop(0, '#c5cfd8')
    side.addColorStop(1, '#56626d')
    ctx.fillStyle = side
    ctx.beginPath()
    ctx.roundRect(-w / 2, -h, w, h * 0.92, Math.min(w, h) * 0.08)
    ctx.fill()
    if (o.kind === 'truck') {
      line(ctx, Math.max(w * 0.012, 0.5), '#6d7984', [0, -h * 0.94], [0, -h * 0.2])
      ctx.fillStyle = o.oncoming ? '#fff6d8' : '#c22a22'
      for (const s of [-1, 1]) ctx.fillRect(s * w * 0.4 - w * 0.06, -h * 0.17, w * 0.12, h * 0.05)
    }
  }
  ctx.restore()
}

/** A car from behind, or from the front, standing at 0 with this width. */
function rearOf(ctx: Ctx, w: number, { body, brake, reverse, left, right, tail, front }: { body: [string, string, string]; brake?: boolean; reverse?: boolean; left?: boolean; right?: boolean; tail?: boolean; front?: boolean }) {
  ctx.save()
  ctx.scale(w / 100, w / 100) // the car is 100 wide and about 78 high
  const shadow = ctx.createRadialGradient(0, 0, 8, 0, 0, 62)
  shadow.addColorStop(0, 'rgba(0, 0, 0, 0.85)')
  shadow.addColorStop(1, 'rgba(0, 0, 0, 0)')
  ctx.save()
  ctx.scale(1, 0.2)
  ctx.fillStyle = shadow
  ctx.fillRect(-62, -62, 124, 124)
  ctx.restore()
  ctx.fillStyle = '#07090b'
  for (const s of [-1, 1]) { ctx.beginPath(); ctx.roundRect(s * 38 - 8, -17, 16, 18, 4); ctx.fill() }
  const paint = ctx.createLinearGradient(0, -78, 0, -6)
  paint.addColorStop(0, body[0])
  paint.addColorStop(0.55, body[1])
  paint.addColorStop(1, body[2])
  // The roof
  ctx.fillStyle = paint
  ctx.beginPath()
  ctx.moveTo(-41, -46)
  ctx.bezierCurveTo(-34, -62, -29, -76, -21, -77)
  ctx.bezierCurveTo(-8, -80, 8, -80, 21, -77)
  ctx.bezierCurveTo(29, -76, 34, -62, 41, -46)
  ctx.closePath()
  ctx.fill()
  // The window
  const glass = ctx.createLinearGradient(0, -73, 0, -47)
  glass.addColorStop(0, '#11171d')
  glass.addColorStop(1, '#3a4753')
  ctx.fillStyle = glass
  ctx.beginPath()
  ctx.moveTo(-34, -47)
  ctx.bezierCurveTo(-29, -60, -25, -71, -19, -72)
  ctx.bezierCurveTo(-7, -74, 7, -74, 19, -72)
  ctx.bezierCurveTo(25, -71, 29, -60, 34, -47)
  ctx.closePath()
  ctx.fill()
  // The body, with its mirrors
  ctx.fillStyle = paint
  ctx.beginPath()
  ctx.moveTo(-42, -48)
  ctx.bezierCurveTo(-49, -44, -50, -36, -50, -28)
  ctx.lineTo(-48, -10)
  ctx.quadraticCurveTo(-46, -5, -40, -5)
  ctx.lineTo(40, -5)
  ctx.quadraticCurveTo(46, -5, 48, -10)
  ctx.lineTo(50, -28)
  ctx.bezierCurveTo(50, -36, 49, -44, 42, -48)
  ctx.closePath()
  ctx.fill()
  for (const s of [-1, 1]) { ctx.beginPath(); ctx.ellipse(s * 49, -51, 6, 3.6, s * 0.2, 0, 7); ctx.fill() }
  // The bumper and the plate
  ctx.fillStyle = '#161c22'
  ctx.beginPath()
  ctx.roundRect(-36, -14, 72, 8, 3)
  ctx.fill()
  ctx.fillStyle = 'rgba(255, 255, 255, 0.75)'
  ctx.beginPath()
  ctx.roundRect(-13, -26, 26, 7, 1.5)
  ctx.fill()
  // The lamps
  const lamp = (color: string, blur: number, draw: () => void) => { ctx.fillStyle = color; if (blur) glow(ctx, color, blur, () => { draw(); draw() }); else draw() }
  const pair = (from: number, to: number, high: number, y: number) => { for (const s of [-1, 1]) { ctx.beginPath(); ctx.roundRect(Math.min(s * from, s * to), y, Math.abs(to - from), high, high / 2.5); ctx.fill() } }
  if (front) lamp('#fff6d8', 5, () => pair(29, 46, 7, -40))
  else {
    lamp(brake ? '#ff2a1f' : tail ? '#c4211a' : '#6e1a17', brake ? 13 : 0, () => { pair(25, 48, 8, -41); ctx.beginPath(); ctx.roundRect(-26, -38.5, 52, 3, 1.5); ctx.fill() })
    if (brake) lamp('#ff2a1f', 9, () => { ctx.beginPath(); ctx.roundRect(-10, -76.5, 20, 2.6, 1.3); ctx.fill() })
    if (reverse) lamp('#ffffff', 6, () => pair(26, 34, 4, -31))
  }
  for (const [on, s] of [[left, -1], [right, 1]] as const) if (on) lamp('#ffa51e', 14, () => { ctx.beginPath(); ctx.roundRect(s * 43 - 6, -42, 12, 10, 3); ctx.fill() })
  ctx.restore()
}

/* ---- The symbols that light up ---- */

function symbols(ctx: Ctx, c: Cluster, text: Write) {
  const lamps = c.lamps.filter(({ name }) => name !== 'left' && name !== 'right')
  lamps.forEach(({ name, on }, i) => at(ctx, MIDDLE - 196, 262 - (lamps.length - 1 - i) * 34, () => {
    const color = on ? LAMP_COLORS[name] : FAINT
    if (on) glow(ctx, color, 9, () => lampSymbol(ctx, name, color))
    else lampSymbol(ctx, name, color)
  }))
  c.signs.forEach(({ sign, name, tone }, i) => at(ctx, MIDDLE + 193, 252 - (c.signs.length - 1 - i) * 42, () => {
    const color = TONES[tone]
    if (tone === 'quiet') SYMBOLS[sign](ctx, color)
    else glow(ctx, color, 9, () => SYMBOLS[sign](ctx, color))
    text(name, 0, 25, 11, tone === 'quiet' ? '#4d5a67' : color)
  }))
}

function lampSymbol(ctx: Ctx, name: CarLamp, color: string) {
  if (name === 'fog_rear') ctx.scale(-1, 1) // the light of the rear lamp goes to the other side
  Object.assign(ctx, { strokeStyle: color, lineWidth: 2.2 })
  ctx.beginPath()
  ctx.moveTo(2, -9)
  ctx.bezierCurveTo(18, -9, 18, 9, 2, 9)
  ctx.quadraticCurveTo(-1.5, 0, 2, -9)
  ctx.stroke()
  const falls = name === 'high_beam' ? 0 : 3.5
  for (const y of name.startsWith('fog') ? [-6, 0, 6] : [-7, -2.4, 2.4, 7]) line(ctx, 2.2, color, [-4, y], [-16, y + falls])
  if (name.startsWith('fog')) { ctx.beginPath(); ctx.moveTo(-10, -10); ctx.bezierCurveTo(-5, -5, -15, 2, -10, 12); ctx.stroke() }
}

/** A small car from behind, as in the usual symbols. */
function small(ctx: Ctx, color: string, x = 0, y = 0) {
  Object.assign(ctx, { strokeStyle: color, lineWidth: 2, lineJoin: 'round' })
  ctx.beginPath()
  ctx.moveTo(x - 9, y + 6)
  ctx.lineTo(x - 9, y - 1)
  ctx.lineTo(x - 6, y - 7)
  ctx.lineTo(x + 6, y - 7)
  ctx.lineTo(x + 9, y - 1)
  ctx.lineTo(x + 9, y + 6)
  ctx.closePath()
  ctx.stroke()
  line(ctx, 2, color, [x - 9, y - 1], [x + 9, y - 1])
  for (const s of [-6.5, 6.5]) line(ctx, 3, color, [x + s, y + 8], [x + s, y + 9])
}
const SYMBOLS: Record<Sign, (ctx: Ctx, color: string) => void> = {
  collision(ctx, color) { // two cars that touch
    at(ctx, -9, 1, () => { ctx.scale(0.62, 0.72); sideCar(ctx, color) })
    for (const [x, y, x1, y1] of [[8, -8, 6, -2], [15, -8, 13, -3], [21, -3, 16, 0], [21, 4, 16, 3], [14, 9, 12, 5]] as const) line(ctx, 2.4, color, [x, y], [x1, y1])
  },
  lane(ctx, color) {
    ctx.save()
    ctx.scale(0.82, 0.82)
    small(ctx, color)
    ctx.restore()
    for (const s of [-1, 1]) line(ctx, 2.4, color, [s * 19, 11], [s * 13, -11])
  },
  side(ctx, color) {
    ctx.save()
    ctx.scale(0.8, 0.8)
    small(ctx, color)
    ctx.restore()
    for (const s of [-1, 1]) for (const r of [12, 17]) { ctx.lineWidth = 2.2; ctx.strokeStyle = color; ctx.beginPath(); ctx.arc(0, 2, r, s > 0 ? -0.55 : Math.PI - 0.55, s > 0 ? 0.55 : Math.PI + 0.55); ctx.stroke() }
  },
  rear(ctx, color) {
    ctx.save()
    ctx.scale(0.72, 0.72)
    small(ctx, color, 0, -6)
    ctx.restore()
    for (const s of [-1, 1]) { line(ctx, 2.2, color, [s * 20, 8], [s * 8, 8]); line(ctx, 2.2, color, [s * 12, 4], [s * 8, 8], [s * 12, 12]) }
  },
  steer: (ctx, color) => wheel(ctx, 11, color),
  park(ctx, color) {
    ctx.save()
    ctx.scale(0.72, 0.72)
    small(ctx, color, 0, -5)
    ctx.restore()
    for (const r of [13, 18]) { ctx.lineWidth = 2.2; ctx.strokeStyle = color; ctx.beginPath(); ctx.arc(0, -5, r, Math.PI / 2 - 0.7, Math.PI / 2 + 0.7); ctx.stroke() }
  },
}

/** Large enough to be read at once. */
function box(ctx: Ctx, { text: message, strong, open }: NonNullable<Cluster['message']>, text: Write) {
  const color = strong ? RED : AMBER
  const width = 262
  ctx.beginPath()
  ctx.roundRect(MIDDLE - width / 2, 58, width, 36, 9)
  ctx.fillStyle = strong ? 'rgba(72, 6, 4, 0.94)' : 'rgba(56, 36, 2, 0.94)'
  ctx.fill()
  Object.assign(ctx, { strokeStyle: color, lineWidth: 1.8 })
  glow(ctx, color, 10, () => ctx.stroke())
  const x = MIDDLE - width / 2 + 24
  if (open?.length) at(ctx, x + 1, 76, () => openCar(ctx, WHITE, open)) // which one it is
  else {
    line(ctx, 2.4, color, [x, 67], [x + 10.5, 84.5], [x - 10.5, 84.5], [x, 67])
    line(ctx, 2.4, color, [x, 73.5], [x, 78])
    line(ctx, 2.4, color, [x, 81.4], [x, 81.5])
  }
  text(message, MIDDLE + (open?.length ? 18 : 14), 83, 20, WHITE, { most: width - (open?.length ? 66 : 58) })
}
