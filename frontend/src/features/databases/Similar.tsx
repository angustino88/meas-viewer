import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import type { DatabaseMessageHead, PairsByHand, SimilarMessage } from '../../api/types'
import { Icon, Notice, Spinner } from '../../shared/ui'
import type { BusChoice } from '../trace/databases'
import { alikeText, messageId } from './compare'
import { similarQuery } from './queries'

interface Props {
  first: BusChoice
  second: BusChoice
  names: [string, string]
  pairs: PairsByHand
  side: 'before' | 'after' // where the message is
  message: DatabaseMessageHead
  join: (other: SimilarMessage) => void
  separate: (other: SimilarMessage) => void
}

/** Messages of the other file that are like this one. Another one can be chosen, when the tool was wrong. */
export function Similar({ first, second, names, pairs, side, message, join, separate }: Props) {
  const [text, setText] = useState('')
  const found = useQuery({ ...similarQuery(first, second, pairs, side, message.number, text.trim()), placeholderData: (before) => before })
  const other = names[side === 'before' ? 1 : 0]
  return (
    <>
      <div className="similar-head">
        <span className="muted">What {other} has that is like <b>{message.name}</b>.</span>
        <label className="search"><Icon name="search" /><input type="search" placeholder="Another message or ID" aria-label={`Search a message of ${other}`} value={text} onChange={(e) => setText(e.target.value)} /></label>
      </div>
      {found.error ? <Notice tone="error">{found.error.message}</Notice> : !found.data ? <Spinner label="Searching for similar messages" />
        : !found.data.length ? <p className="muted">{text.trim() ? 'No message matches.' : 'No message is like this one. Search for one by its name or ID.'}</p> : (
          <div className="table-scroll">
            <table className="data-table similar">
              <thead><tr><th>Message</th><th>ID</th><th title="How much of the signals is the same: their names, places, factors and units">Alike</th><th className="right" title="Signals that both messages have">Signals in both</th><th>Compared with</th><th><span className="sr-only">What to do</span></th></tr></thead>
              <tbody>
                {found.data.map((x) => (
                  <tr key={x.number} className={x.current ? 'active' : ''}>
                    <td>{x.name}</td>
                    <td className="muted">{messageId(first.bus, x)}</td>
                    <td>{x.alike === null ? <span className="muted">No signals</span> : <span className="alike"><i aria-hidden="true"><b style={{ width: `${100 * x.alike}%` }} /></i>{alikeText(x.alike)}</span>}</td>
                    <td className="right number">{x.shared}</td>
                    <td>{x.current ? <b>This message</b> : x.partner ?? <span className="muted">Nothing</span>}</td>
                    <td className="right">{x.current
                      ? <button type="button" title="They are two messages: one is removed, and one is added" onClick={() => separate(x)}>Separate</button>
                      : <button type="button" title={`Compare ${message.name} with ${x.name}${x.partner ? `, and no longer ${x.partner}` : ''}`} onClick={() => join(x)}>Compare</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
    </>
  )
}
