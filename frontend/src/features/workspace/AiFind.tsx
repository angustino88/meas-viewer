import { useState } from 'react'
import { formatCount } from '../../shared/format'
import { IconButton } from '../../shared/ui'
import { itemsOf, missedOf, useAiWhere, useDescribed } from '../analysis/ai'
import { AiWaiting } from '../analysis/AiWaiting'
import { AiWhere } from '../analysis/AiWhere'
import { usable } from './compare'
import type { Item } from './rows'
import { useWorkspace } from './store'

/** Below the search of the signal list: the same text as a question to the AI. Its answer stays until it is closed. */
export function AiFind({ measurementId, recording, text, items }: { measurementId: string; recording: string | null; text: string; items: Item[] }) {
  const ask = useDescribed(measurementId)
  const where = useAiWhere((s) => s.where.trim())
  const [limits, setLimits] = useState(false)
  const plotted = useWorkspace((s) => s.signals)
  const { add, remove } = useWorkspace.getState()
  const found = ask.data && itemsOf(ask.data.found, items)
  const missed = ask.data && missedOf(ask.data)
  return (
    <>
      {text.trim() && (
        <div className="ai-find">
          <button type="button" disabled={ask.isPending} onClick={() => ask.mutate(text)}
            title="Describe the signal in your own words, in any language, such as “how hard the driver brakes”. This text and the names, messages, units, comments and states of the signals are sent to the AI of this server, but no samples">Ask the AI</button>
          <button type="button" className="link small" aria-expanded={limits} title="Choose which messages and channels the AI may see" onClick={() => setLimits(!limits)}>{where ? `in ${where}` : 'in all messages'}</button>
          {limits && <AiWhere disabled={ask.isPending} />}
        </div>
      )}
      {!ask.isIdle && (
        <div className="ai-answer" role="status">
          <div>
            <b title={ask.variables}>AI: {ask.variables.trim()}</b>
            {!ask.isPending && <IconButton icon="close" label="Close the answer of the AI" onClick={ask.reset} />}
          </div>
          {ask.isPending && <AiWaiting>The AI looks for signals</AiWaiting>}
          {ask.error && <p className="error-text">{ask.error.message}</p>}
          {found && !found.length && !!ask.data.of && <p className="muted small">The AI has found nothing that fits. Try other words.</p>}
          {!!found?.length && (
            <ul>
              {found.map(({ item: { signal, group }, why, alike }) => {
                const active = !!plotted[signal.id]
                return (
                  <li key={signal.id}>
                    <span className="what" title={`${signal.name}\n${group.name}${group.source && ` · ${group.source}`}${signal.comment && `\n${signal.comment}`}${signal.origin ? `\nFrom ${signal.origin}` : ''}`}><span className="name">{signal.name}</span> <span className="muted small">{signal.unit} {group.name}</span></span>
                    {usable(signal, group) && <IconButton icon={active ? 'close' : 'plus'} label={active ? `Remove ${signal.name} from the graph` : `Add ${signal.name} to the graph`} onClick={() => (active ? remove(signal.id) : add(signal, group, undefined, recording))} />}
                    <span className="why muted small">{why}{alike > 1 && ` (one of ${formatCount(alike)} that only differ in a number)`}</span>
                  </li>
                )
              })}
            </ul>
          )}
          {!!found?.length && <p className="muted small">The AI can be wrong, so please check them.</p>}
          {missed && <p className="muted small">{missed}</p>}
        </div>
      )}
    </>
  )
}
