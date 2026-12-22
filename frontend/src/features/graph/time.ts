import type { Range } from '../workspace/store'

/** Round tick positions in nanoseconds, at least `space` pixels apart. */
export function timeTicks(view: Range, width: number, space = 85): { step: number; ticks: number[] } {
  const span = view.end - view.start
  if (span <= 0 || width <= 0) return { step: 1, ticks: [] }
  const least = Math.max((span / width) * space, 1)
  const power = 10 ** Math.floor(Math.log10(least))
  const step = Math.max(1, Math.round([1, 2, 5, 10].map((m) => m * power).find((s) => s >= least * 0.9999)!))
  const ticks = []
  for (let i = Math.ceil(view.start / step); i * step <= view.end; i++) ticks.push(i * step)
  return { step, ticks }
}

/** Decimals needed to tell two neighbouring ticks apart. */
export const digitsFor = (step: number) => Math.min(9, Math.max(0, 9 - Math.floor(Math.log10(step) + 1e-9)))

/** Position of a time inside a plot of the given width. */
export const toX = (t: number, view: Range, width: number) => ((t - view.start) / (view.end - view.start)) * width
export const toTime = (x: number, view: Range, width: number) => view.start + (x / width) * (view.end - view.start)
