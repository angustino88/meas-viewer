import { createContext, Fragment, type MouseEvent, type ReactNode, useContext, useEffect, useRef, useState } from 'react'
import { copyText } from '../../shared/clipboard'
import { printPage } from '../../shared/print'
import { useTitle } from '../../shared/title'
import { Icon, ThemeButton } from '../../shared/ui'
import { FeedbackButton } from '../feedback/FeedbackButton'
import { UserMenu } from '../account/UserMenu'
import { Brand } from '../spaces/Brand'
import { type Block, findSections, type Section } from './manual'

interface Props {
  name: string // in the address: #/<name>/<section>
  title: string
  tab?: string // of the browser, if it is not the title
  search: string // in the empty field
  below?: ReactNode // the title
  sections: Section[]
  section?: string // to go to
  pictureOf: (name: string) => { src?: string; width?: number; height?: number }
  /** The address behind a link that leads out of this page */
  outside?: (to: string) => string
  /** That of a file which is named in the text */
  fileOf?: (path: string) => string | undefined
}

const Page = createContext<Pick<Props, 'name' | 'pictureOf' | 'outside' | 'fileOf'>>(null!)
const idOf = (section: string) => `manual-${section}`
const show = (id: string) => document.getElementById(idOf(id))?.scrollIntoView()

/** A long text with its contents and a search: the manual, and the page for developers. All of it is on one page, so that the
 * browser can search and print it. */
export function TextPage({ name, title, tab = title, search: hint, below, sections, section, pictureOf, outside, fileOf }: Props) {
  const page = useRef<HTMLDivElement>(null)
  const [search, setSearch] = useState('')
  const [reading, setReading] = useState(sections[0]!)
  const address = (id: string) => `#/${name}/${id}`
  const found = findSections(sections, search)

  useEffect(() => { if (section) show(section) }, [section])
  useTitle(tab)

  /** A click on the link to the place that is in the address already changes nothing there, so it has to scroll too. */
  function follow(e: MouseEvent) {
    const to = (e.target as Element).closest('a')?.getAttribute('href')
    if (to?.startsWith(address('')) && to === location.hash) show(to.slice(address('').length))
  }

  /** The last heading that is above the upper part of the window. */
  function scrolled() {
    const top = page.current!.getBoundingClientRect().top + 120
    const at = sections.filter((s) => document.getElementById(idOf(s.id))!.getBoundingClientRect().top <= top).at(-1)
    setReading(at ?? sections[0]!)
  }

  const link = (s: Section) => <a key={s.id} href={address(s.id)} className={s.number.includes('.') ? 'part' : ''} aria-current={!search.trim() && s === reading ? 'location' : undefined}><span>{s.number}</span>{s.title}</a>
  return (
    <Page value={{ name, pictureOf, outside, fileOf }}>
      <div className="files manual" ref={page} onScroll={scrolled} onClick={follow}>
        <header className="appbar">
          <Brand />
          <span className="spacer" />
          <FeedbackButton />
          <ThemeButton />
          <UserMenu />
        </header>
        <main>
          <aside>
            <button type="button" onClick={() => { location.hash = '#/' }}><Icon name="back" /> All files</button>
            <label className="search">
              <Icon name="search" />
              <input type="search" placeholder={hint} aria-label={hint} value={search} onChange={(e) => setSearch(e.target.value)} />
            </label>
            <nav aria-label={search.trim() ? 'Search results' : 'Contents'}>
              {search.trim()
                ? found.length ? found.map(link) : <p className="muted">Nothing found. Try fewer words.</p>
                : sections.filter((s) => s.id === s.chapter || s.chapter === reading.chapter).map(link)}
            </nav>
          </aside>
          <article>
            <div className="manual-head">
              <div><h2>{title}</h2>{below}</div>
              <button type="button" title="On paper, or as a PDF file" onClick={() => printPage(page.current!)}><Icon name="download" /> Print or save as PDF</button>
            </div>
            {sections.map((s) => {
              const Heading = s.id === s.chapter ? 'h3' : 'h4'
              return (
                <section key={s.id}>
                  <Heading id={idOf(s.id)}><span>{s.number}</span>{s.title}</Heading>
                  <Blocks blocks={s.blocks} />
                </section>
              )
            })}
          </article>
        </main>
      </div>
    </Page>
  )
}

