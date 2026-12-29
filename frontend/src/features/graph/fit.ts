import type { ProbeCount } from '../workspace/store'

/** Room for names of states, such as "ACC warning level 1", in the legend and on the Y axes. */
export const LEGEND = 400 // as wide as the legend is without long texts
const MOST_LEGEND = 580 // it grows up to here by itself. The user can make it wider.
const VALUE = 64 // enough for every number
const NAME = 120 // what a long value leaves for the name of the signal
const MOST_NAME = 240 // names of up to 30 characters are not cut
const GAP = 6
const FIXED = 16 + 14 + 26 + 2 * GAP // padding, tick box and color

export const AXIS = 58
const MOST_AXIS = [AXIS, 170, 110] // by number of axes: with more than two, there is no room for wider ones
const TICK = 11 // between a text on the axis and the curves

let pen: CanvasRenderingContext2D | null = null
/** Width in the font of the values in the legend: 14 px, half bold. */
export function textWidth(text: string): number {
  if (!pen) {
    pen = document.createElement('canvas').getContext('2d')!
    pen.font = `500 14px ${getComputedStyle(document.documentElement).getPropertyValue('--font')}`
  }
  return pen.measureText(text).width
}
/** The same on a Y axis, where the font has 12 px. */
export const axisTextWidth = (text: string) => (textWidth(text) * 12) / 14
export const axisTextRoom = (axis: number) => axis - TICK

type Table = Record<string, string> | null
const known = new WeakMap<object, number>()
/** The longest name of a state. All of them count, not only the one at the probe, so that nothing moves with the probe. */
export function tableWidth(table: Table): number {
  if (!table) return 0
  let width = known.get(table)
  if (width === undefined) {
    width = 0
    for (const text of Object.values(table)) width = Math.max(width, textWidth(text))
    known.set(table, width)
  }
  return width
}

/**
 * The width of the legend and of the columns P1 and P2 in it, for the longest text that can stand there.
 * `name` is the longest name of a signal. `chosen` is the width that the user has given to the legend, `most` what it may take of the window.
 * `least`: less than usual, when the source code is next to the graph.
 */
export function legendLayout(longest: number, probes: ProbeCount, chosen: number | null, most: number, name = 0, least = LEGEND): { legend: number; value: number } {
  const wanted = Math.max(VALUE, Math.ceil(longest) + 16) // with the "≈" of a preview
  const taken = FIXED + Math.min(Math.max(NAME, Math.ceil(name * 1.04) + 4), MOST_NAME) + // the selected one is bolder
    (probes === 2 ? VALUE + GAP : 0) + probes * GAP
  const legend = chosen ?? Math.max(least, Math.min(taken + probes * wanted, MOST_LEGEND, Math.floor(most)))
  const value = probes ? Math.min(wanted, Math.max(VALUE, Math.floor((legend - taken) / probes))) : VALUE
  return { legend, value }
}

/** The width of every Y axis, for the longest text on one of them. */
export const axisWidth = (longest: number, axes: number) =>
  Math.min(Math.max(AXIS, Math.ceil((longest * 12) / 14) + TICK + 2), MOST_AXIS[axes] ?? AXIS)
