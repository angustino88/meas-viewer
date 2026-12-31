import { Fragment } from 'react'
import type { Analysis } from '../../api/types'
import { Icon } from '../../shared/ui'
import { type Block, type BlockLine, codePartsOf, fencesIn, wordsIn } from './blocks'
import { type OpenCode, placeIn } from './code'
import { isCode, isConstant, tokens } from './highlight'

type Code = Analysis['code']
interface Way { code: Code; read: OpenCode } // to the file, for who may see it

/** Code with its colors, as in the window with the source code */
export const Colored = ({ text, comment = false }: { text: string; comment?: boolean }) => tokens(text, comment).map((t, i) => {
  const color = t.kind !== 'name' ? t.kind : isConstant(t.text) ? 'constant' : ''
  return color ? <span key={i} className={color}>{t.text}</span> : <Fragment key={i}>{t.text}</Fragment>
})

/** A long path goes on in the next line after a folder, and not within a name. */
const Path = ({ text }: { text: string }) => text.split(/(?<=\/)/).map((part, i) => <Fragment key={i}>{i > 0 && <wbr />}{part}</Fragment>)

/** A line of the source code, to click for who may see it */
export function Place({ path, line, end, code, read, text = `${path}:${line}` }: { path: string; line: number; end?: number; text?: string } & Way) {
  if (!read || !code) return <span className="code-place"><Path text={text} /></span>
  const x = placeIn(code, path)
  return <button type="button" className="link code-place" title={`Show it in ${x.name}`} onClick={() => read({ show: 'code', ...x, line, end })}><Path text={text} /></button>
}

/** Lines of a file. The line above them says where they are, and opens the file there. So does the number of a line. */
export function CodeBlock({ path, place, head: [before, after], line, end, lines, code, read }: Omit<Block, 'kind'> & Way) {
  const x = read && code ? placeIn(code, path) : null
  const open = (line: number, end: number) => read!({ show: 'code', ...x!, line, end })
  const colors = isCode(path)
  const name = <span className="code-block-name">{before}<b>{place}</b>{after}</span>
  return (
    <div className="code-block">
      {x && line !== null ? <button type="button" className="code-block-head" title={`Show it in ${x.name}`} onClick={() => open(line, end)}>{name}<span className="code-block-open"><Icon name="code" size={14} /> Open in the code</span></button>
        : <div className="code-block-head">{name}</div>}
      <div className="code-block-text" {...(lines.length > 1 && { tabIndex: 0, role: 'region', 'aria-label': `Code of ${place}` })}>
        {lines.map((l, i) => (
          <div key={i} className={`code-block-line ${l.mark === '+' ? 'plus' : l.mark === '-' ? 'minus' : ''} ${l.gap ? 'gap' : ''}`}>
            {/* Without a mouse, the line above opens the file. The old version is somewhere else. */}
            {x && l.mark !== '-' ? <button type="button" tabIndex={-1} title={`Open line ${l.line}`} onClick={() => open(l.line, l.line)}>{l.line}</button> : <span>{l.line}</span>}
            {l.mark && <b aria-label={l.mark === '+' ? 'New' : 'Old'}>{l.mark}</b>}
            <code>{colors ? <Colored text={l.text} comment={l.comment} /> : l.text}</code>
          </div>
        ))}
      </div>
    </div>
  )
}

/** One line that is known with its place. `about`: more about the place */
export const CodeOfLine = ({ path, line, text, about = '', ...way }: { path: string; line: number; text: string; about?: string } & Way) => {
  const row: BlockLine = { line, text, mark: '', gap: false, comment: false }
  return <CodeBlock path={path} place={`${path}:${line}`} head={['', about]} line={line} end={line} lines={[row]} {...way} />
}

const Words = ({ text, known, exact, ...way }: { text: string; known: string[]; exact?: boolean } & Way) => wordsIn(text, known, exact).map((w, i) => (
  w.kind === 'place' ? <Place key={i} {...w} {...way} /> : w.kind === 'code' ? <code key={i} className="code-word"><Colored text={w.text} /></code> : <Fragment key={i}>{w.text}</Fragment>))

/** What the AI has written about code. `known`: the files that its steps have found */
export const Said = ({ text, ...rest }: { text: string; known: string[] } & Way) => (rest.code ? fencesIn(text).map((x, i) => (
  x.fence ? <code key={i} className="code-said">{x.text.split('\n').map((line, n) => <Fragment key={n}>{n > 0 && '\n'}<Colored text={line} /></Fragment>)}</code> : <Words key={i} text={x.text} {...rest} />)) : text)

/** All files that an answer knows */
export const filesOf = (x: Analysis): string[] => [...new Set([...x.steps.flatMap((s) => s.places ?? []), ...(x.result?.causes ?? []).flatMap((c) => c.places ?? [])].map((p) => p.path))]

/** The result of a step that has read the code */
export const CodeResult = ({ text, known, ...way }: { text: string; known: string[] } & Way) => codePartsOf(text).map((p, i) => (
  p.kind === 'code' ? <CodeBlock key={i} {...p} {...way} /> : <pre key={i}><Words text={p.text} known={known} exact {...way} /></pre>))
