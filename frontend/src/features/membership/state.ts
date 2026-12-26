import { useQuery } from '@tanstack/react-query'
import { create } from 'zustand'
import { api } from '../../api/client'
import type { Feature } from '../../api/types'
import { useMe } from '../login/Login'
import type { Why } from './membership'

/** Whether this person can use something that is not for everybody. The server decides again each time. */
export const useMay = (feature: Feature) => useMe().data?.user.features.includes(feature) ?? false

const LOOK = 30_000 // ms
/** A visitor may become a member at any moment. The others only look again when they come back to this page. */
export const useMembership = () => useQuery({
  queryKey: ['membership'], queryFn: api.membership, staleTime: LOOK, refetchOnWindowFocus: true,
  refetchInterval: (q) => (q.state.data?.role === 'visitor' ? LOOK : false),
})

/** For administrators: who asks for the membership. */
export const useRequests = (enabled = true) => useQuery({ queryKey: ['membership-requests'], queryFn: api.membershipRequests, refetchInterval: LOOK, staleTime: 0, enabled })

/** The window is there once, over all pages. */
export const useMembershipDialog = create<{ open: boolean; why: Why | null }>()(() => ({ open: false, why: null }))
export const openMembership = (why: Why | null = null) => useMembershipDialog.setState({ open: true, why })
export const closeMembership = () => useMembershipDialog.setState({ open: false })
/** The address that e-mails and notifications link to. */
export const MEMBERSHIP = '#/membership'

const KEY = 'membership-card', MONTH = 30 * 86_400_000
const closedAt = () => { try { return Number(localStorage.getItem(KEY)) || 0 } catch { return 0 } }
/** Whether the card for visitors is closed in this browser. */
export const useCard = create<{ hidden: boolean; hide: () => void }>()((set) => ({
  hidden: Date.now() - closedAt() < MONTH,
  hide: () => {
    try { localStorage.setItem(KEY, String(Date.now())) } catch { /* storage full or not available */ }
    set({ hidden: true })
  },
}))
