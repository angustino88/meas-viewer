import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { api } from '../../api/client'
import type { Measurement } from '../../api/types'
import { Popup } from '../../shared/Popup'
import { Icon } from '../../shared/ui'
import { useSpaces } from '../spaces/spaces'
import { hint, run, useLayout } from '../workspace/shortcuts'
import { joinLive } from './live'
import { Avatar } from './Person'
import { personColors } from './people'

/** Starts a live session of the open recording, or joins the one that others have started. */
export function LiveMenu({ m }: { m: Measurement }) {
  const open = useLayout((s) => s.live)
  const { data: names = [], error, isFetching, refetch } = useQuery({ queryKey: ['live', m.id], queryFn: () => api.live(m.id), refetchInterval: 15_000, staleTime: 0 })
  useEffect(() => { if (open) void refetch() }, [open, refetch]) // somebody could have come or gone since the last time
  const space = useSpaces().data?.find((w) => w.id === m.workspace_id)
  const colors = personColors(names)
  const alone = space?.mine && !space.members && !m.shared
  return (
    <Popup open={open} onClose={() => useLayout.setState({ live: false })} width={320} button={
      <button type="button" className={names.length ? 'is-live' : ''} aria-expanded={open} title={names.length ? `${names.join(', ')} ${names.length === 1 ? 'is' : 'are'} looking at this recording together. Click to join` : hint('live')} onClick={() => run('live')}><Icon name="live" /> Live{names.length > 0 && <span className="tag">{names.length}</span>}</button>
    }>
      <div className="live-menu">
        {names.length > 0 ? (
          <>
            <p>In the live session of this recording:</p>
            <ul>{names.map((name, i) => <li key={i}><Avatar name={name} color={colors.get(name)} /><b>{name}</b></li>)}</ul>
          </>
        )
          : <p>Look for a problem together: everyone in the live session sees the same signals, time, probes and panels, and where the others point.</p>}
        {alone && <p className="muted small">Only you can open this recording. Share its workspace first, so that others can join.</p>}
        {error && <p className="error-text" role="alert">{error.message}</p>}
        <button type="button" className="primary" disabled={isFetching} onClick={() => joinLive(m.id)}>{names.length ? 'Join' : 'Start live session'}</button>
        {names.length > 0 && <p className="muted small">Your own view comes back when you leave.</p>}
      </div>
    </Popup>
  )
}
