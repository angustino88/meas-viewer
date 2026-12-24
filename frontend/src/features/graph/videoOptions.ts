import type { Range } from '../workspace/store'

/** MP4 opens nearly everywhere. Browsers that cannot write it write WebM. */
const TYPES = ['video/mp4;codecs=avc1.640033', 'video/mp4;codecs=avc1.42E01E', 'video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm']
export const videoType = () => (typeof MediaRecorder === 'undefined' ? null : TYPES.find((t) => MediaRecorder.isTypeSupported(t)) ?? null)

/** All speeds that give a video between half a second and an hour. A very short range needs very slow ones. */
const SPEEDS = [1e-6, 1e-5, 1e-4, 1e-3, 0.01, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 50, 100, 1000]
export const lengthOf = (range: Range, speed: number) => (range.end - range.start) / 1e9 / speed // s
export const speedsFor = (range: Range) => SPEEDS.filter((s) => lengthOf(range, s) >= 0.5 && lengthOf(range, s) <= 3600)

/** As recorded if that is neither too short to see something nor long. Otherwise a video of about 20 s. */
export function goodSpeed(range: Range): number {
  const length = lengthOf(range, 1)
  if (length >= 3 && length <= 60) return 1
  const distance = (s: number) => Math.abs(Math.log(lengthOf(range, s) / 20))
  return speedsFor(range).reduce((best, s) => (distance(s) < distance(best) ? s : best), speedsFor(range)[0] ?? 1)
}

/** What of the lower panel moves with P1 and can be in the video. While the signals of the car are chosen, only the car. */
export const movingPanel = () => document.querySelector<HTMLElement>('.vehicle-body:not(:has(.vehicle-setup)), .vehicle-body:has(.vehicle-setup) .vehicle-main, .xy-plot:not(.value-plot)')
