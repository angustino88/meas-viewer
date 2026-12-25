import type { Importance } from '../../api/types'
import { LEVEL, PROBABLY, STATUS, type Status } from './compare'

export const Dot = ({ level }: { level: Importance }) => <i className={`level ${level}`} title={LEVEL[level].name} aria-hidden="true" />
export const Level = ({ level }: { level: Importance }) => <><Dot level={level} /><span className="sr-only">{LEVEL[level].name}</span></>
export const Mark = ({ status }: { status: Status }) => <span className={`tag difference ${status}`}>{STATUS[status]}</span>
export const Probably = () => <span className="tag difference unsure" title="The name and the ID or place are not the same, but nearly everything else is. Check it.">{PROBABLY}</span>
