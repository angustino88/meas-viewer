import { useQuery } from '@tanstack/react-query'
import { type ReactNode, useEffect } from 'react'
import { api } from '../../api/client'
import type { Measurement } from '../../api/types'
import { Popup } from '../../shared/Popup'
import { Icon } from '../../shared/ui'
import { useSpaces } from '../spaces/spaces'
import { hint, run, useLayout } from '../workspace/shortcuts'
import { joinLive } from './live'
import { Avatar } from './Person'
import { personColors } from './people'

interface Props {
  names: string[] // who works together here already
  about: ReactNode // what people can do together
  alone: boolean // nobody else can open it
  open: boolean
  setOpen: (open: boolean) => void
  start: () => void
  busy: boolean
  error: Error | null
  shortcut?: string
  returns?: boolean // the own view comes back after it
}
/** Starts working together, or joins those who do so already. */
export function CollaborateMenu({ names, about, alone, open, setOpen, start, busy, error, shortcut, returns }: Props) {
  const colors = personColors(names)
  return (
    <Popup open={open} onClose={() => setOpen(false)} width={320} button={
      <button type="button" className={names.length ? 'is-live' : ''} aria-expanded={open} title={names.length ? `${names.join(', ')} ${names.length === 1 ? 'works' : 'work'} on this now. Click to join` : shortcut ?? 'Work on this together with others'} onClick={() => setOpen(!open)}><Icon name="live" /> Collaborate{names.length > 0 && <span className="tag">{names.length}</span>}</button>
    }>
      <div className="live-menu">
        {names.length > 0 ? (
          <>
            <p>These people work on it now:</p>
            <ul>{names.map((name, i) => <li key={i}><Avatar name={name} color={colors.get(name)} /><b>{name}</b></li>)}</ul>
          </>
        ) : <p>{about}</p>}
        {alone && <p className="muted small">Only you can open this. Share the workspace first, so that others can join.</p>}
        {error && <p className="error-text" role="alert">{error.message}</p>}
        <button type="button" className="primary" disabled={busy} onClick={start}>{names.length ? 'Join' : 'Start'}</button>
        {returns && names.length > 0 && <p className="muted small">Your own view comes back when you leave.</p>}
      </div>
    </Popup>
  )
}

/** For the open recording. */
export function LiveMenu({ m }: { m: Measurement }) {
  const open = useLayout((s) => s.live)
  const { data: names = [], error, isFetching, refetch } = useQuery({ queryKey: ['live', m.id], queryFn: () => api.live(m.id), refetchInterval: 15_000, staleTime: 0 })
  useEffect(() => { if (open) void refetch() }, [open, refetch]) // somebody could have come or gone since the last time
  const space = useSpaces().data?.find((w) => w.id === m.workspace_id)
  return <CollaborateMenu returns names={names} alone={!!space?.mine && !space.members && !m.shared} open={open} setOpen={(to) => { if (to) run('live'); else useLayout.setState({ live: false }) }} shortcut={hint('live')}
    start={() => joinLive(m.id)} busy={isFetching} error={error} about="Look for a problem together: everybody sees the same signals, time, probes and panels. One person has control, and the others can ask for it." />
}
