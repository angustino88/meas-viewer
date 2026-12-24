import type { CarLamp, VehicleData } from '../../api/types'
import { chipText, type Does, happens, type Tone } from './functions'
import type { Limit } from './roadside'
import { drawSign, written } from './signs'
import type { Pose } from './vehicle'
import { FUNCTIONS, type FunctionName } from './vehicleInputs'

/** The instruments of the car at one moment. null and '' are not known, and what no signal tells is not there. */
export interface Cluster {
  speed: number | null // km/h, always positive
  limit: string
  gear: string
  steering: number | null // degrees, to the left
  brake: boolean | null
  lamps: { name: CarLamp; on: boolean }[]
  functions: { name: string; tone: Tone }[]
  message: { text: string; tone: Tone } | null // the most important thing that a function does now
}

const GEARS: [string, RegExp][] = [
  ['R', /\b(r\d?|reverse|rev|rear|backwards?|rueckwaerts\w*|rückwärts\w*)\b/], ['N', /\b(n|neutral|leerlauf)\b/], ['P', /\b(p|park|parking|parksperre)\b/], ['D', /\b(d|drive|forward|vorwaerts\w*|vorwärts\w*)\b/],
]
/** As short as on a real dashboard. The text is that of the number, or the number itself. */
export function gearOf(text: string, backwards: boolean): string {
  if (backwards) return 'R'
  const t = text.trim()
  if (/^(d|m|s)?\d{1,2}$/i.test(t)) return t.toUpperCase()
  const words = t.replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[_\W]+/g, ' ').toLowerCase()
  if (/\b(invalid|sna|error|fault|not|no|between)\b/.test(words)) return ''
  const found = GEARS.filter(([, known]) => known.test(words))
  if (found.length) return found.length === 1 ? found[0]![0] : ''
  const number = /\b(\d{1,2})\b/.exec(words)
  return number ? number[1]! : t.length < 3 ? t.toUpperCase() : ''
}

const LAMP_ORDER: CarLamp[] = ['low_beam', 'high_beam', 'fog_front', 'fog_rear', 'left', 'right']
const URGENT: Tone[] = ['strong', 'warning', 'fault', 'active']

export function clusterOf({ data, pose, ratio, gear, limits, functions, known }: {
  data: VehicleData; pose: Pose | null; ratio: number; gear: string; limits: Limit[]; functions: Does[]; known: FunctionName[]
}): Cluster {
  const now = happens(functions)
  const first = now.find((x) => x.status === 'Brakes') ?? URGENT.map((tone) => now.find((x) => x.tone === tone)).find(Boolean)
  return {
    speed: pose?.speed == null ? null : Math.abs(pose.speed) * 3.6,
    limit: limits[0]?.text ?? '',
    gear: pose ? gearOf(gear, pose.backwards) : '',
    steering: pose && data.wheel?.[pose.index] != null ? (pose.wheel * ratio * 180) / Math.PI : null,
    brake: pose && data.braking ? pose.braking : null,
    lamps: LAMP_ORDER.filter((x) => data.lamps[x]).map((name) => ({ name, on: pose?.lamps.includes(name) ?? false })),
    functions: known.map((key) => ({ name: FUNCTIONS[key].short, tone: functions.find((x) => x.key === key)?.tone ?? 'quiet' })),
    message: first ? { text: chipText(first), tone: first.tone } : null,
  }
}

const LAMP_NAMES: Record<CarLamp, string> = { low_beam: 'low beam', high_beam: 'high beam', fog_front: 'front fog light', fog_rear: 'rear fog light', left: 'left turn signal', right: 'right turn signal' }
/** The same for those who cannot see the drawing. */
export const clusterText = ({ speed, limit, gear, steering, brake, lamps, message }: Cluster) => ['Dashboard', speed === null ? 'speed not known' : `${Math.round(speed)} km/h`, limit && `speed limit ${limit}`, gear && `gear ${gear}`,
  steering !== null && `steering wheel ${steeringText(steering)}`, brake && 'brake pressed', ...lamps.filter((x) => x.on).map((x) => LAMP_NAMES[x.name]), message?.text].filter(Boolean).join(', ')
