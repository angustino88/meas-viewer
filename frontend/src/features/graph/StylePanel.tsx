import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { IconButton } from '../../shared/ui'
import { ShowInCode } from '../code/CodeWindow'
import { findValues } from '../analysis/events'
import { useLayout } from '../workspace/shortcuts'
import { drawn } from '../workspace/data'
import { COLORS, useWorkspace } from '../workspace/store'
import { CONNECTIONS, DECIMALS, type Decimals, isOutline, LINES, markerPath, MARKERS, MARKS, dashOf, type SignalStyle } from '../workspace/style'
import { type Base, BASES, baseOf, numbersIn } from './numbers'

/** How one signal, or all selected ones, are drawn. Every change is visible at once. */
export function StylePanel({ mine }: { mine: boolean }) {
  const { styling } = useLayout()
  const signals = useWorkspace((s) => s.signals)
  const { setStyle } = useWorkspace.getState()
  const panel = useRef<HTMLDivElement>(null)
  const ids = styling?.ids.filter((id) => signals[id]) ?? []
  const first = signals[ids[0] ?? '']
  const open = !!first
  const close = () => useLayout.setState({ styling: null })

  // Below the row, or above it where there is no room.
  useLayoutEffect(() => {
    if (!open || !panel.current) return
    const { offsetHeight: h } = panel.current
    const { x, top, bottom } = styling!
    panel.current.style.left = `${x}px`
    panel.current.style.top = `${bottom + h + 8 > innerHeight ? Math.max(8, top - h - 4) : bottom + 4}px`
  }, [open, styling])

  useEffect(() => {
    if (!open) return
    const outside = (e: PointerEvent) => { if (!panel.current?.contains(e.target as Node)) close() }
    const escape = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.stopImmediatePropagation() // only closes this, and keeps the selection
      close()
    }
    addEventListener('pointerdown', outside, true)
    addEventListener('keydown', escape, true)
    return () => { removeEventListener('pointerdown', outside, true); removeEventListener('keydown', escape, true) }
  }, [open])

  if (!first) return null
  const { style } = first
  const base = baseOf(style.format)
  const set = (change: Partial<SignalStyle & { color: number }>) => setStyle(ids, change)

  return (
    <div className="style-panel" ref={panel} role="dialog" aria-label="Signal properties">
      <header>
        <strong title={ids.map((id) => signals[id]!.name).join('\n')}>{ids.length > 1 ? `${ids.length} signals` : first.name}</strong>
        <IconButton icon="close" label="Close" onClick={close} />
      </header>
      {ids.length === 1 && first.formula && (
        <div className="style-formula">
          <code>= {first.formula}</code>
          {mine && !first.recording && <button type="button" onClick={() => useLayout.setState({ styling: null, computing: { signal: first } })}>Change formula</button>}
        </div>
      )}
      <div className="style-colors" role="group" aria-label="Color">
        {Array.from({ length: COLORS }, (_, i) => (
          <button key={i} type="button" aria-label={`Color ${i + 1}`} aria-pressed={!style.custom && first.color === i} onClick={() => set({ color: i, custom: null })}>
            <i style={{ background: `var(--series-${i + 1})` }} />
          </button>
        ))}
        <label className={style.custom ? 'on' : ''} title="Any other color">
          <input type="color" aria-label="Other color" value={style.custom ?? '#888888'} onChange={(e) => set({ custom: e.target.value })} />Other
        </label>
      </div>
      <Pictures label="Line" options={LINES} value={style.line} pick={(line) => set({ line })}
        draw={(line) => <path d="M2 9H34" strokeWidth="2" strokeDasharray={dashOf({ line, width: 1.5 }).join(' ')} />} />
      <label>Thickness
        <span className="style-width"><input type="range" min="1" max="10" step="0.5" value={style.width} onChange={(e) => set({ width: Number(e.target.value) })} />{style.width} px</span>
      </label>
      <Choice label="Connection" options={CONNECTIONS} value={style.connect} pick={(connect) => set({ connect })} />
      <Pictures label="Sample points" options={MARKERS} value={style.marker} pick={(marker) => set({ marker })}
        draw={(marker) => <path d={markerPath(marker, 5)} transform="translate(18 9)" strokeWidth="1.8" fill={isOutline(marker) ? 'none' : 'currentColor'} />} />
      <Choice label="Show points" options={MARKS} value={style.marks} pick={(marks) => set({ marks })} />
      <div className="style-row" role="group" aria-label="Numbers">Numbers
        <span className="segmented">
          {(Object.keys(BASES) as Base[]).map((x) => <button key={x} type="button" aria-pressed={base === x} onClick={() => { if (x !== base) set({ format: x === 'dec' ? 'auto' : x }) }}>{BASES[x]}</button>)}
        </span>
      </div>
      {base === 'dec' && <Choice label="Decimals" options={DECIMALS} value={style.format as Decimals} pick={(format) => set({ format })} />}
      {base !== 'dec' && ids.some((id) => drawn.has(id) && !numbersIn(drawn.get(id)!).whole) && <p className="muted small">Only whole numbers can be {base === 'hex' ? 'hexadecimal' : 'binary'}. Values with decimals stay as they are.</p>}
      <div className="style-limits" role="group" aria-label="Limits" title="A line for each limit, and what is beyond it in red. A line can only be seen when the Y axis reaches it">Limits
        <span>
          <Limit key={`low ${ids}`} label="Lowest allowed value" hint="from" value={style.low} set={(low) => set({ low })} /> to
          <Limit key={`high ${ids}`} label="Highest allowed value" hint="to" value={style.high} set={(high) => set({ high })} />
        </span>
      </div>
      {style.low !== null && style.high !== null && style.low > style.high && <p className="error-text small">The first limit is above the second one.</p>}
      {ids.length === 1 && !first.recording && (style.low !== null || style.high !== null) && (
        <button type="button" className="style-find" onClick={() => {
          findValues(first, [...(style.low === null ? [] : [['<', style.low] as ['<', number]]), ...(style.high === null ? [] : [['>', style.high] as ['>', number]])], 'any')
          useLayout.setState({ styling: null, bottom: 'events' })
        }}>Find every time beyond the limits</button>
      )}
      {ids.length === 1 && !first.recording && !first.formula && <ShowInCode signal={first} />}
      <footer>
        <span className="muted small">Kept in this browser, by signal name</span>
        <button type="button" onClick={() => setStyle(ids, null)}>Reset</button>
      </footer>
    </div>
  )
}

