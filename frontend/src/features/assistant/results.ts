/** The result of a step as the AI has got it: lists of signals as tables, everything else as it is. */
export type Part = { kind: 'table'; head: string[]; rows: string[][] } | { kind: 'text'; text: string }

const HEADS: Record<string, string> = { signal: 'Short', name: 'Signal', message: 'Message', unit: 'Unit', comment: 'Comment', states: 'States', channel: 'From' }

export function partsOf(text: string): Part[] {
  const lines = text.split('\n')
  const parts: Part[] = []
  let plain: string[] = []
  const end = () => { if (plain.join('').trim()) parts.push({ kind: 'text', text: plain.join('\n').replace(/^\n+|\n+$/g, '') }); plain = [] }
  for (let i = 0; i < lines.length; i++) {
    const head = lines[i]!.split('|')
    const rows: string[][] = []
    if (lines[i]!.startsWith('signal|name|')) {
      for (let cells; (cells = lines[i + 1 + rows.length]?.split('|')) && cells.length > 1 && cells.length <= head.length;) rows.push(cells)
    }
    if (!rows.length) { plain.push(lines[i]!); continue }
    end()
    const used = head.flatMap((_, n) => (rows.some((r) => r[n]) ? [n] : []))
    parts.push({ kind: 'table', head: used.map((n) => HEADS[head[n]!] ?? head[n]!), rows: rows.map((r) => used.map((n) => r[n] ?? '')) })
    i += rows.length
  }
  end()
  return parts
}
