import type { CSSProperties } from 'react'
import { initials } from './people'

/** For everything that belongs to one person: the styles use it as `--person`. */
export const personStyle = (color: string | undefined) => ({ '--person': color }) as CSSProperties

export const Avatar = ({ name, color }: { name: string; color?: string }) => <i className="avatar" style={personStyle(color)} aria-hidden="true">{initials(name)}</i>
