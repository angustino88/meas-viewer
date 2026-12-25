import { useMemo, useState } from 'react'
import type { DiagnosticField, DiagnosticMessage } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Notice } from '../../shared/ui'

const BYTES = 1024 // that are drawn one by one

/** A message byte by byte. The line below the mouse marks its bytes. */
export function Message({ title, from, message: { data, length, fields, problem, note } }: { title: string; from: string; message: DiagnosticMessage }) {
  const [marked, setMarked] = useState<DiagnosticField | null>(null)
  const bytes = useMemo(() => (data.match(/../g) ?? []).slice(0, BYTES), [data])
  const known = data.length / 2
  return (
    <section>
      <h3>{title} <span className="muted small">{from}, {formatCount(length)} byte{length === 1 ? '' : 's'}</span></h3>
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
        const line = <><span className="muted">{f.name}</span> {f.value}</>
        const over = { onPointerOver: (e: React.PointerEvent) => { e.stopPropagation(); mark(f) }, onPointerLeave: () => mark(null) }
        // The line of a DTC says its status already.
        return <li key={f.first + f.name} {...over}>{f.children.length ? <details open={f.name !== 'DTC'}><summary>{line}</summary><Fields of={f.children} mark={mark} /></details> : line}</li>
      })}
    </ul>
  )
}
