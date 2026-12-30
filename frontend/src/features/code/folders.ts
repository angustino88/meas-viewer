import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { CodeFolder, CodeModule } from '../../api/types'

/** The files of a repository on GitHub or Bitbucket as a tree. It often has the projects of many control units, so people choose what they need. */

/** `host`: a company can have any name for its server, which then does not say what it is */
const isBitbucket = (host: string) => /bitbucket/i.test(host)
const isGitHub = (host: string) => /github/i.test(host)
/** The servers whose repositories can be read */
export const useHosts = (enabled: boolean) => useQuery({ queryKey: ['code-hosts'], queryFn: api.codeHosts, staleTime: Infinity, enabled })
export const services = (hosts: string[]) => [hosts.some((h) => isGitHub(h) || !isBitbucket(h)) && 'GitHub', hosts.some((h) => isBitbucket(h) || !isGitHub(h)) && 'Bitbucket'].filter(Boolean).join(' or ')
export function serviceOf(address: string): string {
  const [host = '', ...path] = address.trim().replace(/^git clone\s+/, '').replace(/^[a-z]+:\/\//i, '').replace(/^[^/]*@/, '').split(/[/:?]/)
  return isBitbucket(host) || (!isGitHub(host) && /(^|\/)(scm\/[^/]+\/|(projects|users)\/[^/]+\/repos\/)/.test(path.join('/'))) ? 'Bitbucket' : 'GitHub'
}

/** Paths of files or folders. The one of the repository itself is '' */
export type Paths = ReadonlySet<string>
/** `files`: their whole paths. `module`: it is a repository of its own (submodule) */
export interface Folder { path: string; folders: Folder[]; files: string[]; module?: CodeModule }

export const nameOfPath = (path: string) => path.slice(path.lastIndexOf('/') + 1)
/** All folders around it, from the nearest one to the repository itself */
export function above(path: string): string[] {
  const found: string[] = []
  while (path) found.push(path = path.slice(0, Math.max(path.lastIndexOf('/'), 0)))
  return found
}

const byName = new Intl.Collator('en', { numeric: true, sensitivity: 'base' }).compare
/** Submodules are there too when they have no files, or cannot be read. */
export function treeOf(folders: CodeFolder[], modules: CodeModule[] = []): Folder {
  const known = new Map<string, Folder>()
  const at = (path: string): Folder => {
    let folder = known.get(path)
    if (!folder) {
      known.set(path, folder = { path, folders: [], files: [] })
      if (path) at(above(path)[0]!).folders.push(folder)
    }
    return folder
  }
  for (const { path, files } of folders) at(path).files = files.map((name) => (path ? `${path}/${name}` : name)).sort(byName)
  for (const module of modules) at(module.path).module = module
  for (const folder of known.values()) folder.folders.sort((a, b) => byName(a.path, b.path))
  return at('')
}

/** All files in it, also deeper inside */
export const filesIn = (folder: Folder): string[] => [...folder.folders.flatMap(filesIn), ...folder.files]

/** How many files are in each folder, also deeper inside. With `wanted`, only some of them */
export function countIn(root: Folder, wanted: (file: string) => boolean = () => true): Map<string, number> {
  const found = new Map<string, number>()
  const walk = (folder: Folder): number => {
    const n = folder.folders.reduce((sum, f) => sum + walk(f), 0) + folder.files.filter(wanted).length
    found.set(folder.path, n)
    return n
  }
  walk(root)
  return found
}

/** Where the paths of the imported files begin: the folder around everything that is ticked. What is excluded does not matter, so that a file has the same path in each version. */
export function topOf(root: Folder, ticked: Paths): string {
  const all = countIn(root), now = countIn(root, (f) => ticked.has(f))
  let folder = root
  while (now.get(folder.path)! < all.get(folder.path)!) {
    const inside = folder.folders.filter((f) => now.get(f.path))
    if (inside.length !== 1 || folder.files.some((f) => ticked.has(f))) break
    folder = inside[0]!
  }
  return folder.path
}

/** One line of the tree. `name` has several folders when there is nothing else in the first ones. A submodule is always the last one, because its line has its commit. `folder`: not for a file */
export interface Row { path: string; name: string; depth: number; folder?: Folder }
/** The lines that are visible. `text`: only what has it in its name, or in its path if there is a / in it, with the folders around it. `wanted`: only these files */
export function rowsOf(root: Folder, name: string, open: Paths, text = '', wanted?: (file: string) => boolean): Row[] {
  const find = text.trim().toLowerCase()
  const fits = (path: string) => (find.includes('/') ? path : nameOfPath(path)).toLowerCase().includes(find)
  const left = wanted && countIn(root, wanted)
  const visit = (folder: Folder, title: string, depth: number): Row[] => {
    if (left && !left.get(folder.path)) return []
    const only = folder.path && !folder.module && !folder.files.length && folder.folders.length === 1 && folder.folders[0]
    if (only) return visit(only, `${title}/${nameOfPath(only.path)}`, depth)
    const inside = find || open.has(folder.path)
      ? [...folder.folders.flatMap((f) => visit(f, nameOfPath(f.path), depth + 1)), ...folder.files.filter((f) => (!wanted || wanted(f)) && (!find || fits(f))).map((path) => ({ path, name: nameOfPath(path), depth: depth + 1 }))]
      : []
    const fitsItself = !!folder.path && (find.includes('/') ? folder.path : title).toLowerCase().includes(find)
    return find && !inside.length && !fitsItself ? [] : [{ path: folder.path, name: title, depth, folder }, ...inside]
  }
  return visit(root, name, 0)
}
