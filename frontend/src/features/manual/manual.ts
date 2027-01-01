/**
 * Reads docs/manual/manual.md, the one source of the manual. The PDF and the Word file are made from it by pandoc, and
 * this page by the few rules here: headings with {#id}, lists, tables, pictures, notes, questions with answers, and code
 * between ``` for the page for developers.
 */
export type Block =
  | { type: 'text' | 'question' | 'answer' | 'code'; text: string }
  | { type: 'steps' | 'list'; items: string[] }
  | { type: 'table'; head: string[]; rows: string[][] }
  | { type: 'picture'; name: string; caption: string; number: number }
  | { type: 'note' | 'tip'; blocks: Block[] }

export interface Section {
  id: string
  number: string // "3" is a chapter, "3.2" a part of it
  title: string
  chapter: string // the id of its chapter
  blocks: Block[]
  words: string // for the search
}

/** The cells of a row. A | between ` ` does not end a cell. */
const cells = (row: string) => (row.trim().slice(1, -1).match(/(?:`[^`]*`|[^|`])+|(?<=\||^)(?=\||$)/g) ?? []).map((x) => x.trim())

export function readManual(source: string): Section[] {
  const lines = source.replace(/\r/g, '').replace(/^---\n[^]*?\n---\n/, '').split('\n')
  const sections: Section[] = []
  const count = [0, 0]
  let pictures = 0
  let at = 0

  function readBlocks(): Block[] {
    const blocks: Block[] = []
    /** The lines from here on that begin like this, without the beginning. */
    const take = (start: RegExp) => {
      const taken: string[] = []
      for (; at < lines.length && start.test(lines[at]!); at++) taken.push(lines[at]!.replace(start, ''))
      return taken
    }
    while (at < lines.length) {
      const line = lines[at]!
      const box = /^::: (note|tip)$/.exec(line)
      const picture = /^!\[(.*)\]\(([\w-]+)\.png\)$/.exec(line)
      if (line.startsWith('#') || line === ':::') break
      else if (!line.trim()) at++
      else if (box) {
        at++
        blocks.push({ type: box[1] as 'note' | 'tip', blocks: readBlocks() })
        at++ // the end of the box
      } else if (picture) {
        blocks.push({ type: 'picture', name: picture[2]!, caption: picture[1]!, number: ++pictures })
        at++
      } else if (line.startsWith('```')) {
        at++
        blocks.push({ type: 'code', text: take(/^(?!```)/).join('\n') })
        at++ // the end of the code
      } else if (/^\d+\. /.test(line)) blocks.push({ type: 'steps', items: take(/^\d+\. /) })
      else if (line.startsWith('- ')) blocks.push({ type: 'list', items: take(/^- /) })
      else if (line.startsWith('|')) {
        const [head, , ...rows] = take(/^(?=\|)/)
        blocks.push({ type: 'table', head: cells(head!), rows: rows.map(cells) })
      } else {
        const text = take(/^(?=[^\s#|:!-])/).join(' ')
        if (text) blocks.push({ type: lines[at]?.startsWith(': ') ? 'question' : 'text', text })
        else if (line.startsWith(': ')) blocks.push({ type: 'answer', text: take(/^: /).join(' ') })
        else throw new Error(`The manual has a line that this page cannot show: ${line}`)
      }
    }
    return blocks
  }

  while (at < lines.length) {
    const heading = /^(##?) (.+) \{#([\w-]+)\}$/.exec(lines[at]!)
    if (!heading) {
      if (lines[at]!.trim()) throw new Error(`A heading like “# Title {#id}” is missing before: ${lines[at]}`)
      at++
      continue
    }
    at++
    const [, level, title, id] = heading
    if (level === '#') { count[0]!++; count[1] = 0 } else count[1]!++
    const blocks = readBlocks()
    sections.push({
      id: id!, title: title!, blocks,
      number: level === '#' ? `${count[0]}` : count.join('.'),
      chapter: level === '#' ? id! : sections.at(-1)!.chapter,
      words: `${title} ${blocks.map(wordsOf).join(' ')}`.toLowerCase(),
    })
  }
  return sections
}

/** A text as it is on the screen, without the signs for bold, keys and links. */
export const plain = (text: string) => text.replace(/\*\*(.+?)\*\*/g, '$1').replace(/\[([^\]]+)\]\([^)\s]+\)/g, '$1').replace(/`([^`]+)`/g, '$1')

function wordsOf(block: Block): string {
  switch (block.type) {
    case 'steps': case 'list': return plain(block.items.join(' '))
    case 'table': return plain([block.head, ...block.rows].flat().join(' '))
    case 'picture': return plain(block.caption)
    case 'note': case 'tip': return block.blocks.map(wordsOf).join(' ')
    case 'code': return block.text
    default: return plain(block.text)
  }
}

/** The sections that have all of these words, those with most of them in the title first. */
export function findSections(sections: Section[], text: string): Section[] {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean)
  const titled = (s: Section) => words.filter((w) => s.title.toLowerCase().includes(w)).length
  const found = words.length ? sections.filter((s) => words.every((w) => s.words.includes(w))) : []
  return found.sort((a, b) => titled(b) - titled(a)) // equal ones stay in the order of the manual
}
