import { useQuery } from '@tanstack/react-query'
import { create } from 'zustand'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Measurement, Workspace } from '../../api/types'

/** Not a workspace: recordings of others that are shared with everyone, one by one. */
export const EVERYONE = 'everyone'
const KEY = 'workspace'

const saved = () => { try { return localStorage.getItem(KEY) } catch { return null /* storage not available */ } }

/** The one that the page with all files shows. */
export const useChosen = create<{ id: string | null }>()(() => ({ id: saved() }))

export function choose(id: string) {
  useChosen.setState({ id })
  try { localStorage.setItem(KEY, id) } catch { /* storage not available */ }
}

export const useSpaces = () => useQuery({ queryKey: ['workspaces'], queryFn: api.workspaces, refetchInterval: 15_000 })

/** The chosen one. It can be gone, or belong to someone who used this browser before: then the first one. */
export function currentOf(spaces: Workspace[], id: string | null): Workspace | typeof EVERYONE {
  return id === EVERYONE ? EVERYONE : spaces.find((w) => w.id === id) ?? spaces[0]!
}

export const inSpace = (m: Measurement, current: Workspace | typeof EVERYONE) => m.workspace_id === (current === EVERYONE ? null : current.id)

export const canEdit = (w: Workspace) => w.role !== 'view'

/** The workspace of the open recording, or null when only the recording is shared. */
export const spaceOf = (measurementId: string) => queryClient.getQueryData<Measurement>(['measurement', measurementId])?.workspace_id ?? null
