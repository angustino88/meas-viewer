import { useState } from 'react'
import { copyText } from '../../shared/clipboard'
import { Icon, Spinner } from '../../shared/ui'
import { useLayout } from '../workspace/shortcuts'
import { follow, leaveLive, takeControl } from './live'
import { Avatar, personStyle } from './Person'
import { personColors } from './people'
import { leads, useLive } from './state'

/** Who takes part, who has control, and what this person can do. */
export function LiveBar() {
  const live = useLive()
  const { people, client, following, connected, before, recording } = live
  const [link, setLink] = useState<string | null>(null) // when it could not be copied
  const own = leads(live)
  const colors = personColors(people.map((p) => p.name))
  const leader = people.find((p) => p.client === live.leader)
  const state = !connected ? 'The connection is lost. Trying again.'
    : own ? (people.length > 1 ? 'The others see what you do. Alt+click in the graph shows them a place' : 'Nobody else is here yet. Copy the link and send it to them.')
    : !following ? 'You are looking around alone'
    : leader ? `You see what ${leader.name} does`
    : 'Nobody has control'
  const copy = async () => {
    if (await copyText(location.href)) useLayout.setState({ toast: 'Link copied' })
    else setLink(location.href)
  }
  return (
    <section className={`live-bar ${connected ? '' : 'lost'}`} aria-label="Live session">
      <b className="tag live" title="Alt+click in the graph shows the others a place for some seconds"><Icon name={connected ? 'live' : 'offline'} size={14} /> Live</b>
      {recording === null ? <Spinner label="Joining" /> : (
        <>
          <ul>
            {people.map((p) => (
              <li key={p.client} className={`person ${p.client === live.leader ? 'leads' : p.following ? '' : 'away'}`} style={personStyle(colors.get(p.name))}>
                <Avatar name={p.name} color={colors.get(p.name)} />{p.name}{p.client === client && ' (you)'}
                {p.client === live.leader ? <span className="muted"> has control</span> : !p.following && <span className="muted"> looks around</span>}
              </li>
            ))}
          </ul>
          <span className={!connected ? 'error-text' : own || following ? 'muted' : 'alone'} role="status">{state}</span>
        </>
      )}
      <span className="spacer" />
      {link && <input readOnly aria-label="Link to this live session" value={link} onFocus={(e) => e.target.select()} />}
      {recording !== null && !own && !following && <button type="button" className="primary" title="Show the same as the others again" onClick={follow}>{leader ? `Follow ${leader.name}` : 'Follow again'}</button>}
      {recording !== null && !own && <button type="button" title="The others then see what you see and do" onClick={takeControl}>Take control</button>}
      <button type="button" title="For everyone who can open this recording" onClick={() => void copy()}><Icon name="copy" /> Copy link</button>
      {before && <button type="button" title="Leave the live session, and go on with what you see now" onClick={() => leaveLive(true)}>Leave with this view</button>}
      <button type="button" title={before ? 'Leave the live session. Your own view comes back' : 'Leave the live session'} onClick={() => leaveLive()}>Leave</button>
    </section>
  )
}
