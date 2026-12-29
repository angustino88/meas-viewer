import type { Token } from './highlight'
import { type Folder, treeOf } from './folders'

/** What the reader does with the text of a file: search, mark and copy. The page only has the lines that are in view, so the browser cannot do it. */

/** From one letter to another in a line. `now`: the hit that was gone to */
export interface Range { from: number; to: number; now?: boolean }
export interface Hit { line: number; from: number; to: number }
/** Between two letters. `line` begins with 1 */
export interface Spot { line: number; column: number }

export const escaped = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
/** What the server looks for with these words: a part of a name, * for any letters, and a number in all of its forms. Nothing: no words */
export function wordsPattern(words: string[]): RegExp | null {
  const parts = words.filter((w) => w.replaceAll('*', '')).map((word) => {
    const n = /^(?:0x([\da-f]{1,8})|([1-9]\d{0,9}))$/i.exec(word)
    if (!n) return word.split('*').map(escaped).join('\\w*')
    const value = n[1] ? parseInt(n[1], 16) : Number(n[2])
    return `(?<![\\w.])(?:0x0*${value.toString(16)}|${value})[ul]*(?![\\w.])`
  })
  return parts.length ? new RegExp(parts.join('|'), 'gi') : null
}
/** As on the server: without the signs around a word, and no single letters */
export const wordsOf = (text: string) => text.split(/\s+/).map((x) => x.replace(/^[.,;:()[\]{}"'`“”?!&=<>]+|[.,;:()[\]{}"'`“”?!&=<>]+$/g, '')).filter((x) => x.length > 1)
export const rangesIn = (line: string, pattern: RegExp | null): Range[] => (pattern ? [...line.matchAll(pattern)].flatMap((m) => (m[0] ? [{ from: m.index, to: m.index + m[0].length }] : [])) : [])

/** A part of a line with one color. `name`: the whole name that it belongs to, when it can be clicked, and `nth`: its number in the line. `hit`: it was searched for */
export interface Piece extends Token { name?: string; nth?: number; hit?: 'hit' | 'now' }
/** The parts of a line, cut where a hit begins or ends */
export function cut(parts: Token[], ranges: Range[]): Piece[] {
  const found: Piece[] = []
  let at = 0, nth = -1
  for (const part of parts) {
    const end = at + part.text.length
    const name = part.kind === 'name' || part.kind === 'call' ? part.text : undefined
    if (name) nth++
    const edges = [at, ...ranges.flatMap((r) => [r.from, r.to]).filter((x) => x > at && x < end).sort((a, b) => a - b), end]
    edges.slice(1).forEach((to, i) => {
      const from = edges[i]!
      const hit = ranges.find((r) => r.from <= from && to <= r.to && r.from < r.to)
      if (to > from) found.push({ text: part.text.slice(from - at, to - at), kind: part.kind, ...(name && { name, nth }), ...(hit && { hit: hit.now ? 'now' : 'hit' }) })
    })
    at = end
  }
  return found
}

/** All places with this text, in capital letters or not */
export function findIn(lines: string[], text: string): Hit[] {
  if (!text) return []
  const pattern = new RegExp(escaped(text), 'gi')
  return lines.flatMap((line, i) => rangesIn(line, pattern).map((r) => ({ line: i + 1, ...r })))
}
/** “:120” is a line and no text. Nothing if it is a text */
export function lineIn(text: string, lines: number): number | null {
  const found = /^:\s*(\d+)\s*$/.exec(text)
  return found ? Math.min(Math.max(Number(found[1]), 1), Math.max(lines, 1)) : null
}
/** The first hit from a line on, or the first one of the file */
export const hitFrom = (hits: Hit[], line: number) => Math.max(hits.findIndex((h) => h.line >= line), 0)

/** The text between two places, in the order of the file */
export function between(lines: string[], a: Spot, b: Spot): string {
  const [from, to] = a.line < b.line || (a.line === b.line && a.column <= b.column) ? [a, b] : [b, a]
  if (from.line === to.line) return (lines[from.line - 1] ?? '').slice(from.column, to.column)
  return [(lines[from.line - 1] ?? '').slice(from.column), ...lines.slice(from.line, to.line - 1), (lines[to.line - 1] ?? '').slice(0, to.column)].join('\n')
}

/** The files of a version as a tree */
export function treeOfPaths(paths: string[]): Folder {
  const folders = new Map<string, string[]>()
  for (const path of paths) {
    const at = path.lastIndexOf('/'), folder = path.slice(0, Math.max(at, 0))
    const files = folders.get(folder)
    if (files) files.push(path.slice(at + 1)); else folders.set(folder, [path.slice(at + 1)])
  }
  return treeOf([...folders].map(([path, files]) => ({ path, files })))
}
/** In a small project all folders are open at first. */
const FEW = 40
export function openAtFirst(root: Folder, files: number): Set<string> {
  const open = new Set([''])
  const walk = (folder: Folder) => { open.add(folder.path); folder.folders.forEach(walk) }
  if (files <= FEW) walk(root)
  // A folder that is alone says nothing, so what is in it is shown.
  for (let only = root; only.folders.length === 1 && !only.files.length; open.add(only.path)) only = only.folders[0]!
  return open
}

/** The next name of the file, for the arrow keys: `by` names on, or `down` lines. Only lines that have a name count. */
export interface Cursor { line: number; name: number }
export function moveCursor(names: (line: number) => string[], lines: number, at: Cursor, { by = 0, down = 0 }: { by?: number; down?: number }): Cursor {
  const step = Math.sign(by || down)
  if (by) {
    const name = at.name + by
    if (name >= 0 && name < names(at.line).length) return { line: at.line, name }
  }
  for (let line = at.line + (by ? step : down); line >= 1 && line <= lines; line += step) {
    const n = names(line).length
    if (n) return { line, name: by < 0 ? n - 1 : by ? 0 : Math.min(at.name, n - 1) }
  }
  return at
}
