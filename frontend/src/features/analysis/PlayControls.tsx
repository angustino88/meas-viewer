import { IconButton } from '../../shared/ui'
import { hint } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { SPEEDS, togglePlay, usePlay } from './play'

export function PlayButton() {
  const playing = usePlay((s) => s.playing)
  const ready = useWorkspace((s) => !!s.full)
  return <IconButton icon={playing ? 'pause' : 'play'} className={`play-button ${playing ? 'on' : ''}`} label={hint('play')} aria-pressed={playing} disabled={!ready} onClick={togglePlay} />
}

/** One speed for the graph and the vehicle, because both show the same P1. */
export function PlaySpeed() {
  const speed = usePlay((s) => s.speed)
  return (
    <select className="play-speed" aria-label="Speed of playing" title="Speed of playing. 1× is as fast as it was recorded" value={speed} onChange={(e) => usePlay.setState({ speed: Number(e.target.value) })}>
      {SPEEDS.map((s) => <option key={s} value={s}>{s}×</option>)}
    </select>
  )
}
