/** The colors of C and C++ in the code viewer, and the names that can be clicked. No parser: only what a line looks like. */

export type Kind = '' | 'comment' | 'string' | 'number' | 'word' | 'macro' | 'name' | 'call'
export interface Token { text: string; kind: Kind }

const TYPES = /\.(c|h|cc|cpp|cxx|hh|hpp|hxx|inl|inc)$/i
export const isCode = (path: string) => TYPES.test(path)

const WORDS = new Set(('auto bool break case catch char class const constexpr continue default delete do double else enum explicit extern false final float for friend goto if inline int long mutable namespace new noexcept nullptr '
  + 'operator override private protected public register return short signed sizeof static static_cast reinterpret_cast const_cast dynamic_cast struct switch template this throw true try typedef typename union unsigned using virtual void volatile while').split(' '))

/** FCW_TTC_ACUTE: written as a constant */
export const isConstant = (name: string) => /^[A-Z][A-Z\d]*_[A-Z\d_]*$|^[A-Z][A-Z\d]{2,}$/.test(name)

const PARTS = /\/\*[\s\S]*?(?:\*\/|$)|\/\/(?:\\\r?\n|[^\n])*|"(?:\\.|[^"\\\n])*"|(?<![0-9a-fA-F])'(?:\\.|[^'\\\n])*'/g
/** Which lines begin inside of a comment, by their index */
export function insideComment(text: string): Set<number> {
  const found = new Set<number>()
  let line = 0, at = 0
  const to = (end: number, comment: boolean) => { for (let i = text.indexOf('\n', at); i >= 0 && i < end; i = text.indexOf('\n', i + 1)) { line++; if (comment) found.add(line) } at = end }
  for (const m of text.matchAll(PARTS)) {
    to(m.index, false)
    to(m.index + m[0].length, m[0].startsWith('/'))
  }
  return found
}

const TOKENS = /(\/\*.*?(?:\*\/|$)|\/\/.*)|("(?:\\.|[^"\\])*"?|'(?:\\.|[^'\\])*'?)|((?:0[xX][\da-fA-F']+|\d[\d']*\.?\d*(?:[eE][-+]?\d+)?|\.\d+)[uUlLfF]*)|([A-Za-z_]\w*)(?=(\()?)/g
export function tokens(line: string, comment = false): Token[] {
  const found: Token[] = []
  const add = (text: string, kind: Kind) => { if (text) found.push({ text, kind }) }
  let at = 0
  if (comment) {
    const end = line.indexOf('*/')
    at = end < 0 ? line.length : end + 2
    add(line.slice(0, at), 'comment')
  } else {
    const macro = /^\s*#\s*\w+/.exec(line)
    if (macro) { add(macro[0], 'macro'); at = macro[0].length }
  }
  TOKENS.lastIndex = at
  for (let m = TOKENS.exec(line); m; m = TOKENS.exec(line)) {
    add(line.slice(at, m.index), '')
    at = m.index + m[0].length
    add(m[0], m[1] !== undefined ? 'comment' : m[2] !== undefined ? 'string' : m[3] !== undefined ? 'number' : WORDS.has(m[0]) ? 'word' : m[5] ? 'call' : 'name')
  }
  add(line.slice(at), '')
  return found
}
