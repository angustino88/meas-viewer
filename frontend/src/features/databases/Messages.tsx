import { useQuery } from '@tanstack/react-query'
import { type ReactNode, useState } from 'react'
import type { DatabaseMessage, DatabaseSignal } from '../../api/types'
import { formatCount } from '../../shared/format'
import { createSearch, type Search } from '../../shared/search'
import { Icon, Notice, Spinner } from '../../shared/ui'
import { RowList } from '../analysis/RowList'
import type { BusChoice } from '../trace/databases'
import { BitLayouts } from './BitLayout'
import { messageId, nameOf, valueText } from './compare'
import { hasNode, type NodeFilter } from './nodes'
import { messageQuery, messagesQuery } from './queries'
import { Tabs } from './Tabs'

export const search = (text: string) => createSearch(text, { mode: 'words', matchCase: false, comments: false })

export const Unread = ({ count, file }: { count: number; file?: string }) => count > 0 && (
  <Notice tone="warning">{count} frame{count === 1 ? '' : 's'} of {file ?? 'this file'} could not be read, so {count === 1 ? 'it is' : 'they are'} missing here.</Notice>
)

export const SearchField = ({ text, set }: { text: string; set: (text: string) => void }) => (
  <label className="search">
    <Icon name="search" />
    <input type="search" placeholder="Message, signal or ID" aria-label="Search messages and signals" value={text} onChange={(e) => set(e.target.value)} />
  </label>
)

/** All messages of one file or bus, and what it says about the chosen one. */
export function Messages({ of, node }: { of: BusChoice; node: NodeFilter | null }) {
  const content = useQuery(messagesQuery(of))
  const [text, setText] = useState('')
  const [chosen, setChosen] = useState<number | null>(null)
  if (content.error) return <Notice tone="error">{content.error.message}</Notice>
  if (!content.data) return <Spinner label="Reading the file" />
  const { unread } = content.data
  const messages = node ? content.data.messages.filter((m) => hasNode(m, node)) : content.data.messages
  const wanted = search(text)
  const listed = messages.filter((m) => wanted.test({ name: m.name, context: `${messageId(of.bus, m)} ${m.containers.join(' ')} ${m.signals.join(' ')}` }) || m.signals.some((name) => wanted.test({ name })))
  const at = Math.max(listed.findIndex((m) => m.number === chosen), 0)
  const signals = messages.reduce((n, m) => n + m.signals.length, 0)
  return (
    <>
      <Unread count={unread} />
      <div className="database-tools">
        <SearchField text={text} set={setText} />
        <span className="muted" role="status">{wanted.empty ? '' : `${formatCount(listed.length)} of `}{formatCount(messages.length)} messages, {formatCount(signals)} signals</span>
      </div>
      <div className="database-view">
        {listed.length ? (
          <RowList label="Messages" count={listed.length} selected={at} pick={(i) => setChosen(listed[i]!.number)}
            columns={[{ title: 'ID', width: '96px' }, { title: 'Message', width: '1fr' }, { title: 'Bytes', width: '40px', right: true }, { title: 'Cycle', width: '56px', right: true, hint: 'Cycle time in ms' }, { title: 'Signals', width: '48px', right: true }]}
            cells={(i) => { const m = listed[i]!; return [messageId(of.bus, m), <span title={m.containers.length ? `${m.name}, in ${m.containers.join(', ')}` : m.name}>{m.name}{m.containers.length > 0 && <span className="muted"> in {m.containers.join(', ')}</span>}</span>, m.length, m.cycle_ms ?? '', m.signals.length] }} />
        ) : <p className="empty">No message matches.</p>}
        {listed[at] && <Details of={of} number={listed[at].number} found={wanted} />}
      </div>
    </>
  )
}

type Tab = 'signals' | 'bits'
const TABS: { id: Tab; name: string }[] = [{ id: 'signals', name: 'Signals' }, { id: 'bits', name: 'Bit layout' }]

