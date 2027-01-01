import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { Group } from '../../api/types'
import { Icon, IconButton } from '../../shared/ui'
import { useAi } from '../analysis/ai'
import { howOften } from '../checks/checks'
import { useSpaces } from '../spaces/spaces'
import { useHiddenNotes } from '../workspace/notes'
import { useLayout } from '../workspace/shortcuts'
import { useAssistant } from './assistant'
import { Fit } from './Fit'
import { KnowledgeDialog, showPattern } from './KnowledgeDialog'

const FEW = 2 // cases that are shown at first

/** Solved cases whose pattern is in the open recording. Meadas finds them by itself, without an AI. */
export function KnownProblems({ measurementId, workspace, groups, mine }: { measurementId: string; workspace: string; groups: Group[]; mine: boolean }) {
  const { data } = useQuery({
    queryKey: ['knowledge', 'found', measurementId], queryFn: () => api.knownProblems(measurementId), staleTime: 0,
    refetchInterval: (q) => (q.state.data?.checking ? 3000 : false),
  })
  const found = data?.found ?? []
  const [hidden, setHidden] = useHiddenNotes(`known ${measurementId}`, found.map((x) => x.entry.id))
  const [all, setAll] = useState(false)
  const [reading, setReading] = useState<string | null>(null)
  const available = useAi()
  const name = useSpaces().data?.find((w) => w.id === workspace)?.name ?? 'this workspace'
  if (!found.length) return null
  const count = found.length === 1 ? 'a known problem' : `${found.length} known problems`
  const ask = (title: string) => {
    useAssistant.setState({ shown: null, question: `Does this recording have the same problem as the case “${title}”, and does its cause fit here too?` })
    useLayout.setState({ bottom: 'assistant' })
  }
  return (
    <>
      {hidden ? <button type="button" className="known-hidden small" onClick={() => setHidden(false)}><Icon name="book" size={14} /> Show {count}</button> : (
        <section className="known-problems" aria-label="Known problems">
          <header>
            <Icon name="book" /><b>This recording has the pattern of {count}.</b> <span className="muted">Please check whether the cause is the same.</span>
            <IconButton icon="close" label="Hide the known problems" onClick={() => setHidden(true)} />
          </header>
          <ul>
            {found.slice(0, all ? undefined : FEW).map(({ entry, ...times }) => (
              <li key={entry.id}>
                <div>
                  <b>{entry.title}</b> <span className="muted small">{howOften(times)}</span>
                  <p><span className="muted">Cause:</span> {entry.details.cause}</p>
                  {entry.details.fix && <p><span className="muted">Fix:</span> {entry.details.fix}</p>}
                  <Fit recording={measurementId} entry={entry.id} short />
                  {entry.details.lesson && <p><span className="muted">Lesson learned:</span> {entry.details.lesson}</p>}
                </div>
                <span className="known-links">
                  <button type="button" title="Search for the pattern in the panel Events" onClick={() => showPattern(entry.pattern!, groups)}>Show</button>
                  <button type="button" onClick={() => setReading(entry.id)}>Read case</button>
                  {available && <button type="button" title="Writes the question. You can change it before you ask" onClick={() => ask(entry.title)}>Ask the assistant</button>}
                </span>
              </li>
            ))}
          </ul>
          {found.length > FEW && <button type="button" className="link small" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show ${found.length - FEW} more`}</button>}
        </section>
      )}
      <KnowledgeDialog space={{ id: workspace, name }} edit={mine} open={!!reading} onClose={() => setReading(null)} start={reading ? { show: 'entry', id: reading } : undefined} recording={measurementId} groups={groups} />
    </>
  )
}