const Blocks = ({ blocks }: { blocks: Block[] }) => blocks.map((block, i) => <Shown key={i} block={block} />)

function Shown({ block }: { block: Block }) {
  const { pictureOf } = useContext(Page)
  switch (block.type) {
    case 'text': return <p><Text>{block.text}</Text></p>
    case 'question': return <p className="manual-question"><Text>{block.text}</Text></p>
    case 'answer': return <p><Text>{block.text}</Text></p>
    case 'steps': return <ol>{block.items.map((x) => <li key={x}><Text>{x}</Text></li>)}</ol>
    case 'list': return <ul>{block.items.map((x) => <li key={x}><Text>{x}</Text></li>)}</ul>
    case 'code': return <Commands text={block.text} />
    case 'note': case 'tip': return <div className={`manual-box ${block.type}`}><Blocks blocks={block.blocks} /></div>
    case 'table': return (
      <table>
        <thead><tr>{block.head.map((x, i) => <th key={i}><Text>{x}</Text></th>)}</tr></thead>
        <tbody>{block.rows.map((row, i) => <tr key={i}>{row.map((x, j) => <td key={j}><Text>{x}</Text></td>)}</tr>)}</tbody>
      </table>
    )
    case 'picture': {
      const { src, width, height } = pictureOf(block.name)
      return (
        <figure>
          <a href={src} target="_blank" rel="noreferrer" title="Open the picture in full size"><img src={src} width={width} height={height} alt={block.caption} loading="lazy" /></a>
          <figcaption><b>Figure {block.number}.</b> {block.caption}</figcaption>
        </figure>
      )
    }
  }
}

/** A long name of a file or a setting, and an address, only breaks between its parts. */
const Code = ({ children }: { children: string }) => <code>{children.split(/:\/\/|,/.test(children) ? /(?<=[/.,:])/ : /(?<=[/_])/).map((x, i) => <Fragment key={i}>{i > 0 && <wbr />}{x}</Fragment>)}</code>

function Commands({ text }: { text: string }) {
  const [said, setSaid] = useState('Copy')
  return (
    <div className="manual-code">
      <pre tabIndex={0}>{text}</pre>
      <button type="button" className="small" onClick={() => { void copyText(text).then((done) => setSaid(done ? 'Copied' : 'Not possible here')) }} onBlur={() => setSaid('Copy')}>{said}</button>
    </div>
  )
}

/** **Bold**, `keys`, [links](#id) to another section, and [links](address) out of the page in a text. */
export function Text({ children }: { children: string }) {
  const { name, outside, fileOf } = useContext(Page)
  return children.split(/(\*\*.+?\*\*|`[^`]+`|\[[^\]]+\]\([^)\s]+\))/).map((part, i) => {
    const link = /^\[(.+)\]\((.+)\)$/.exec(part)
    const code = /^`(.+)`$/.exec(part)?.[1]
    const file = code && fileOf?.(code)
    return (
      <Fragment key={i}>{
        link ? link[2]!.startsWith('#') ? <a href={`#/${name}/${link[2]!.slice(1)}`}>{link[1]}</a> : <a href={outside?.(link[2]!)} target="_blank" rel="noreferrer">{link[1]}</a>
          : part.startsWith('**') ? <b><Text>{part.slice(2, -2)}</Text></b>
            : file ? <a href={file} target="_blank" rel="noreferrer"><Code>{code}</Code></a>
              : code ? <Code>{code}</Code>
                : part
      }</Fragment>
    )
  })
}
