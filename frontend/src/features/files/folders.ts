import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { Folder, FolderColor, Measurement } from '../../api/types'

/** A folder holds recordings of one workspace. Everybody there sees the same ones, with their colors and tags. */
export const COLORS: { id: FolderColor; name: string }[] = [
  { id: 'grey', name: 'Grey' }, { id: 'red', name: 'Red' }, { id: 'orange', name: 'Orange' }, { id: 'yellow', name: 'Yellow' },
  { id: 'green', name: 'Green' }, { id: 'blue', name: 'Blue' }, { id: 'purple', name: 'Purple' }, { id: 'pink', name: 'Pink' },
]
export const colorOf = ({ color }: Pick<Folder, 'color'>) => `var(--folder-${color})`

/** Read again after a while, because others change them too. */
export const useFolders = (workspace: string | undefined) => useQuery({ queryKey: ['folders', workspace], queryFn: () => api.folders(workspace!), enabled: !!workspace, refetchInterval: 15_000 })

/** Tags are entered with commas between them. Each counts once, however it is written. */
export function readTags(text: string): string[] {
  const found = new Map<string, string>()
  for (const x of text.split(',')) {
    const tag = x.trim().replace(/\s+/g, ' ')
    if (tag && !found.has(tag.toLowerCase())) found.set(tag.toLowerCase(), tag)
  }
  return [...found.values()]
}

/** All tags of a workspace, for the filter. */
export function allTags(folders: Folder[]): string[] {
  return readTags(folders.flatMap((f) => f.tags).join(',')).sort((a, b) => a.localeCompare(b, 'en', { numeric: true }))
}
const has = (f: Folder, tag: string) => f.tags.some((x) => x.toLowerCase() === tag.toLowerCase())

interface Asked { open: Folder | null; tag: string | null; search: string; filtered: boolean }
/**
 * What the page lists. In a folder, only what is in it. Without one, the folders, and the recordings that are in none.
 * A search goes through all folders of the workspace: whoever searches does not know where something is.
 * So does a filter, unless a folder is open. `files` are those that fit to it, and only their folders are shown.
 */
export function listed(folders: Folder[], files: Measurement[], { open, tag, search, filtered }: Asked): { folders: Folder[]; files: Measurement[] } {
  const words = search.trim().toLowerCase(), byId = new Map(folders.map((f) => [f.id, f]))
  const textOf = (f: Folder | undefined) => (f ? [f.name, ...f.tags].join(' ') : '')
  const folderOf = (m: Measurement) => byId.get(m.folder_id ?? '')
  const tagged = folders.filter((f) => (!tag || has(f, tag)) && (!filtered || files.some((m) => m.folder_id === f.id)))
  if (words) return {
    folders: tagged.filter((f) => textOf(f).toLowerCase().includes(words)),
    files: files.filter((m) => (!tag || (folderOf(m) && has(folderOf(m)!, tag))) && `${m.filename} ${m.archive_path ?? ''} ${m.owner ?? ''} ${m.uploaded_by ?? ''} ${textOf(folderOf(m))}`.toLowerCase().includes(words)),
  }
  if (open) return { folders: [], files: files.filter((m) => m.folder_id === open.id) }
  return { folders: tagged, files: files.filter((m) => (tag ? folderOf(m) && has(folderOf(m)!, tag) : filtered || !folderOf(m))) }
}

// Recordings are dragged from the list into a folder.
const DRAGGED = 'application/x-meadas-recordings'
export const drag = (data: DataTransfer, ids: string[]) => { data.setData(DRAGGED, JSON.stringify(ids)); data.effectAllowed = 'move' }
export const isDragged = (data: DataTransfer) => data.types.includes(DRAGGED)
export function dropped(data: DataTransfer): string[] {
  try { return JSON.parse(data.getData(DRAGGED)) as string[] } catch { return [] }
}
