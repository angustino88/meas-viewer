import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { Topic } from '../../api/types'

const KEY = ['notifications']
export const useNotifications = () => useQuery({ queryKey: KEY, queryFn: api.notifications, refetchInterval: 30_000, staleTime: 10_000, refetchOnWindowFocus: true })
/** After something that also answers a notification. */
export const useRefreshBell = () => {
  const client = useQueryClient()
  return () => client.invalidateQueries({ queryKey: KEY })
}

/** What the pages have to read again when somebody opens a notification about it. */
export const ABOUT: Record<Topic, string[]> = {
  membership: ['membership', 'membership-requests'],
  workspaces: ['workspaces', 'access-requests', 'measurements'],
  feedback: ['feedback'],
  server: ['server-state'],
}

export const TOPICS: Record<Topic, string> = { membership: 'Membership', workspaces: 'Workspaces and sharing', feedback: 'Feedback', server: 'Problems of the server' }

/** The first letters of the first and the last word: “Example, Ann (ABC/XY)” is AE. */
export function initials(name: string): string {
  const [last, first] = name.replace(/\(.*?\)/g, '').split(',').map((x) => x.trim())
  const words = (first ? `${first} ${last}` : last ?? '').split(/[\s._-]+/).filter(Boolean)
  const letters = [words[0], words.length > 1 ? words.at(-1) : undefined].map((w) => (w ? [...w][0]! : '')).join('')
  return letters.toUpperCase() || '?'
}

/** “5 min ago”, and the date when it is longer ago than a week. */
export function ago(at: string, now = Date.now()): string {
  const minutes = Math.max(0, Math.floor((now - Date.parse(at)) / 60_000))
  if (minutes < 1) return 'Now'
  if (minutes < 60) return `${minutes} min ago`
  if (minutes < 24 * 60) return `${Math.floor(minutes / 60)} h ago`
  const days = Math.floor(minutes / (24 * 60))
  return days === 1 ? 'Yesterday' : days < 7 ? `${days} days ago` : new Date(at).toLocaleDateString('en-GB', { dateStyle: 'medium' })
}
