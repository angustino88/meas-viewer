import { queryClient } from '../../api/queryClient'
import type { Measurement } from '../../api/types'
import { download } from '../../shared/download'
import { formatDelta, formatSeconds, shorten } from '../../shared/format'
import { cssVar } from '../../shared/theme'
import { useLayout } from '../workspace/shortcuts'
import { PROBES, useWorkspace } from '../workspace/store'
import { useHover } from './hover'

/** What helps to work with the graph, but does not belong in a picture of it. */
const TOOLS = '.dense, .lane-tools, .folded, .lane-resize, .legend-resize, .legend-actions, .axis-grip, .sample-ring, .probe-level, .probe-rise, .y-hover, .time-hover, .u-cursor-x, .u-cursor-y, .zoom-area, input'
const MARGIN = 10
const LINE = 20

/**
 * The graph as a picture, just as it stands on the screen, with a heading. The page is drawn
 * again on a canvas, element by element, because browsers cannot take a picture of it.
 */
async function graphImage(): Promise<Blob> {
  const stage = document.querySelector<HTMLElement>('.graph-stage')!
  useHover.setState({ at: null, id: null }) // the curve under the pointer is drawn thicker
  await new Promise((done) => requestAnimationFrame(() => setTimeout(done, 30)))
  const lines = heading()
  const { left, top, width, height } = stage.getBoundingClientRect()
  const ratio = Math.max(devicePixelRatio, 1)
  const head = MARGIN * 2 + lines.length * LINE
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(width * ratio)
  canvas.height = Math.round((height + head) * ratio)
  const ctx = canvas.getContext('2d')!
  ctx.scale(ratio, ratio)
  ctx.fillStyle = cssVar('--plot')
  ctx.fillRect(0, 0, width, height + head)
  ctx.textBaseline = 'middle'
  lines.forEach(([strong, rest], i) => {
    const y = MARGIN + (i + 0.5) * LINE
    ctx.fillStyle = cssVar('--text')
    ctx.font = `600 15px ${cssVar('--font')}`
    ctx.fillText(strong, MARGIN, y)
    const x = MARGIN + ctx.measureText(strong).width + 14
    ctx.fillStyle = cssVar('--text-2')
    ctx.font = `400 14px ${cssVar('--font')}`
    ctx.fillText(rest, x, y, width - x - MARGIN)
  })
  ctx.fillStyle = cssVar('--line')
  ctx.fillRect(0, head - 1, width, 1)
  ctx.translate(-left, head - top)
  paint(ctx, stage)
  return new Promise((done, fail) => canvas.toBlob((blob) => (blob ? done(blob) : fail(new Error('The image is too large.'))), 'image/png'))
}

const openFile = () => queryClient.getQueryData<Measurement>(['measurement', useLayout.getState().measurementId])?.filename ?? 'Measurement'

function heading(): [string, string][] {
  const { view, probes, probeCount, compared } = useWorkspace.getState()
  const time = [
    `${formatSeconds(view!.start, 3)} s to ${formatSeconds(view!.end, 3)} s`,
    ...PROBES.slice(0, probeCount).map((name) => `${name.toUpperCase()} ${formatSeconds(probes![name], 6)} s`),
    ...(probeCount === 2 ? [`Δt ${formatDelta(probes!.p2 - probes!.p1)}`] : []),
  ].join('     ')
  if (!compared.length) return [[openFile(), time]]
  return [[`A  ${openFile()}`, time], ...compared.map((c): [string, string] => [`${c.letter}  ${c.filename}`, c.offset ? `moved by ${formatSeconds(c.offset)} s` : ''])]
}

function paint(ctx: CanvasRenderingContext2D, element: Element) {
  if (element.matches(TOOLS)) return
  const style = getComputedStyle(element)
  if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return
  if (element instanceof SVGSVGElement) return paintSvg(ctx, element)
  const box = element.getBoundingClientRect()
  ctx.save()
  ctx.globalAlpha *= Number(style.opacity)
  paintBox(ctx, box, style)
  if (element instanceof HTMLCanvasElement) ctx.drawImage(element, box.left, box.top, box.width, box.height)
  if (style.overflow !== 'visible') {
    ctx.beginPath()
    ctx.rect(box.left, box.top, box.width, box.height)
    ctx.clip()
  }
  paintPseudo(ctx, element, box, '::before')
  for (const child of element.childNodes) {
    if (child instanceof Element) paint(ctx, child)
    else if (child instanceof Text) paintText(ctx, child, style)
  }
  paintPseudo(ctx, element, box, '::after')
  ctx.restore()
}

const SIDES = ['Top', 'Right', 'Bottom', 'Left'] as const
interface Box { left: number; top: number; width: number; height: number }

