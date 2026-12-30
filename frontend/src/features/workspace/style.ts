import { formatValue } from '../../shared/format'
import { onSetting, readSetting, saveSetting } from '../../shared/settings'

export type Decimals = 'auto' | '0' | '1' | '2' | '3' | '4' | '6'

/** How one signal is drawn and written. The color slot is kept beside it, in the signal. */
export interface SignalStyle {
  custom: string | null // "#rrggbb" instead of a color of the palette
  line: 'solid' | 'dash' | 'dot' | 'dashdot' | 'dashdotdot'
  width: number // px
  connect: 'auto' | 'line' | 'steps' | 'points' // auto: steps for states, lines for the rest
  marker: 'circle' | 'ring' | 'square' | 'diamond' | 'triangle' | 'cross'
  marks: 'selected' | 'always' | 'never' // when the sample points are shown
  low: number | null // limits: what is drawn beyond them is marked
  high: number | null
  format: Decimals | 'hex' | 'bin' // decimals, or number base
}

export const DEFAULT_STYLE: SignalStyle = { custom: null, line: 'solid', width: 1.5, connect: 'auto', marker: 'circle', marks: 'selected', low: null, high: null, format: 'auto' }

export const LINES: Record<SignalStyle['line'], string> = { solid: 'Line', dash: 'Dash', dot: 'Dots', dashdot: 'Dash dot', dashdotdot: 'Dash dot dot' }
export const CONNECTIONS: Record<SignalStyle['connect'], string> = { auto: 'Automatic', line: 'Straight lines', steps: 'Steps', points: 'Points only' }
export const MARKERS: Record<SignalStyle['marker'], string> = { circle: 'Circle', ring: 'Open circle', square: 'Square', diamond: 'Diamond', triangle: 'Triangle', cross: 'Cross' }
export const MARKS: Record<SignalStyle['marks'], string> = { selected: 'When selected', always: 'Always', never: 'Never' }
export const DECIMALS: Record<Decimals, string> = { auto: 'Automatic', 0: 'No decimals', 1: '1 decimal', 2: '2 decimals', 3: '3 decimals', 4: '4 decimals', 6: '6 decimals' }

/** Whether a value is beyond the limits of its signal. */
export const isOutside = ({ low, high }: Pick<SignalStyle, 'low' | 'high'>, v: number | string | null | undefined) =>
  typeof v === 'number' && ((low !== null && v < low) || (high !== null && v > high))

/** For elements of the page. */
export const colorOf = (s: { color: number; style: SignalStyle }) => s.style.custom ?? `var(--series-${s.color + 1})`

export function dashOf({ line, width }: Pick<SignalStyle, 'line' | 'width'>): number[] {
  const unit = Math.max(width, 1)
  const [dash, dot, gap] = [4 * unit, 1.2 * unit, 2.5 * unit]
  return { solid: [], dash: [dash, gap], dot: [dot, gap], dashdot: [dash, gap, dot, gap], dashdotdot: [dash, gap, dot, gap, dot, gap] }[line]
}

export const stepped = (s: { discrete: boolean; style: SignalStyle }) => s.style.connect === 'steps' || (s.style.connect === 'auto' && s.discrete)

/** Outline of a marker around 0,0. All shapes look equally large. */
export function markerPath(marker: SignalStyle['marker'], r: number): string {
  const n = (v: number) => (v * r).toFixed(2)
  switch (marker) {
    case 'square': return `M${n(-0.9)} ${n(-0.9)}H${n(0.9)}V${n(0.9)}H${n(-0.9)}Z`
    case 'diamond': return `M0 ${n(-1.3)}L${n(1.3)} 0L0 ${n(1.3)}L${n(-1.3)} 0Z`
    case 'triangle': return `M0 ${n(-1.25)}L${n(1.2)} ${n(0.85)}H${n(-1.2)}Z`
    case 'cross': return `M${n(-0.95)} ${n(-0.95)}L${n(0.95)} ${n(0.95)}M${n(0.95)} ${n(-0.95)}L${n(-0.95)} ${n(0.95)}`
    default: return `M${n(-1)} 0A${n(1)} ${n(1)} 0 1 1 ${n(1)} 0A${n(1)} ${n(1)} 0 1 1 ${n(-1)} 0Z`
  }
}

/** Whether a marker is only an outline in the color of the signal. */
export const isOutline = (marker: SignalStyle['marker']) => marker === 'ring' || marker === 'cross'

/** A value as the signal wants it. `usual` is the text without a special format. */
export function writeValue(v: number | string | null, format: SignalStyle['format'], usual: string = formatValue(v)): string {
  if (typeof v !== 'number' || format === 'auto') return usual
  if (format !== 'hex' && format !== 'bin') return v.toFixed(Number(format))
  if (!Number.isSafeInteger(v)) return usual // only whole numbers have a sensible hex form
  const [prefix, base] = format === 'hex' ? ['0x', 16] : ['0b', 2]
  const digits = Math.abs(v).toString(base).toUpperCase()
  return `${v < 0 ? '−' : ''}${prefix}${format === 'bin' ? digits.replace(/\B(?=(\d{4})+$)/g, ' ') : digits}` // 0b1111 1010, each group is one digit of the hex form
}

/** What the user has set, by signal name, so that the next recording looks the same. */
export type SavedStyle = Partial<SignalStyle & { color: number }>
const KEY = 'signal-styles'
let saved: Record<string, SavedStyle> | null = null

function all(): Record<string, SavedStyle> {
  if (saved) return saved
  const stored = readSetting(KEY)
  return (saved = stored && typeof stored === 'object' ? (stored as Record<string, SavedStyle>) : {})
}
onSetting(KEY, () => { saved = null })

const CHECKS: { [K in keyof Required<SavedStyle>]: (v: unknown) => boolean } = {
  color: (v) => Number.isInteger(v) && Number(v) >= 0 && Number(v) < 8,
  custom: (v) => v === null || /^#[0-9a-f]{6}$/i.test(String(v)),
  line: (v) => Object.hasOwn(LINES, String(v)),
  width: (v) => typeof v === 'number' && v >= 1 && v <= 20,
  connect: (v) => Object.hasOwn(CONNECTIONS, String(v)),
  marker: (v) => Object.hasOwn(MARKERS, String(v)),
  marks: (v) => Object.hasOwn(MARKS, String(v)),
  low: (v) => v === null || Number.isFinite(v),
  high: (v) => v === null || Number.isFinite(v),
  format: (v) => v === 'hex' || v === 'bin' || Object.hasOwn(DECIMALS, String(v)),
}

export const savedStyle = (name: string): SavedStyle => cleanStyle(Object.hasOwn(all(), name) ? all()[name] : null)

/** Only what this version understands: what was saved may be from another one. */
export function cleanStyle(entry: unknown): SavedStyle {
  if (!entry || typeof entry !== 'object') return {}
  return Object.fromEntries(Object.entries(entry).filter(([key, value]) => Object.hasOwn(CHECKS, key) && CHECKS[key as keyof SavedStyle](value)))
}

export function saveStyles(names: string[], change: SavedStyle | null) {
  saved = { ...all() }
  for (const name of names) {
    if (change) saved[name] = { ...savedStyle(name), ...change }
    else delete saved[name]
  }
  saveSetting(KEY, saved)
}
