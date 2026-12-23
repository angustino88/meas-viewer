import { useEffect, useLayoutEffect, useRef } from 'react'
import { IconButton } from '../../shared/ui'
import { useLayout } from '../workspace/shortcuts'
import { COLORS, useWorkspace } from '../workspace/store'
import { CONNECTIONS, FORMATS, isOutline, LINES, markerPath, MARKERS, MARKS, dashOf, type SignalStyle } from '../workspace/style'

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
      <Choice label="Values" options={FORMATS} value={style.format} pick={(format) => set({ format })} />
      <footer>
        <span className="muted small">Kept in this browser, by signal name</span>
        <button type="button" onClick={() => setStyle(ids, null)}>Reset</button>
      </footer>
    </div>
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
