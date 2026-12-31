import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import { fitText, SAYS } from './fit'
import './connections.css'

/** How well a solved case fits to the open recording, with the reasons. The server counts it, without
 *  an AI. `entry`: with “hub-” before the ID if it is of another team */
export function Fit({ recording, entry, short = false }: { recording: string; entry: string; short?: boolean }) {
  const { data } = useQuery({ queryKey: ['knowledge', 'fit', recording, entry], queryFn: () => api.howItFits(recording, entry), staleTime: 0, retry: false })
  if (!data) return null
  if (short) return <p><span className="muted">Does it fit?</span> {fitText(data)}</p>
  return (
    <section className="fit" aria-label="How well it fits to this recording">
      <h4 className="muted small">How well it fits to this recording</h4>
      <ul>{data.map((x) => (
        <li key={x.about}>{x.about}: <b className={x.says === 'other' ? 'error-text' : x.says === 'unknown' ? 'muted' : ''}>{SAYS[x.says]}</b> <span className="muted small">· {x.text}</span></li>
      ))}</ul>
      <p className="muted small">What is not known does not speak for the case. It is no proof that the cause is the same.</p>
    </section>
  )
}
