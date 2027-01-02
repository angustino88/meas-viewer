import { useQuery } from '@tanstack/react-query'
import { create } from 'zustand'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Measurement, Workspace } from '../../api/types'

/** Not a workspace: recordings of others that are shared with everyone, one by one. */
export const EVERYONE = 'everyone'
const KEY = 'workspace'

const saved = () => { try { return localStorage.getItem(KEY) } catch { return null /* storage not available */ } }

/** The workspace that the page with all files shows, and the open folder in it. */
export const useChosen = create<{ id: string | null; folder: string | null }>()(() => ({ id: saved(), folder: null }))

/** Without a folder, the open one stays as long as the workspace is the same. */
export function choose(id: string, folder?: string | null) {
  useChosen.setState((now) => ({ id, folder: folder === undefined && id === now.id ? now.folder : folder ?? null }))
  try { localStorage.setItem(KEY, id) } catch { /* storage not available */ }
}

/** What the page with all files shows. `join` is the key of a link that lets people in. */
export interface Place { space: string; folder: string | null; join: string | null }

/** `#/w/<workspace>`, with `/f/<folder>` behind it, or with `/join/<key>` in a link for others. */
export function readPlace(hash: string): Place | null {
  const [, space, kind, id] = /^#\/w\/([0-9a-f]{32}|everyone)(?:\/(f|join)\/([0-9a-f]{32}))?$/.exec(hash) ?? []
  return space ? { space, folder: kind === 'f' ? id! : null, join: kind === 'join' ? id! : null } : null
}
export const placeAddress = (space: string, folder: string | null = null) => `#/w/${space}${folder ? `/f/${folder}` : ''}`
/** The page with the databases of a workspace. */
export const libraryAddress = (space: string) => `#/databases?in=${space}`
export const joinAddress = ({ id, link_key }: Workspace) => `#/w/${id}/join/${link_key}`
/** An address of this page for others. */
export const linkTo = (hash: string) => `${location.origin}${location.pathname}${hash}`

/** What the lists shall have in addition: the chosen workspace, which an administrator can open without taking part in it. */
export const also = () => { const { id } = useChosen.getState(); return id === EVERYONE ? null : id }

export const useSpaces = () => useQuery({ queryKey: ['workspaces'], queryFn: () => api.workspaces(also()), refetchInterval: 15_000 })

/** Source code is for who can edit the workspace. That of the examples is invented, so everybody can read it. */
export const useReadsCode = (workspace: string | null, mine: boolean) => !!useSpaces().data?.find((w) => w.id === workspace)?.examples || mine

/** The chosen one. It can be gone, or belong to someone who used this browser before: then the first one. */
export function currentOf(spaces: Workspace[], id: string | null): Workspace | typeof EVERYONE {
  return id === EVERYONE ? EVERYONE : spaces.find((w) => w.id === id) ?? spaces[0]!
}

/** An administrator also knows the workspace of a recording that is only listed because everyone can open it. */
export const inSpace = (m: Measurement, current: Workspace | typeof EVERYONE, spaces: Workspace[]) =>
  current === EVERYONE ? !spaces.some((w) => w.id === m.workspace_id) : m.workspace_id === current.id

/** The sample recordings that come with Meadas. Not there when the server is set up without them. */
export const examplesOf = (spaces: Workspace[]) => spaces.find((w) => w.examples)

/** For the browser tab. My own workspace has the same name for everybody until I rename it, which says nothing, so it is left out. */
export const titleOfSpace = (current: Workspace | typeof EVERYONE | undefined) =>
  current === EVERYONE ? 'Shared with everyone' : current?.mine && current.name === 'My workspace' ? null : current?.name

/** All words of the search have to be in the text, as in the search of the server. */
export const hasWords = (text: string, search: string) => search.toLowerCase().split(/\s+/).every((x) => text.toLowerCase().includes(x))

/** Who can open a workspace, in a few words. */
export const openTo = ({ team_id, team_access, members }: Pick<Workspace, 'team_id' | 'team_access' | 'members'>): string => {
  if (!team_id) return 'Only one person'
  if (team_access === 'none') return `Selected people${members ? `, ${members}` : ''}`
  return `Whole team${team_access === 'view' ? ', view only' : ''}${members ? ` and ${members} more` : ''}`
}

export const canEdit = (w: Workspace) => w.role !== 'view'

/** The workspace of the open recording, or null when only the recording is shared. */
export const spaceOf = (measurementId: string) => queryClient.getQueryData<Measurement>(['measurement', measurementId])?.workspace_id ?? null