function paintBox(ctx: CanvasRenderingContext2D, { left, top, width, height }: Box, style: CSSStyleDeclaration) {
  const radius = parseFloat(style.borderTopRightRadius) || 0
  ctx.fillStyle = style.backgroundColor
  ctx.beginPath()
  ctx.roundRect(left, top, width, height, radius)
  ctx.fill()
  const inset = /^(\w+\([^)]*\)) 0px 0px 0px ([\d.]+)px inset$/.exec(style.boxShadow) // the frame of P2
  if (inset) outline(ctx, { left, top, width, height }, radius, Number(inset[2]), inset[1]!)

  const borders = SIDES.map((side) => ({ size: parseFloat(style[`border${side}Width`]), color: style[`border${side}Color`], line: style[`border${side}Style`] }))
  const [t, r, b, l] = borders
  if (borders.every((x) => x.size > 0 && x.color === t!.color)) return outline(ctx, { left, top, width, height }, radius, t!.size, t!.color)
  const [x2, y2] = [left + width, top + height]
  // Every side is a trapezoid. With transparent neighbours it becomes the head of an arrow.
  const inner = [[left + l!.size, top + t!.size], [x2 - r!.size, top + t!.size], [x2 - r!.size, y2 - b!.size], [left + l!.size, y2 - b!.size]]
  const outer = [[left, top], [x2, top], [x2, y2], [left, y2]]
  borders.forEach(({ size, color, line }, i) => {
    if (!size || line === 'none') return
    const next = (i + 1) % 4
    if (line === 'solid') {
      ctx.fillStyle = color
      ctx.beginPath()
      for (const [x, y] of [outer[i]!, outer[next]!, inner[next]!, inner[i]!]) ctx.lineTo(x!, y!)
      ctx.fill()
      return
    }
    const middle = (k: number) => [0, 1].map((axis) => (outer[k]![axis]! + inner[k]![axis]!) / 2) as [number, number]
    ctx.strokeStyle = color
    ctx.lineWidth = size
    ctx.setLineDash(line === 'dotted' ? [size, size * 2] : [size * 3, size * 3])
    ctx.beginPath()
    ctx.moveTo(...middle(i))
    ctx.lineTo(...middle(next))
    ctx.stroke()
    ctx.setLineDash([])
  })
}

function outline(ctx: CanvasRenderingContext2D, { left, top, width, height }: Box, radius: number, size: number, color: string) {
  ctx.strokeStyle = color
  ctx.lineWidth = size
  ctx.beginPath()
  ctx.roundRect(left + size / 2, top + size / 2, width - size, height - size, Math.max(radius - size / 2, 0))
  ctx.stroke()
}

/** The lines of the probes and the arrows between them. All are placed inside their element. */
function paintPseudo(ctx: CanvasRenderingContext2D, element: Element, box: Box, which: '::before' | '::after') {
  const style = getComputedStyle(element, which)
  if (style.content === 'none' || style.content === 'normal' || style.display === 'none' || style.position !== 'absolute') return
  const size = (name: 'width' | 'height', a: 'Left' | 'Top', b: 'Right' | 'Bottom') =>
    parseFloat(style[name]) + (style.boxSizing === 'border-box' ? 0 : parseFloat(style[`border${a}Width`]) + parseFloat(style[`border${b}Width`]))
  paintBox(ctx, { left: box.left + parseFloat(style.left), top: box.top + parseFloat(style.top), width: size('width', 'Left', 'Right'), height: size('height', 'Top', 'Bottom') }, style)
}

function paintSvg(ctx: CanvasRenderingContext2D, svg: SVGSVGElement) {
  const base = ctx.getTransform()
  for (const path of svg.querySelectorAll('path')) {
    const { fill, stroke, strokeWidth, strokeDasharray, strokeLinecap } = getComputedStyle(path)
    const matrix = path.getScreenCTM()
    if (!matrix) continue
    const shape = new Path2D(path.getAttribute('d') ?? '')
    ctx.save()
    ctx.setTransform(base.multiply(matrix))
    if (fill !== 'none') { ctx.fillStyle = fill; ctx.fill(shape) }
    if (stroke !== 'none') {
      ctx.strokeStyle = stroke
      ctx.lineWidth = parseFloat(strokeWidth)
      ctx.lineCap = strokeLinecap as CanvasLineCap
      ctx.setLineDash(strokeDasharray === 'none' ? [] : strokeDasharray.split(',').map(parseFloat))
      ctx.stroke(shape)
    }
    ctx.restore()
  }
}

function paintText(ctx: CanvasRenderingContext2D, node: Text, style: CSSStyleDeclaration) {
  const text = node.data.trim()
  if (!text) return
  const range = document.createRange()
  range.selectNodeContents(node)
  const box = range.getBoundingClientRect()
  if (!box.width) return
  ctx.font = `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`
  ctx.fillStyle = style.color
  ctx.textBaseline = 'alphabetic'
  const y = box.top + ctx.measureText(text).fontBoundingBoxAscent
  // A name that is too long ends with dots, as on the page.
  const limit = node.parentElement!.closest('.legend-name, .legend-value, .flag span')?.getBoundingClientRect().right ?? Infinity
  if (box.right > limit + 1) {
    ctx.textAlign = 'left'
    ctx.fillText(shorten(text, limit - box.left, (s) => ctx.measureText(s).width), box.left, y)
  } else {
    ctx.textAlign = 'center' // digits can be a little narrower on a canvas than on the page
    ctx.fillText(text, box.left + box.width / 2, y)
  }
}

export async function saveImage() {
  download(await graphImage(), `${openFile().replace(/\.[^.]*$/, '')}_graph.png`)
}

export async function copyImage() {
  // Browsers allow this only on pages with HTTPS, and on localhost.
  if (!navigator.clipboard || typeof ClipboardItem === 'undefined') {
    return useLayout.setState({ notice: 'The browser does not allow copying on this page, because it is not opened with HTTPS. Save the image as a file instead.' })
  }
  try {
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': graphImage() })])
    useLayout.setState({ toast: 'The graph is copied. Paste it into your document.' })
  } catch (error) {
    useLayout.setState({ notice: `The graph could not be copied: ${(error as Error).message}` })
  }
}
