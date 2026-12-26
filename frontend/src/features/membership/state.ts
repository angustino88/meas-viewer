import { useQuery } from '@tanstack/react-query'
import { create } from 'zustand'
import { api } from '../../api/client'
import type { Feature } from '../../api/types'
import { useMe } from '../login/Login'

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
export const useMembershipDialog = create<{ open: boolean }>()(() => ({ open: false }))
export const openMembership = () => useMembershipDialog.setState({ open: true })
export const closeMembership = () => useMembershipDialog.setState({ open: false })