export function steeringText(degrees: number): string {
  const n = Math.round(Math.abs(degrees))
  return n ? `${n}° ${degrees > 0 ? 'left' : 'right'}` : '0°'
}

/** Drawn in this size, and then made larger or smaller. */
export const CLUSTER = { width: 760, height: 156 }
/** Dark in both themes, with the colors that lamps have in a real car. */
const [BACK, FACE, FAINT, MUTED, WHITE] = ['#10151a', '#1b232b', '#46525e', '#97a5b2', '#f3f6f8']
const [RED, AMBER, GREEN, BLUE] = ['#ff4438', '#ffb224', '#35d07f', '#5aa2ff']
const TONES: Record<Tone, string> = { strong: RED, warning: AMBER, fault: AMBER, active: GREEN, quiet: FAINT }
const LAMP_COLORS: Record<CarLamp, string> = { low_beam: GREEN, high_beam: BLUE, fog_front: GREEN, fog_rear: AMBER, left: GREEN, right: GREEN }
const MOST = 240 // km/h on the dial. It is always the same, so that the needle can be compared
const [FROM, SWEEP] = [(150 * Math.PI) / 180, (240 * Math.PI) / 180]
const onDial = (speed: number) => FROM + (Math.min(speed, MOST) / MOST) * SWEEP

