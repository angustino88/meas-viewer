import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import { useDebounced } from '../workspace/data'
import { Marks } from './KnowledgeDialog'

const PAUSE = 600 // ms after the last letter

/**
 * Rules and terms of the knowledge that say nearly the same as a new one, or the opposite. A person compares them before it is saved: the
 * assistant would be told both. `open`: null where something that was typed would be lost. `without`: the entry that is changed
 */
export function Similar({ workspace, title, text, open, without }: { workspace: string; title: string; text: string; open: ((id: string) => void) | null; without?: string }) {
  const typed = useDebounced(`${title.trim()}\n${text.trim()}`, PAUSE)
  const [name = '', ...lines] = typed.split('\n')
  const { data } = useQuery({
    queryKey: ['knowledge', workspace, 'similar', typed, without], queryFn: () => api.similarEntries(workspace, { title: name, text: lines.join('\n'), without }),
    enabled: !!typed.trim(), placeholderData: (before) => before, // else it jumps while somebody types
  })
  if (!data?.length || !typed.trim()) return null
  return (
    <div className="similar-entries">
      <p><b>Similar in the knowledge.</b> <span className="muted">Is it there already, or does it say something else?</span></p>
      {data.map((x) => (
        <div key={x.id}>
          {open ? <button type="button" className="link" title="Read it" onClick={() => open(x.id)}>{x.title}</button> : <b>{x.title}</b>} <span className="tag">{x.kind === 'term' ? 'Term' : 'Rule'}</span> <Marks of={x} />
          <span className="lines">{x.details.text}</span>
        </div>
      ))}
    </div>
  )
}
