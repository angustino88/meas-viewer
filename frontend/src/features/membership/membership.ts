import type { Membership, UserRole } from '../../api/types'

export const ROLES: Record<UserRole, string> = { visitor: 'Visitor', member: 'Member', admin: 'Administrator' }
export const LIMIT = { visitor: 'visitor_bytes', member: 'member_bytes', admin: 'admin_bytes' } as const satisfies Record<UserRole, keyof Membership>

/** What the button next to the name says. Members have none. */
export const buttonText = ({ role, request }: Pick<Membership, 'role' | 'request'>) =>
  role !== 'visitor' ? null : request?.state === 'waiting' ? 'Membership requested' : 'Become a member'

/** An answer that the person has not read yet, as long as it still holds. */
export function newAnswer({ role, request }: Pick<Membership, 'role' | 'request'>): 'approved' | 'declined' | null {
  if (!request?.unseen || request.state === 'waiting') return null
  return (request.state === 'approved') === (role !== 'visitor') ? request.state : null
}
