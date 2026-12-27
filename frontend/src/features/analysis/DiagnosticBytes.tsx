import { type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode, useMemo, useRef, useState } from 'react'
import type { DiagnosticField, DiagnosticMessage } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Icon, IconButton, Notice } from '../../shared/ui'
import { InWindowButton } from '../trace/TraceWindow'
import { wantsWindow } from '../trace/window'
import { saveWidths, setDetailsWidth, useDetailsWidth } from './widths'

const BYTES = 1024 // that are drawn one by one

/** A list, and the details beside it while something is chosen. The border between them can be dragged. */
export function WithDetails({ open, children }: { open: boolean; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null)
  const width = useDetailsWidth()
  const dragging = useRef(false)
  const move = (e: PointerEvent) => { if (dragging.current) setDetailsWidth(box.current!.getBoundingClientRect().right - e.clientX) }
  const end = () => { if (dragging.current) saveWidths(); dragging.current = false }
  function onKey(e: KeyboardEvent) {
    const step = { ArrowLeft: 20, ArrowRight: -20 }[e.key]
    if (!step) return
    e.preventDefault()
    e.stopPropagation() // the arrows also move the probe
    setDetailsWidth(box.current!.querySelector('.diagnostic')!.getBoundingClientRect().width + step)
    saveWidths()
  }
  return (
    <div ref={box} className={`diagnostics ${open ? 'with-details' : ''}`} style={width === null ? undefined : { '--details': `${width}px` } as CSSProperties}>
      {children}
      {open && (
        <i className="details-border" role="separator" aria-orientation="vertical" aria-label="Width of the details" tabIndex={0} title="Drag to change the width. Double-click for the usual width"
          onPointerDown={(e) => { if (e.button) return; e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); dragging.current = true }}
          onPointerMove={move} onPointerUp={end} onPointerCancel={end} onDoubleClick={() => { setDetailsWidth(null); saveWidths() }} onKeyDown={onKey} />
      )}
    </div>
  )
}

/** The right side: what was clicked, and what can be done with it. The rest scrolls below. */
export function Details({ label, title, about, trace, close, children }: { label: string; title: ReactNode; about: ReactNode; trace?: (inWindow: boolean) => void; close: () => void; children: ReactNode }) {
  return (
    <aside className="diagnostic" aria-label={label}>
      <header>
        <div><h3>{title}</h3><p className="muted small">{about}</p></div>
        {trace && <button type="button" title="Only the frames of this ECU and the tester in the trace, at this time" onClick={(e) => trace(wantsWindow(e))}><Icon name="frames" /> Trace</button>}
        {trace && <InWindowButton show={() => trace(true)} />}
        <IconButton icon="close" label="Close the details" onClick={close} />
      </header>
      <div className="diagnostic-body">{children}</div>
    </aside>
  )
}

/** A message byte by byte. The line below the mouse marks its bytes. */
export function Message({ title, from, message: { data, length, fields, problem, note } }: { title: string; from: string; message: DiagnosticMessage }) {
  const [marked, setMarked] = useState<DiagnosticField | null>(null)
  const bytes = useMemo(() => (data.match(/../g) ?? []).slice(0, BYTES), [data])
  const known = data.length / 2
  return (
    <section className="diagnostic-message">
      <h4>{title} <span className="muted small">{from}, {formatCount(length)} byte{length === 1 ? '' : 's'}</span></h4>
      {problem && <Notice tone="warning">{problem}</Notice>}
      <p className="diagnostic-bytes" aria-label="Bytes">
        {bytes.map((b, i) => <span key={i} className={marked && i >= marked.first && i < marked.first + marked.length ? 'byte-found' : ''}>{b}</span>)}
        {length > bytes.length && <span className="muted"> … {known < length && !problem ? 'the rest is not kept' : ''}</span>}
      </p>
      <Fields of={fields} mark={setMarked} />
      {note && <p className="muted small">{note}</p>}
    </section>
  )
}

function Fields({ of, mark }: { of: DiagnosticField[]; mark: (field: DiagnosticField | null) => void }) {
  return (
    <ul className="diagnostic-fields">
      {of.map((f) => {
        const line = <span className="diagnostic-field"><span className="muted">{f.name}</span> <span>{f.value}</span></span>
        const over = { onPointerOver: (e: React.PointerEvent) => { e.stopPropagation(); mark(f) }, onPointerLeave: () => mark(null) }
        // The line of a DTC says its status already.
        return <li key={f.first + f.name} {...over}>{f.children.length ? <details open={f.name !== 'DTC'}><summary>{line}</summary><Fields of={f.children} mark={mark} /></details> : line}</li>
      })}
    </ul>
  )
}
