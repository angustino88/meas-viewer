import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { BusRule, CheckItem, CheckResult, FindingKind, Measurement } from '../../api/types'
import { Popup } from '../../shared/Popup'
import { Icon, type IconName, Spinner } from '../../shared/ui'
import { useBus } from '../analysis/bus'
import { applyPanels } from '../workspace/panels'
import { openWith } from '../workspace/session'
import { useLayout } from '../workspace/shortcuts'
import { outcome, searchPanels, summary, type Tone } from './checks'

const ICONS: Record<Exclude<Tone, 'busy'>, IconName> = { passed: 'check', failed: 'close', unknown: 'warning' }
const TONES = { PASSED: 'passed', FAILED: 'failed', UNKNOWN: 'unknown' } as const

/** Pass or fail in the list of files, and on a click why. `refresh` reads the list again. */
export function CheckCell({ m, result, refresh }: { m: Measurement; result: CheckResult; refresh: () => void }) {
  const [open, setOpen] = useState(false)
  const again = useMutation({ mutationFn: () => api.bulk([m.id], 'check'), onSettled: refresh })
  const { tone, text } = summary(result)
  if (tone === 'busy') return <Spinner label={text} />
  return (
    <Popup open={open} onClose={() => setOpen(false)} width={430} button={
      <button type="button" className={`check-result ${tone}`} aria-expanded={open} title="What was checked" onClick={() => setOpen(!open)}>
        <Icon name={ICONS[tone]} size={14} />{text}{result.stale && <span className="muted small">outdated</span>}
      </button>
    }>
      <div className="check-items">
        <ul>{result.items.map((item, i) => <Item key={i} m={m} item={item} />)}</ul>
        <footer>
          <span className="muted small">{result.stale ? 'The checks were changed since then.' : result.checked_at && `Checked ${new Date(result.checked_at).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })}`}</span>
          {m.mine && <button type="button" disabled={again.isPending} onClick={() => again.mutate()}>Check again</button>}
        </footer>
        {again.error && <p className="error-text" role="alert">{again.error.message}</p>}
      </div>
    </Popup>
  )
}

function Item({ m, item }: { m: Measurement; item: CheckItem }) {
  const show = useMutation({ mutationFn: () => showItem(m, item) })
  const tone = TONES[item.state]
  return (
    <li>
      <span className={`check-result ${tone}`}><Icon name={ICONS[tone]} size={14} /><span className="sr-only">{summary({ state: item.state, items: [], stale: false, checked_at: null }).text}</span></span>
      <div><b>{item.kind === 'job' ? 'The checks stopped' : item.name}</b><div className="muted small">{outcome(item)}</div></div>
      {item.kind !== 'job' && !item.problem && <button type="button" disabled={show.isPending} onClick={() => show.mutate()}>Show</button>}
      {show.error && <p className="error-text small" role="alert">{show.error.message}</p>}
    </li>
  )
}

/** Opens the recording at the place where the user sees the same: in the bus health, or as a search for events. */
async function showItem(m: Measurement, item: CheckItem) {
  if (item.kind === 'bus') return showBus(m.id, item)
  if (item.kind !== 'search') return
  const check = (await api.checks(m.workspace_id!)).searches.find((x) => x.id === item.id)
  if (!check) throw new Error('This check was deleted.')
  openWith(m.id, (groups) => {
    const missing = applyPanels(searchPanels(check), groups)
    if (missing.length) useLayout.setState({ notice: `Not found: ${missing.join(', ')}.` })
  })
}

function showBus(id: string, { counts, limit }: { counts: Partial<Record<FindingKind, number>>; limit: BusRule['limit'] }) {
  const kinds = Object.keys(counts) as FindingKind[]
  openWith(id, (groups) => {
    applyPanels({ bottom: 'bus', bus: { view: 'findings', search: '', kind: kinds.length === 1 ? kinds[0]! : null, channel: null, rates: useBus.getState().rates } }, groups)
    useBus.setState({ limit }) // only for now, so that the user sees the same findings
  })
}
