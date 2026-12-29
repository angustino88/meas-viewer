import { create } from 'zustand'
import { onSetting, readSetting, saveSetting } from '../../shared/settings'

/** The repositories and versions that somebody has read before, to choose them again. The latest one is first. A token is never in it. */
export interface Used {
  address: string // also of a folder
  ref: string // as entered, so it can be empty
  name: string // the branch, tag or commit that it was
}
const KEY = 'code-repositories'
const MOST = 100

/** The same text for each way to write an address, and without the name or token that can be in it */
export function plain(address: string): string {
  const text = address.trim().replace(/^git clone\s+/, '').replace(/^git@([^:/]+):/, '$1/').replace(/^[a-z][a-z+.-]*:\/\//i, '').replace(/^[^/]*@/, '').replace(/^www\./i, '').replace(/#.*/, '').replace(/(\/scm\/[^/]+\/[^/]+)\.git\/?$/, '$1')
  const [path = '', query = ''] = text.split('?')
  const [host = '', owner, name, ...rest] = path.split('/').filter(Boolean)
  const branch = new URLSearchParams(query).get('at') // how Bitbucket shows one
  return [host.toLowerCase(), owner, name?.replace(/\.git$/, ''), ...rest].filter(Boolean).join('/') + (branch && rest.length ? `?at=${encodeURIComponent(branch)}` : '')
}
/** In Bitbucket Data Center, /scm/project/name and /projects/project/repos/name are the same one. */
function repositoryOf(address: string): string {
  const path = plain(address).split('?')[0]!.toLowerCase()
  const own = /^(github\.com|bitbucket\.org)\//.test(path) ? null : /^(.+?)\/(?:scm\/([^/]+)|(projects|users)\/([^/]+)\/repos)\/([^/]+)/.exec(path)
  return own ? `${own[1]}/scm/${own[3] === 'users' ? '~' : ''}${own[2] ?? own[4]}/${own[5]}` : path.split('/').slice(0, 3).join('/')
}

export const remember = (all: Used[], { address, ref, name }: Used): Used[] => {
  const now = { address: `https://${plain(address)}`, ref: ref.trim(), name }
  return [now, ...all.filter((x) => x.address !== now.address || x.name !== name)].slice(0, MOST)
}
export const forgetAddress = (all: Used[], address: string) => all.filter((x) => x.address !== address)

/** Each address once, with the version that was read last */
export const addressesIn = (all: Used[]) => all.filter((x, i) => all.findIndex((y) => y.address === x.address) === i)
/** The branches, tags and commits of this repository, whatever folder of it was read */
export function namesIn(all: Used[], address: string): string[] {
  const repository = repositoryOf(address)
  return [...new Set(all.filter((x) => repositoryOf(x.address) === repository).map((x) => x.name))]
}

function saved(): Used[] {
  const x = readSetting(KEY)
  return Array.isArray(x) ? x.filter((u): u is Used => !!u && [u.address, u.ref, u.name].every((y) => typeof y === 'string')) : []
}
export const useUsed = create<{ all: Used[] }>(() => ({ all: saved() }))
onSetting(KEY, () => useUsed.setState({ all: saved() }))
export function setUsed(all: Used[]) {
  useUsed.setState({ all })
  saveSetting(KEY, all)
}