/** A number that can be left out. It counts as soon as it is one. */
function Limit({ label, hint, value, set }: { label: string; hint: string; value: number | null; set: (value: number | null) => void }) {
  const [typed, setTyped] = useState(value === null ? '' : String(value))
  const read = (text: string) => (text.trim() ? Number(text.replace(',', '.')) : null)
  useEffect(() => { if (read(typed) !== value) setTyped(value === null ? '' : String(value)) }, [value]) // after a reset
  const wrong = typed.trim() !== '' && !Number.isFinite(read(typed))
  return (
    <input className={wrong ? 'wrong' : ''} inputMode="decimal" aria-label={label} aria-invalid={wrong} placeholder={hint} value={typed}
      onChange={(e) => {
        setTyped(e.target.value)
        const number = read(e.target.value)
        if (number === null || Number.isFinite(number)) set(number)
      }} />
  )
}

function Choice<T extends string>({ label, options, value, pick }: { label: string; options: Record<T, string>; value: T; pick: (value: T) => void }) {
  return (
    <label>{label}
      <select value={value} onChange={(e) => pick(e.target.value as T)}>
        {(Object.entries(options) as [T, string][]).map(([key, text]) => <option key={key} value={key}>{text}</option>)}
      </select>
    </label>
  )
}

function Pictures<T extends string>({ label, options, value, pick, draw }: { label: string; options: Record<T, string>; value: T; pick: (value: T) => void; draw: (value: T) => React.ReactNode }) {
  return (
    <div className="style-row" role="group" aria-label={label}>{label}
      <span className="segmented">
        {(Object.entries(options) as [T, string][]).map(([key, text]) => (
          <button key={key} type="button" aria-label={text} title={text} aria-pressed={key === value} onClick={() => pick(key)}>
            <svg width="36" height="18" viewBox="0 0 36 18" fill="none" stroke="currentColor" aria-hidden="true">{draw(key)}</svg>
          </button>
        ))}
      </span>
    </div>
  )
}
