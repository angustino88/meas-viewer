import { type CSSProperties, Fragment, useState } from 'react'
import type { DatabaseMessage, Importance } from '../../api/types'
import { LEVEL } from './compare'
import { onPage, pagesOf, rowsOf } from './layout'

/** `partner`: the name of a signal in the other file, so that both light up. */
export interface Side { title?: string; message: DatabaseMessage; levels?: ReadonlyMap<string, Importance>; partner?: (name: string) => string }

/** A signal goes on in other bytes. Its name is there again, when a part has so many bits. */
const LEAST_NAMED = 3

/** Where the signals of a message are, one row for each byte. Two files are next to each other. */
export function BitLayouts({ sides }: { sides: Side[] }) {
  const [over, setOver] = useState<string | null>(null)
  const [page, setPage] = useState<string | null>(null)
  const pages = [...new Set(sides.flatMap((s) => pagesOf(s.message.signals)))]
  const shown = page !== null && pages.includes(page) ? page : pages[0] ?? null
  const marked = sides.some((s) => s.levels?.size)
  return (
    <div className="bit-layouts">
      <div className="bit-tools">
        {shown !== null && (
          <label className="inline">Multiplexer
            <select value={shown} onChange={(e) => setPage(e.target.value)}>{pages.map((x) => <option key={x}>{x}</option>)}</select>
          </label>
        )}
        <span className="muted">Each row is a byte. The highest bit is on the left.{marked && ' Signals that have changed are colored.'}</span>
      </div>
      <div className="bit-sides">
        {sides.map((side, i) => <Bits key={i} {...side} page={shown} over={over} setOver={setOver} />)}
      </div>
    </div>
  )
}

function Bits({ title, message, levels, partner = (x) => x, page, over, setOver }: Side & { page: string | null; over: string | null; setOver: (name: string | null) => void }) {
  const signals = onPage(message.signals, page)
  const rows = rowsOf(signals, message.length)
  const about = (name: string) => {
    const s = signals.find((x) => x.name === name)!
    const level = levels?.get(name)
    return `${name}\nStart bit ${s.start}, ${s.length} bit${s.length === 1 ? '' : 's'}${level ? `\n${LEVEL[level].name}` : ''}`
  }
  const columns = [7, 6, 5, 4, 3, 2, 1, 0]
  return (
    <figure className="bits">
      {title && <figcaption title={title}>{title}</figcaption>}
      {!message.signals.length ? <p className="muted">This message has no signals of its own.</p> : (
        <div className="bit-grid" role="img" aria-label={`Places of the signals in ${message.name}: ${signals.map((s) => `${s.name} from bit ${s.start}, ${s.length} bits`).join('; ')}`} onPointerLeave={() => setOver(null)}>
          <span className="bit-head">Byte</span>{columns.map((bit) => <span key={bit} className="bit-head">{bit}</span>)}
          {rows.map((row) => ('to' in row ? (
            <Fragment key={row.byte}><span className="bit-byte">{row.byte}–{row.to}</span><span className="bit-part none" style={{ gridColumn: 'span 8' }}>Not used</span></Fragment>
          ) : (
            <Fragment key={row.byte}>
              <span className="bit-byte">{row.byte}</span>
              {row.parts.map((part) => {
                const level = part.signals.map((x) => levels?.get(x)).find(Boolean)
                const names = part.signals.map(partner)
                const style: CSSProperties = { gridColumn: `span ${part.bits}` }
                if (!part.signals.length) return <span key={part.from} className="bit-part free" style={style} onPointerEnter={() => setOver(null)} />
                return (
                  <span key={part.from} className={`bit-part ${level ?? ''} ${part.signals.length > 1 ? 'shared' : ''} ${over !== null && names.includes(over) ? 'over' : ''}`} style={style}
                    title={part.signals.map(about).join('\n\n')} onPointerEnter={() => setOver(names[0]!)}>
                    {part.named ? part.signals.join(', ') : part.bits >= LEAST_NAMED && <span>{part.signals.join(', ')}</span>}
                  </span>
                )
              })}
            </Fragment>
          )))}
        </div>
      )}
    </figure>
  )
}