export function drawCluster(ctx: CanvasRenderingContext2D, c: Cluster, font: string) {
  const text = (t: string, x: number, y: number, size: number, color: string, weight = 600, most?: number) => {
    Object.assign(ctx, { font: `${weight} ${size}px ${font}`, fillStyle: color, textAlign: 'center', textBaseline: 'alphabetic' })
    ctx.fillText(t, x, y, most)
  }
  const line = (width: number, color: string, ...points: [number, number][]) => {
    Object.assign(ctx, { lineWidth: width, strokeStyle: color, lineCap: 'round', lineJoin: 'round' })
    ctx.beginPath()
    points.forEach(([x, y]) => ctx.lineTo(x, y))
    ctx.stroke()
  }
  const at = (x: number, y: number, draw: () => void) => { ctx.save(); ctx.translate(x, y); draw(); ctx.restore() }
  ctx.fillStyle = BACK
  ctx.beginPath()
  ctx.roundRect(0, 0, CLUSTER.width, CLUSTER.height, 12)
  ctx.fill()

  at(100, 82, () => { // speed
    const arc = (radius: number, width: number, color: string, from: number, to: number) => { Object.assign(ctx, { lineWidth: width, strokeStyle: color, lineCap: 'butt' }); ctx.beginPath(); ctx.arc(0, 0, radius, from, to); ctx.stroke() }
    arc(62, 7, FACE, FROM, FROM + SWEEP)
    if (c.speed !== null) arc(62, 7, WHITE, FROM, onDial(c.speed))
    for (let v = 0; v <= MOST; v += 20) {
      const [x, y] = [Math.cos(onDial(v)), Math.sin(onDial(v))]
      line(v % 40 ? 1 : 2, v % 40 ? FAINT : MUTED, [x * 54, y * 54], [x * 50, y * 50])
      if (!(v % 80)) text(String(v), x * 41, y * 41 + 4, 10, MUTED, 500)
    }
    const most = /^\d+/.exec(written(c.limit))?.[0]
    if (most && !/mph/i.test(c.limit)) arc(68.5, 4, RED, onDial(Number(most)) - 0.025, onDial(Number(most)) + 0.025)
    text(c.speed === null ? '–' : String(Math.round(c.speed)), 0, 13, 34, WHITE, 700)
    text('km/h', 0, 27, 11, MUTED, 500)
    if (c.limit) at(0, 51, () => drawSign(ctx, 'limit', c.limit, 15))
  })

  for (const { name, on } of c.lamps) if (name === 'left' || name === 'right') at(name === 'left' ? 222 : 538, 26, () => {
    if (name === 'right') ctx.scale(-1, 1)
    ctx.fillStyle = on ? LAMP_COLORS[name] : FACE
    ctx.beginPath()
    for (const [x, y] of [[-15, 0], [0, -13], [0, -6], [14, -6], [14, 6], [0, 6], [0, 13]] as const) ctx.lineTo(x, y)
    ctx.fill()
  })
  const lamps = c.lamps.filter(({ name }) => name !== 'left' && name !== 'right')
  lamps.forEach(({ name, on }, i) => at(380 + (i - (lamps.length - 1) / 2) * 50, 26, () => {
    const color = on ? LAMP_COLORS[name] : FAINT
    if (name === 'fog_rear') ctx.scale(-1, 1) // as in a car: the light of the rear lamp goes to the right
    Object.assign(ctx, { fillStyle: color, strokeStyle: color, lineWidth: 2 })
    ctx.beginPath()
    ctx.ellipse(1, 0, 11, 8.5, 0, -Math.PI / 2, Math.PI / 2)
    ctx.closePath()
    ctx.fill()
    const falls = name === 'high_beam' ? 0 : 3.5
    for (const y of [-6, -2, 2, 6]) line(1.8, color, [-4, y], [-15, y + falls])
    if (name.startsWith('fog')) line(1.8, color, [-10, -9], [-7.5, -3], [-11, 3], [-8.5, 11])
  }))

  if (c.gear) text(c.gear, 232, 86, 38, WHITE, 700, 60)
  if (c.brake !== null) pill('BRAKE', 528, 73, 58, c.brake ? RED : FAINT, c.brake)
  if (c.message) text(c.message.text, 380, 80, 21, TONES[c.message.tone], 700, 230)

  const rows = Math.ceil(c.functions.length / 7)
  const long = Math.ceil(c.functions.length / rows)
  c.functions.forEach(({ name, tone }, i) => {
    const row = Math.floor(i / long)
    const here = Math.min(long, c.functions.length - row * long)
    pill(name, 380 + ((i % long) - (here - 1) / 2) * 54, (rows > 1 ? 111 : 123) + row * 25, 49, TONES[tone], tone !== 'quiet')
  })
  function pill(name: string, x: number, y: number, width: number, color: string, on: boolean) {
    ctx.beginPath()
    ctx.roundRect(x - width / 2, y - 10, width, 20, 5)
    ctx.fillStyle = on ? color : FACE
    ctx.fill()
    text(name, x, y + 4.5, 13, on ? BACK : MUTED, on ? 700 : 500, width - 6)
  }

  if (c.steering !== null) {
    const { steering } = c
    at(660, 70, () => {
      ctx.rotate((-steering * Math.PI) / 180)
      Object.assign(ctx, { lineWidth: 8, strokeStyle: MUTED })
      ctx.beginPath()
      ctx.arc(0, 0, 46, 0, 7)
      ctx.stroke()
      line(7, MUTED, [-43, 0], [43, 0])
      line(7, MUTED, [0, 0], [0, 43])
      ctx.fillStyle = MUTED
      ctx.beginPath()
      ctx.roundRect(-15, -11, 30, 24, 7)
      ctx.fill()
      ctx.beginPath()
      ctx.arc(0, 0, 46, -Math.PI / 2 - 0.1, -Math.PI / 2 + 0.1) // the top, so that a full turn can be seen
      Object.assign(ctx, { lineWidth: 8, strokeStyle: WHITE, lineCap: 'butt' })
      ctx.stroke()
    })
    text(steeringText(steering), 660, 143, 14, WHITE)
  }
}
