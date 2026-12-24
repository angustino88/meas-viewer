import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { Identifier, Measurement, MessageChoice } from '../../api/types'
import { channelName, channelShort, idText } from '../../shared/buses'
import { formatCount } from '../../shared/format'
import { createSearch } from '../../shared/search'
import { Dialog, Icon, Notice, Spinner } from '../../shared/ui'
import { choose, isShown } from './messages'

interface Props { m: Measurement; choice: MessageChoice; onChange: (choice: MessageChoice) => void; onClose: () => void }

/** Which messages the trace shows. */
export function MessagesDialog({ open, ...rest }: Props & { open: boolean }) {
  return <Dialog title="Messages in the trace" open={open} onClose={rest.onClose} className="messages-dialog"><Loaded {...rest} /></Dialog>
}

function Loaded(props: Props) {
  const all = useQuery({ queryKey: ['frames', props.m.id, 'identifiers'], queryFn: () => api.identifiers(props.m.id), staleTime: Infinity })
  if (all.error) return <Notice tone="error">{all.error.message}</Notice>
  return all.data ? <Choice {...props} all={all.data} /> : <Spinner label="Loading" />
}

const hex2 = (n: number) => n.toString(16).toUpperCase().padStart(2, '0')

function Choice({ all, choice: old, onChange, onClose }: Props & { all: Identifier[] }) {
  const [choice, setChoice] = useState(old)
  const [text, setText] = useState('')
  const search = createSearch(text, { mode: 'words', matchCase: false, comments: false })
  const listed = all.filter((i) => search.test({ name: [i.name, ...i.pdus].join(' '), context: `${idText(i)} ${channelName(i.channel).replaceAll(' ', '')}` }))
  const ticked = all.filter((i) => isShown(choice, i.key)).length
  const setAll = (shown: boolean) => setChoice(search.empty ? (shown ? null : { hide: false, keys: [] }) : choose(choice, listed.map((i) => i.key), shown))
  return (
    <>
      <div className="messages-tools">
        <label className="search">
          <Icon name="search" />
          <input type="search" placeholder="Name or ID" aria-label="Search messages" value={text} onChange={(e) => setText(e.target.value)} />
        </label>
        <button type="button" onClick={() => setAll(true)}>{search.empty ? 'Tick all' : 'Tick these'}</button>
        <button type="button" onClick={() => setAll(false)}>{search.empty ? 'Untick all' : 'Untick these'}</button>
      </div>
      <div className="messages-list">
        <table className="data-table">
          <thead><tr><th><span className="sr-only">Shown</span></th><th className="right">Ch</th><th>ID</th><th>Message</th><th className="right">Frames</th></tr></thead>
          <tbody>
            {listed.map((i) => {
              const shown = isShown(choice, i.key)
              const id = idText(i)
              const change = () => setChoice(choose(choice, [i.key], !shown))
              return (
                <tr key={i.key} onClick={change}>
                  <td><input type="checkbox" aria-label={`${i.name ?? id} on ${channelName(i.channel)}`} checked={shown} onChange={change} onClick={(e) => e.stopPropagation()} /></td>
                  <td className="right number" title={channelName(i.channel)}>{channelShort(i.channel)}</td>
                  <td className="number">{id}</td>
                  <td title={i.pdus.length ? `Can have the PDUs ${i.pdus.join(', ')}` : undefined}>{i.name}{i.source_address !== null && <span className="muted"> from {hex2(i.source_address)}</span>}</td>
                  <td className="right number">{formatCount(i.frame_count)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
        {!listed.length && <p className="empty">No message matches.</p>}
      </div>
      <footer>
        <span className="muted small" role="status">{ticked ? `${formatCount(ticked)} of ${formatCount(all.length)} messages` : 'Tick at least one message'}</span>
        <button type="button" className="primary" disabled={!ticked} onClick={() => { onChange(choice); onClose() }}>Show ticked messages</button>
      </footer>
    </>
  )
}
