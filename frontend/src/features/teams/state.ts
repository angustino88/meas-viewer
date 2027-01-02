import { useQuery, useQueryClient } from '@tanstack/react-query'
import { create } from 'zustand'
import { api } from '../../api/client'
import type { Feature } from '../../api/types'
import { useMe } from '../login/Login'
import type { Why } from './teams'

/** Whether this person can use something that is not for everybody. The server decides again each time. */
export const useMay = (feature: Feature) => useMe().data?.user.features.includes(feature) ?? false

const LOOK = 30_000 // ms
/** Somebody without a team may get one at any moment, and managers get requests. The others only look again when they come back to this page. */
export const useMyTeam = () => useQuery({
  queryKey: ['my-team'], queryFn: api.myTeam, staleTime: LOOK, refetchOnWindowFocus: true,
  refetchInterval: (q) => (q.state.data && (!q.state.data.team || q.state.data.team.role === 'manager' || q.state.data.request?.state === 'waiting') ? LOOK : false),
})
export const useTeam = (id: string) => useQuery({ queryKey: ['team', id], queryFn: () => api.team(id), refetchInterval: LOOK, staleTime: 0 })
export const useTeams = (enabled = true) => useQuery({ queryKey: ['teams'], queryFn: api.teams, staleTime: 0, enabled })
/** For administrators: who wants to create a team. */
export const useNewTeams = (enabled = true) => useQuery({ queryKey: ['new-teams'], queryFn: api.newTeams, refetchInterval: LOOK, staleTime: 0, enabled })

/** After something has changed in a team. */
export function useRefreshTeams() {
  const client = useQueryClient()
  return () => Promise.all(['me', 'my-team', 'team', 'teams', 'new-teams', 'report', 'workspaces', 'usage', 'notifications', 'costs', 'bills'].map((key) => client.invalidateQueries({ queryKey: [key] })))
}

/** The window is there once, over all pages. */
export type View = 'start' | 'join' | 'create'
export const useTeamWindow = create<{ open: boolean; why: Why | null; view: View }>()(() => ({ open: false, why: null, view: 'start' }))
export const openTeamWindow = (why: Why | null = null, view: View = 'start') => useTeamWindow.setState({ open: true, why, view })
export const closeTeamWindow = () => useTeamWindow.setState({ open: false })
/** The address that e-mails and notifications link to. */
export const TEAM = '#/team'
export const teamAddress = (id: string) => `${TEAM}/${id}`
export const readTeam = (hash: string) => /^#\/team\/([0-9a-f]{32})$/.exec(hash)?.[1] ?? null

const KEY = 'team-card', MONTH = 30 * 86_400_000
const closedAt = () => { try { return Number(localStorage.getItem(KEY)) || 0 } catch { return 0 } }
/** Whether the card for people without a team is closed in this browser. */
export const useCard = create<{ hidden: boolean; hide: () => void }>()((set) => ({
  hidden: Date.now() - closedAt() < MONTH,
  hide: () => {
    try { localStorage.setItem(KEY, String(Date.now())) } catch { /* storage full or not available */ }
    set({ hidden: true })
  },
}))
