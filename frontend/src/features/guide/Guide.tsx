import { Fragment } from 'react'
import { Dialog, Icon } from '../../shared/ui'
import { useLayout } from '../workspace/shortcuts'
import { TOPICS } from './topics'

/** How to do the most common tasks, with numbered pictures. On the page with all files there is no recording. */
export function Guide({ recording }: { recording?: { canLog: boolean } }) {
  const id = useLayout((s) => s.guide)
  const show = (guide: string | null) => useLayout.setState({ guide })
  const at = Math.max(TOPICS.findIndex((t) => t.id === id), 0)
  const topic = TOPICS[at]!
  const next = TOPICS[at + 1]
  const canOpen = topic.open && recording && (recording.canLog || !topic.canLogOnly)
  return (
    <Dialog title="Guide" className="guide" open={id !== null} onClose={() => show(null)}>
      <div className="guide-body">
        <nav aria-label="Topics">
          {TOPICS.map((t) => <button key={t.id} type="button" aria-current={t === topic} onClick={() => show(t.id)}>{t.title}{t.canLogOnly && <small>Bus log</small>}</button>)}
        </nav>
        <article key={topic.id}>
          <h3>{topic.title}</h3>
          <ol>{topic.steps.map((x) => <li key={x}><span><Text>{x}</Text></span></li>)}</ol>
          <a href={topic.picture} target="_blank" rel="noreferrer" title="Open the picture in full size"><img src={topic.picture} width={1120} height={630} alt={`The steps of “${topic.title}” on the screen`} /></a>
          <ul>{topic.tips.map((x) => <li key={x}><Text>{x}</Text></li>)}</ul>
          <footer>
            {canOpen ? <button type="button" onClick={() => { show(null); topic.open!.run() }}>{topic.open!.label}</button> : null}
            <span className="spacer" />
            <a className="button" href={`#/manual/${topic.manual}`} target="_blank" title="The chapter about it, in a new tab"><Icon name="book" /> More in the manual</a>
            {next && <button type="button" className="primary" onClick={() => show(next.id)}>Next: {next.title}</button>}
          </footer>
        </article>
      </div>
    </Dialog>
  )
}

/** **Bold** and `keys` in a text. */
const Text = ({ children }: { children: string }) => (
  <>{children.split(/(\*\*.+?\*\*|`.+?`)/).map((part, i) => (
    <Fragment key={i}>{part.startsWith('**') ? <b>{part.slice(2, -2)}</b> : part.startsWith('`') ? <kbd>{part.slice(1, -1)}</kbd> : part}</Fragment>
  ))}</>
)
