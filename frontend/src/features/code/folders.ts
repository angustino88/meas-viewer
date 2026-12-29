import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { CodeFolder } from '../../api/types'

/** The folders of a repository on GitHub or Bitbucket. It often has the projects of many control units, so people choose what they need. */

const BITBUCKET = 'bitbucket.org'
/** The servers whose repositories can be read */
export const useHosts = (enabled: boolean) => useQuery({ queryKey: ['code-hosts'], queryFn: api.codeHosts, staleTime: Infinity, enabled })
export const services = (hosts: string[]) => [hosts.some((h) => h !== BITBUCKET) && 'GitHub', hosts.includes(BITBUCKET) && 'Bitbucket'].filter(Boolean).join(' or ')
export const serviceOf = (address: string) => (/^(git clone )?(https?:\/\/)?([^/@]*@)?(www\.)?bitbucket\.org\b/i.test(address.trim()) ? 'Bitbucket' : 'GitHub')

/** A chosen folder means the files directly in it, so one inside of it can be left out. */
export type Chosen = ReadonlySet<string>

export const parentOf = (path: string) => path.slice(0, Math.max(path.lastIndexOf('/'), 0))
export const nameOfFolder = (path: string) => path.slice(path.lastIndexOf('/') + 1)
export const depthOf = (path: string) => (path ? path.split('/').length : 0)
const isBelow = (path: string, folder: string) => !folder || path === folder || path.startsWith(`${folder}/`)
/** All folders around it, from the nearest one to the repository itself */
export function above(path: string): string[] {
  const found: string[] = []
  while (path) found.push(path = parentOf(path))
  return found
}

/** How many source files are in each folder, also deeper inside. With `chosen`, only the chosen ones */
export function filesBelow(folders: CodeFolder[], chosen?: Chosen): Map<string, number> {
  const found = new Map<string, number>()
  for (const { path, files } of folders) {
    if (!files || (chosen && !chosen.has(path))) continue
    for (const p of [path, ...above(path)]) found.set(p, (found.get(p) ?? 0) + files)
  }
  return found
}

/** Chooses a folder with all that is in it, or none of it if it was chosen completely */
export function toggle(folders: CodeFolder[], chosen: Chosen, path: string): Set<string> {
  const all = filesBelow(folders).get(path) ?? 0, now = filesBelow(folders, chosen).get(path) ?? 0
  const next = new Set(chosen)
  for (const f of folders) if (isBelow(f.path, path)) { if (now < all) next.add(f.path); else next.delete(f.path) }
  // The paths of the files begin at the folder around all chosen ones, so none may stay that has nothing.
  const left = filesBelow(folders, next)
  for (const p of above(path)) if (!left.get(p)) next.delete(p)
  return next
}

/** The deepest folder around all chosen ones, as on the server */
export function around(chosen: Chosen): string {
  let [top, ...others] = chosen
  for (const path of others) while (top && !isBelow(path, top)) top = parentOf(top)
  return top ?? ''
}

/** The rows of the tree: what is open, or with a text what has it in its path, and the folders around that */
export function shown(folders: CodeFolder[], open: Chosen, text: string): CodeFolder[] {
  const wanted = text.trim().toLowerCase()
  if (!wanted) return folders.filter((f) => above(f.path).every((p) => open.has(p)))
  const found = new Set(folders.filter((f) => f.path.toLowerCase().includes(wanted)).flatMap((f) => [f.path, ...above(f.path)]))
  return folders.filter((f) => found.has(f.path))
}
