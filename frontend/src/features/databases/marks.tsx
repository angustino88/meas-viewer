import type { Importance, MessageDifference } from '../../api/types'
import { alikeText, LEVEL, PROBABLY, STATUS, type Status } from './compare'

export const Dot = ({ level }: { level: Importance }) => <i className={`level ${level}`} title={LEVEL[level].name} aria-hidden="true" />
export const Level = ({ level }: { level: Importance }) => <><Dot level={level} /><span className="sr-only">{LEVEL[level].name}</span></>
export const Mark = ({ status }: { status: Status }) => <span className={`tag difference ${status}`}>{STATUS[status]}</span>
export const Probably = () => <span className="tag difference unsure" title="The name and the ID or position differ, but nearly all other properties match. Please verify.">{PROBABLY}</span>

/** Why two messages with other names are compared, and how much of their signals is the same. */
export const Alike = ({ of: { sure, by_hand, alike } }: { of: MessageDifference }) => (
  <>
    {by_hand ? <span className="tag difference" title="These two messages were matched manually">Chosen by hand</span> : !sure && <Probably />}
    {alike !== null && <span className="muted" title="How much of the signals is the same: their names, places, factors and units">{alikeText(alike)} alike</span>}
  </>
)
