import type { Lamp, Light, SignKind } from './roadside'

/**
 * Traffic signs and lights have the colors that they have on the road, because without them nobody would recognize them.
 * Everything else stays neutral, and red elsewhere is only for the brake lamps.
 */
const [RED, INK, WHITE, GRAY, BLUE, YELLOW] = ['#c4161c', '#15181b', '#ffffff', '#6b747c', '#0b5fae', '#ffc400']
export const LAMPS: Record<Lamp, string> = { red: '#f0322b', yellow: '#ffc21a', green: '#1fc46a' }
const DARK = '#22272c'
const ORDER: Lamp[] = ['red', 'yellow', 'green'] // from above

const polygon = (ctx: CanvasRenderingContext2D, corners: number, r: number, turned: number) => {
  ctx.beginPath()
  for (let i = 0; i < corners; i++) { const a = turned + (i / corners) * 2 * Math.PI; ctx.lineTo(r * Math.cos(a), r * Math.sin(a)) }
  ctx.closePath()
}
/** Only the number and the unit of a mile, because that is what fits on a sign. */
export const written = (label: string) => label.replace(/\s*km\/h$/i, '').slice(0, 8)

/** A sign around 0, with this radius. */
export function drawSign(ctx: CanvasRenderingContext2D, kind: SignKind, label: string, r: number) {
  const fill = (color: string) => { ctx.fillStyle = color; ctx.fill() }
  const round = (color: string, radius: number) => { ctx.beginPath(); ctx.arc(0, 0, radius, 0, 7); fill(color) }
  const text = (t: string, color: string, size: number, down = 0) => {
    ctx.fillStyle = color
    ctx.textAlign = 'center'
    ctx.textBaseline = 'alphabetic'
    ctx.font = `700 ${size}px "Arial Narrow", Arial, sans-serif`
    ctx.fillText(t, 0, size * 0.36 + down, r * 1.35)
  }
  const mark = written(label)
  const size = r * (mark.length < 3 ? 1.12 : mark.length < 4 ? 0.88 : 0.5)
  ctx.save()
  ctx.lineJoin = 'round'
  if (kind === 'limit' || kind === 'ban' || kind === 'no_entry') {
    round(kind === 'no_entry' ? WHITE : RED, r)
    round(kind === 'no_entry' ? RED : WHITE, r * (kind === 'no_entry' ? 0.94 : 0.78))
    if (kind === 'no_entry') { ctx.fillStyle = WHITE; ctx.fillRect(-r * 0.66, -r * 0.17, r * 1.32, r * 0.34) }
    else if (mark) text(mark, INK, size)
    else if (kind === 'ban') { ctx.strokeStyle = RED; ctx.lineWidth = r * 0.2; ctx.beginPath(); ctx.moveTo(-r * 0.5, -r * 0.5); ctx.lineTo(r * 0.5, r * 0.5); ctx.stroke() }
  } else if (kind === 'end') {
    round(GRAY, r)
    round(WHITE, r * 0.9)
    if (mark && mark !== '0') text(mark, GRAY, size)
    ctx.strokeStyle = INK
    ctx.lineWidth = r * 0.07
    for (const d of [-0.22, -0.07, 0.08, 0.23]) { ctx.beginPath(); ctx.moveTo((-0.6 + d) * r, 0.6 * r); ctx.lineTo((0.6 + d) * r, -0.6 * r); ctx.stroke() }
  } else if (kind === 'stop') {
    polygon(ctx, 8, r, Math.PI / 8)
    fill(WHITE)
    polygon(ctx, 8, r * 0.92, Math.PI / 8)
    fill(RED)
    text('STOP', WHITE, r * 0.62)
  } else if (kind === 'yield' || kind === 'warning') {
    const up = kind === 'warning' ? -1 : 1
    polygon(ctx, 3, r, (up * Math.PI) / 2)
    fill(RED)
    polygon(ctx, 3, r * 0.6, (up * Math.PI) / 2)
    fill(WHITE)
    if (kind === 'warning') text('!', INK, r * 0.72, r * 0.05)
  } else if (kind === 'priority') {
    polygon(ctx, 4, r, 0)
    fill(INK)
    polygon(ctx, 4, r * 0.95, 0)
    fill(WHITE)
    polygon(ctx, 4, r * 0.66, 0)
    fill(YELLOW)
  } else if (kind === 'crossing') {
    ctx.beginPath()
    ctx.roundRect(-r * 0.86, -r * 0.86, r * 1.72, r * 1.72, r * 0.14)
    fill(BLUE)
    ctx.beginPath()
    for (const [x, y] of [[0, -0.72], [0.74, 0.66], [-0.74, 0.66]] as const) ctx.lineTo(x * r, y * r)
    fill(WHITE)
    // Somebody who walks over the stripes
    ctx.beginPath()
    ctx.arc(0.02 * r, -0.26 * r, 0.09 * r, 0, 7)
    fill(INK)
    ctx.strokeStyle = INK
    ctx.lineCap = 'round'
    ctx.lineWidth = r * 0.1
    for (const way of [[[0, -0.1], [0, 0.16], [-0.17, 0.44]], [[0, 0.16], [0.17, 0.44]], [[-0.17, 0.08], [0, -0.08], [0.17, 0.06]]]) { ctx.beginPath(); for (const [x, y] of way) ctx.lineTo(x! * r, y! * r); ctx.stroke() }
    ctx.fillStyle = INK
    for (const x of [-0.5, -0.24, 0.02, 0.28]) ctx.fillRect(x * r, 0.51 * r, 0.16 * r, 0.09 * r)
  } else {
    ctx.beginPath()
    ctx.roundRect(-r * 0.86, -r * 0.86, r * 1.72, r * 1.72, r * 0.18)
    fill(INK)
    ctx.beginPath()
    ctx.roundRect(-r * 0.78, -r * 0.78, r * 1.56, r * 1.56, r * 0.12)
    fill(WHITE)
    text(mark || '?', INK, size)
  }
  ctx.restore()
}

/** A traffic light around 0, seen from the front. The place of the lamp says the color too, for those who cannot tell red from green. */
export function drawLight(ctx: CanvasRenderingContext2D, { lamps }: Pick<Light, 'lamps'>, height: number, edge: string) {
  const w = height * 0.42
  ctx.beginPath()
  ctx.roundRect(-w / 2, -height / 2, w, height, w * 0.3)
  ctx.fillStyle = DARK
  ctx.fill()
  ctx.strokeStyle = edge
  ctx.lineWidth = 1.5
  ctx.stroke()
  ORDER.forEach((lamp, i) => {
    ctx.beginPath()
    ctx.arc(0, (i - 1) * height * 0.29, height * 0.115, 0, 7)
    ctx.fillStyle = lamps.includes(lamp) ? LAMPS[lamp] : '#4a525a'
    ctx.fill()
  })
}
