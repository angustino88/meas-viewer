import { insideComment, isCode } from './highlight'
import { escaped } from './reading'

/** The source code in an answer of the assistant. The steps have it as text, exactly as the AI has got it, with the number before each line. Here it is found again, so that it can have colors and lead to its file. */

/** `mark`: only in the new version (+) or the old one (-). `gap`: lines before it are left out. `comment`: it begins inside of one */
export interface BlockLine { line: number; text: string; mark: '' | '+' | '-'; gap: boolean; comment: boolean }
/** `head`: what was before and after the place in the line above the code. `line` and `end`: what to open, nothing if this version does not have it any more */
export interface Block { kind: 'code'; path: string; place: string; head: [string, string]; line: number | null; end: number; lines: BlockLine[] }
export type CodePart = Block | { kind: 'text'; text: string }

const ROW = /^(\d+):(?: (.*))?$/s, CHANGED = /^([ +-]) (\d+):(?: (.*))?$/s, GUARD = /^ {2}(\d+):(?: (.*))?$/s
const PASSAGE = /^(.+), lines \d+ to \d+(?:, function .+)?$/
const FOUND = /^(.+?)(?:, in .+?)?(?: \(something is written here\))?:$/
const DIFFERENCE = /^.+?, (.+):$/
const SETTER = /^P\d+ ((.+?):(\d+))(?= in |:| `)/
const LEFT_OUT = /^ {2}… /

/** Which lines begin inside of a comment, also when the comment has begun before the first one */
function commentsIn(texts: string[]): Set<number> {
  const all = texts.join('\n')
  const open = all.indexOf('/*'), close = all.indexOf('*/')
  const inside = /^\s*\*(\s|$)/.test(texts[0] ?? '') || (close >= 0 && (open < 0 || close < open))
  return inside ? new Set([...insideComment(`/*\n${all}`)].map((n) => n - 1)) : insideComment(all)
}

/** The lines of code from `from` on, of which each has its number */
function rowsFrom(lines: string[], from: number, pattern: RegExp): BlockLine[] {
  const found: BlockLine[] = []
  let last = 0 // of the new version
  for (let m; (m = pattern.exec(lines[from + found.length] ?? '')); ) {
    const changed = pattern === CHANGED
    const mark = changed && m[1] !== ' ' ? (m[1] as '+' | '-') : ''
    const line = Number(changed ? m[2] : m[1])
    found.push({ line, text: (changed ? m[3] : m[2]) ?? '', mark, gap: changed && mark !== '-' && last > 0 && line > last + 1, comment: false })
    if (mark !== '-') last = line
  }
  return found
}

function colored(path: string, rows: BlockLine[], together: boolean): BlockLine[] {
  if (!isCode(path)) return rows
  const parts: BlockLine[][] = []
  for (const row of rows) {
    const last = parts.at(-1)
    if (last && (together || row.line === last.at(-1)!.line + 1)) last.push(row); else parts.push([row])
  }
  return parts.flatMap((some) => { const inside = commentsIn(some.map((x) => x.text)); return some.map((x, i) => ({ ...x, comment: inside.has(i) })) })
}

/** The result of a step, with the code in it as blocks. Everything else stays as it is. */
export function codePartsOf(text: string): CodePart[] {
  const lines = text.split('\n')
  const parts: CodePart[] = []
  let plain: string[] = []
  const end = () => { if (plain.join('').trim()) parts.push({ kind: 'text', text: plain.join('\n').replace(/^\n+|\n+$/g, '') }); plain = [] }
  for (let i = 0; i < lines.length; i++) {
    const x = blockAt(lines, i)
    if (!x) { plain.push(lines[i]!); continue }
    end()
    parts.push(x.block)
    i += x.used - 1
  }
  end()
  return parts
}

/** The places that no block shows already */
export function otherPlaces<T extends { path: string; line: number }>(places: T[], text: string): T[] {
  const blocks = codePartsOf(text).flatMap((x) => (x.kind === 'code' ? [x] : []))
  return places.filter((p) => !blocks.some((b) => b.path === p.path && (b.line === p.line || b.lines.some((l) => l.line === p.line && l.mark !== '-'))))
}

function blockAt(lines: string[], at: number): { block: Block; used: number } | null {
  const head = lines[at]!
  const make = (place: string, path: string, after: string, rows: BlockLine[], used: number, opens: { line: number; end: number } | null): { block: Block; used: number } => {
    const from = head.indexOf(place)
    return { block: { kind: 'code', path, place, head: [head.slice(0, from), head.slice(from + place.length).replace(/:$/, '') + after], line: opens?.line ?? null, end: opens?.end ?? 0, lines: rows }, used }
  }
  const setter = SETTER.exec(head)
  if (setter) {
    const skip = LEFT_OUT.test(lines[at + 1] ?? '') ? 1 : 0
    const rows = rowsFrom(lines, at + 1 + skip, GUARD)
    const line = Number(setter[3])
    return rows.length ? make(setter[1]!, setter[2]!, skip ? `\n${lines[at + 1]!.trim()}` : '', rows, 1 + skip + rows.length, { line, end: line }) : null
  }
  const passage = PASSAGE.exec(head), next = lines[at + 1] ?? ''
  if (passage || (FOUND.test(head) && ROW.test(next))) {
    const path = (passage ?? FOUND.exec(head)!)[1]!
    const rows = rowsFrom(lines, at + 1, ROW)
    if (!rows.length) return null
    const line = rows[0]!.line
    return make(path, path, '', colored(path, rows, false), 1 + rows.length, { line, end: passage ? rows.at(-1)!.line : line })
  }
  const difference = CHANGED.test(next) ? DIFFERENCE.exec(head) : null
  if (!difference) return null
  const rows = rowsFrom(lines, at + 1, CHANGED)
  const now = rows.filter((x) => x.mark !== '-')
  const first = now.find((x) => x.mark) ?? now[0]
  // From the end: the name of a file is its path too.
  const path = difference[1]!, from = head.length - 1 - path.length
  return { block: { kind: 'code', path, place: path, head: [head.slice(0, from), ''], line: first?.line ?? null, end: first?.line ?? 0, lines: colored(path, rows, true) }, used: 1 + rows.length }
}

/** A part of a sentence: a place such as Fcw/Fcw.c:10, which can be opened, or `code` */
export type Word = { kind: 'text' | 'code'; text: string } | { kind: 'place'; text: string; path: string; line: number }

/** The parts of a sentence about code. `known`: the files that the steps have found. `exact`: Meadas has written it and not the AI, so other files are right too */
export function wordsIn(text: string, known: string[], exact = false): Word[] {
  const files = [...new Set(known)].sort((a, b) => b.length - a.length).map(escaped)
  const pattern = new RegExp(`\`([^\`\\n]+)\`|(?<![\\w./\\\\-])(?<!it was at )(${[...files, '(?<=\\()(?!it was at )[^():,\\n]+\\.[A-Za-z]\\w*(?=:\\d+\\))', '[^\\s`():,;“”"\']+\\.[A-Za-z]\\w*'].join('|')}):(\\d+)(?!\\w)`, 'g')
  const found: Word[] = []
  const add = (x: Word) => { const last = found.at(-1); if (!x.text) return; if (x.kind === 'text' && last?.kind === 'text') last.text += x.text; else found.push(x) }
  let at = 0
  for (const m of text.matchAll(pattern)) {
    add({ kind: 'text', text: text.slice(at, m.index) })
    at = m.index + m[0].length
    if (m[1] !== undefined) {
      const inside = wordsIn(m[1], known, exact)
      add(inside.length === 1 && inside[0]!.kind === 'place' ? inside[0]! : { kind: 'code', text: m[1] })
      continue
    }
    const path = fileOf(m[2]!, known) ?? (exact ? m[2]! : null)
    add(path === null ? { kind: 'text', text: m[0] } : { kind: 'place', text: m[0], path, line: Number(m[3]) })
  }
  add({ kind: 'text', text: text.slice(at) })
  return found
}

/** The AI can leave out the folders, as long as only one file is meant. */
function fileOf(name: string, known: string[]): string | null {
  if (known.includes(name)) return name
  const some = [...new Set(known)].filter((x) => x.toLowerCase().endsWith(`/${name.toLowerCase()}`))
  return some.length === 1 ? some[0]! : null
}

/** The AI sometimes writes several lines of code between ``` */
export const fencesIn = (text: string): { fence: boolean; text: string }[] =>
  text.split(/(```[^\n`]*\n[\s\S]*?```)/).filter((x) => x.trim()).map((x, i) => (/^```[^\n`]*\n/.test(x) ? { fence: true, text: x.replace(/^```[^\n`]*\n/, '').replace(/\n?[ \t]*```$/, '') } : { fence: false, text: i ? x.replace(/^\n+/, '') : x }))
