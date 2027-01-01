/**
 * Reads docs/developer/README.md, the page for developers. It is written for GitHub, where a heading has no {#id}, and a link leads
 * to a file next to it.
 */
import loadBalancer from '../../../../docs/design/pictures/load-balancer.png'
import technology from '../../../../docs/design/pictures/technology.png'
import recording from '../../../../docs/developer/pictures/recording.png'
import source from '../../../../docs/developer/README.md?raw'
import { readManual } from './manual'

/** The end of an address, as GitHub makes it from a heading */
const idOf = (title: string) => title.toLowerCase().replace(/[^\p{L}\p{N}\s_-]/gu, '').replace(/\s/g, '-')

export function readDeveloper(text: string) {
  const [head = '', ...parts] = text.replace(/\r/g, '').split(/^(?=## )/m)
  const [title = '', intro = ''] = head.trim().split('\n\n') // then there are the contents, which this page makes itself
  let code = false
  const lines = parts.join('').split('\n').map((line) => {
    if (line.startsWith('```')) code = !code
    const heading = !code && /^#(##?) (.+)$/.exec(line)
    return heading ? `${heading[1]} ${heading[2]} {#${idOf(heading[2]!)}}` : line.replace(/^(!\[.*\]\()[\w./-]*\/([\w-]+\.png\))$/, '$1$2')
  })
  return { title: title.replace('# ', ''), intro: intro.replace(/\n/g, ' '), sections: readManual(lines.join('\n')) }
}

export const DEVELOPER = readDeveloper(source)

/** Width and height are half of the files, as on the other pictures. */
const PICTURES: Record<string, { src: string; width: number; height: number }> = {
  technology: { src: technology, width: 1366, height: 812 },
  recording: { src: recording, width: 1600, height: 844 },
  'load-balancer': { src: loadBalancer, width: 1600, height: 1136 },
}
export const pictureOf = (name: string) => PICTURES[name] ?? {}

const CODE = /https:\/\/github\.com\/[\w-]+\/[\w-]+/.exec(source)![0]
const online = (path: string) => `${CODE}/${/\.\w+$/.test(path) ? 'blob' : 'tree'}/main/${path}`

/** Where a link of the text leads: to the manual in this tool, or to GitHub */
export function outside(to: string): string {
  if (to.startsWith('https:')) return to
  const { pathname, hash } = new URL(to, 'https://x/docs/developer/')
  return pathname === '/docs/manual/manual.md' ? '#/manual' : online(pathname.slice(1)) + hash
}

const MADE = ['backend/data', 'docs/developer/build'] // only there after the first steps, as in docs/developer/build.mjs
export const fileOf = (path: string) =>
  /^((backend|frontend|docs|infra)\/[\w./-]+|\.env\.example|docker-compose\.\w+\.yml)$/.test(path) && !MADE.includes(path) ? online(path) : undefined
