import { type ReactNode, useState } from 'react'
import { copyText } from '../../shared/clipboard'
import { Popup } from '../../shared/Popup'
import { Icon, IconButton, Spinner } from '../../shared/ui'
import { useLayout } from '../workspace/shortcuts'
import { answerTo, callAll, follow, leaveLive, stay, stopAsking, takeControl } from './engine'
import { Avatar, personStyle } from './Person'
import { personColors } from './people'
import { leads, showPointers, useLive, usePointers } from './state'

/** Who works together here, who has control, and what this person can do. `pointing`: the others can be shown a place with Alt+click. */
export function LiveBar({ pointing = false }: { pointing?: boolean }) {
  const live = useLive()
  const { people, client, following, connected, before, room, called } = live
  const { shown } = usePointers()
  const [link, setLink] = useState<string | null>(null) // when it could not be copied
  const [giving, setGiving] = useState(false)
  const own = leads(live)
  const colors = personColors(people.map((p) => p.name))
  const leader = people.find((p) => p.client === live.leader)
  const me = people.find((p) => p.client === client)
  const others = people.filter((p) => p.client !== client)
  const asking = own ? others.filter((p) => p.asks) : []
  const returns = !!before?.room.startsWith('measurements/') // a comparison stays as it is
  const waiting = !!leader && !own && !!me?.asks
  const state = !connected ? 'The connection is lost. Trying again.'
    : own ? (others.length ? `The others see what you do${pointing ? '. Alt+click in the graph shows them a place' : ''}` : 'Nobody else is here yet. Copy the link and send it to them.')
    : waiting ? (me.may_take ? `${leader.name} does not answer` : `Waiting for ${leader.name} to give you control`)
    : !following ? 'You are working alone. The others do not see what you do'
    : leader ? `You see what ${leader.name} does`
    : 'Nobody has control'
  const copy = async () => {
    if (await copyText(location.href)) useLayout.setState({ toast: 'Link copied' })
    else setLink(location.href)
  }
  return (
    <>
      <section className={`live-bar ${connected ? '' : 'lost'}`} aria-label="Collaborate">
        <b className="tag live"><Icon name={connected ? 'live' : 'offline'} size={14} /> Collaborate</b>
        {room === null ? <Spinner label="Joining" /> : (
          <>
            <ul>
              {people.map((p) => (
                <li key={p.client} className={`person ${p.client === live.leader ? 'leads' : p.following ? '' : 'away'}`} style={personStyle(colors.get(p.name))}>
                  <Avatar name={p.name} color={colors.get(p.name)} />{p.name}{p.client === client && ' (you)'}
                  {p.client === live.leader ? <span className="muted"> has control</span> : p.asks ? <span className="muted"> asks for control</span> : !p.following && <span className="muted"> works alone</span>}
                </li>
              ))}
            </ul>
            <span className={!connected ? 'error-text' : own || following || waiting ? 'muted' : 'alone'} role="status">{state}</span>
          </>
        )}
        <span className="spacer" />
        {link && <input readOnly aria-label="Link to this session" value={link} onFocus={(e) => e.target.select()} />}
        {room !== null && (
          <>
            {!own && !following && <button type="button" className="primary" title="Show the same as the others again" onClick={follow}>{leader ? `Follow ${leader.name}` : 'Follow again'}</button>}
            {!own && !leader && <button type="button" title="The others then see what you see and do" onClick={takeControl}>Take control</button>}
            {!own && leader && !waiting && <button type="button" title={`The others then see what you see and do. ${leader.name} is asked first`} onClick={takeControl}>Ask for control</button>}
            {waiting && me.may_take && <button type="button" className="primary" onClick={takeControl}>Take control</button>}
            {waiting && <button type="button" onClick={stopAsking}>Do not ask any more</button>}
            {own && others.some((p) => !p.following) && <button type="button" title="Asks those who work alone to look at what you show" onClick={callAll}>Call everybody</button>}
            {own && others.length > 0 && (
              <Popup open={giving} onClose={() => setGiving(false)} width={240} button={<button type="button" aria-expanded={giving} title="Somebody else shows something" onClick={() => setGiving(!giving)}>Give control</button>}>
                <div className="give-control">{others.map((p) => <button key={p.client} type="button" onClick={() => { setGiving(false); answerTo(p.client, true) }}><Avatar name={p.name} color={colors.get(p.name)} />{p.name}</button>)}</div>
              </Popup>
            )}
            {others.length > 0 && <IconButton icon={shown ? 'eye' : 'eyeOff'} label={shown ? 'Hide where the others are' : 'Show where the others are'} aria-pressed={shown} onClick={() => showPointers(!shown)} />}
          </>
        )}
        <button type="button" title="For everyone who can open this" onClick={() => void copy()}><Icon name="copy" /> Copy link</button>
        {returns && <button type="button" title="Leave the others, and go on with what you see now" onClick={() => leaveLive(true)}>Leave with this view</button>}
        <button type="button" title={returns ? 'Leave the others. Your own view comes back' : 'Leave the others'} onClick={() => leaveLive()}>Leave</button>
      </section>
      {asking.map((p) => (
        <Question key={p.client} color={colors.get(p.name)} name={p.name} text="asks for control">
          <button type="button" className="primary" onClick={() => answerTo(p.client, true)}>Give control</button>
          <button type="button" onClick={() => answerTo(p.client, false)}>Not now</button>
        </Question>
      ))}
      {called && leader && (
        <Question color={colors.get(leader.name)} name={leader.name} text="asks you to look">
          <button type="button" className="primary" onClick={follow}>Follow</button>
          <button type="button" onClick={stay}>Go on alone</button>
        </Question>
      )}
    </>
  )
}

/** Below the bar, over the whole width, because somebody waits for the answer. */
const Question = ({ color, name, text, children }: { color: string | undefined; name: string; text: string; children: ReactNode }) => (
  <div className="live-question" role="alert" style={personStyle(color)}><Avatar name={name} color={color} /><span><b>{name}</b> {text}</span>{children}</div>
)