/** A tab for messages of the other file. It is chosen from outside, to stay when another message is shown. */
export interface MoreTab { name: string; open: boolean; show: (open: boolean) => void; content: ReactNode }

/** Everything that the file says about one message. `head` is on the right of its name, and `note` below. */
export function Details({ of, number, found, head, note, more, below }: { of: BusChoice; number: number; found?: Search; head?: ReactNode; note?: ReactNode; more?: MoreTab; below?: ReactNode }) {
  const message = useQuery(messageQuery(of, number))
  const [tab, setTab] = useState<Tab>('signals')
  if (message.error) return <Notice tone="error">{message.error.message}</Notice>
  const m = message.data
  if (!m) return <section className="database-details"><Spinner label="Loading" /></section>
  const tabs: { id: Tab | 'more'; name: string }[] = [...(m.signals.length || more ? TABS : []), ...(more ? [{ id: 'more' as const, name: more.name }] : [])]
  const at = more?.open ? 'more' : tab
  return (
    <section className="database-details">
      <div className="detail-head"><h3>{m.name}</h3><span className="muted">{messageId(of.bus, m)}</span><span className="spacer" />{head}</div>
      {note}
      <Facts m={m} />
      {tabs.length > 0 && <Tabs label="Details" tabs={tabs} chosen={at} choose={(to) => { more?.show(to === 'more'); if (to !== 'more') setTab(to) }} />}
      {at === 'more' ? more!.content : !m.signals.length ? <p className="muted">This message has no signals of its own.</p> : (tab === 'signals' ? <SignalTable signals={m.signals} found={found} /> : <BitLayouts sides={[{ message: m }]} />)}
      {below}
    </section>
  )
}

const FACTS = ['length', 'cycle_ms', 'repetition', 'send_type', 'senders', 'protection', 'comment'] as const

function Facts({ m }: { m: DatabaseMessage }) {
  return (
    <dl>
      {m.containers.length > 0 && <div><dt>{nameOf('containers', false)}</dt><dd>{m.containers.join(', ')}</dd></div>}
      {FACTS.map((what) => m[what] !== null && <div key={what}><dt>{nameOf(what, false)}</dt><dd>{valueText(what, m[what])}</dd></div>)}
      {m.fd && <div><dt>CAN FD</dt><dd>Yes</dd></div>}
    </dl>
  )
}

export const COLUMNS = ['multiplexer', 'start', 'length', 'byte_order', 'type', 'factor', 'offset', 'unit', 'values', 'minimum', 'maximum', 'initial', 'receivers', 'comment'] as const
export const RIGHT = new Set<string>(['start', 'length', 'factor', 'offset', 'minimum', 'maximum', 'initial'])
const TITLES: Record<string, string> = { start: 'Start', length: 'Bits' }
export const titleOf = (what: string) => TITLES[what] ?? nameOf(what, true)

export function cellText(s: DatabaseSignal, what: (typeof COLUMNS)[number]): string {
  if (what === 'values') return Object.entries(s.values).map(([k, v]) => `${k} = ${v}`).join(', ')
  return s[what] === null ? '' : valueText(what, s[what])
}

/** Only with the columns that say something. */
function SignalTable({ signals, found }: { signals: DatabaseSignal[]; found?: Search }) {
  const columns = COLUMNS.filter((what) => signals.some((s) => cellText(s, what)))
  return (
    <div className="table-scroll">
      <table className="data-table">
        <thead><tr><th>Signal</th>{columns.map((what) => <th key={what} className={RIGHT.has(what) ? 'right' : ''}>{titleOf(what)}</th>)}</tr></thead>
        <tbody>
          {signals.map((s) => (
            <tr key={s.name} className={found && !found.empty && found.test({ name: s.name }) ? 'active' : ''}>
              <td>{s.name}</td>
              {columns.map((what) => { const text = cellText(s, what); return <td key={what} className={RIGHT.has(what) ? 'right number' : 'long'} title={text.length > 30 ? text : undefined}>{text}</td> })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
