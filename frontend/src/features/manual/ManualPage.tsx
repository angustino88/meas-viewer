import { Fragment, type MouseEvent, useEffect, useRef, useState } from 'react'
import { printPage } from '../../shared/print'
import { useTitle } from '../../shared/title'
import { Icon, ThemeButton } from '../../shared/ui'
import { FeedbackButton } from '../feedback/FeedbackButton'
import { inLine } from '../account/authors'
import { useAuthors } from '../login/Login'
import { UserMenu } from '../account/UserMenu'
import { Brand } from '../spaces/Brand'
import { pictureOf, SECTIONS } from './content'
import { type Block, findSections, type Section } from './manual'

const address = (id: string) => `#/manual/${id}`
const show = (id: string) => document.getElementById(`manual-${id}`)?.scrollIntoView()

/** A click on the link to the place that is in the address already changes nothing there, so it has to scroll too. */
function follow(e: MouseEvent) {
  const to = (e.target as Element).closest('a')?.getAttribute('href')
  if (to && to === location.hash) show(to.slice(address('').length))
}

/** The whole user manual on one page, so that the browser can search and print all of it. */
export default function ManualPage({ section }: { section?: string }) {
  const page = useRef<HTMLDivElement>(null)
  const authors = useAuthors()
  const [search, setSearch] = useState('')
  const [reading, setReading] = useState(SECTIONS[0]!)
  const found = findSections(SECTIONS, search)

  useEffect(() => { if (section) show(section) }, [section])
  useTitle('User manual')

  /** The last heading that is above the upper part of the window. */
  function scrolled() {
    const top = page.current!.getBoundingClientRect().top + 120
    const at = SECTIONS.filter((s) => document.getElementById(`manual-${s.id}`)!.getBoundingClientRect().top <= top).at(-1)
    setReading(at ?? SECTIONS[0]!)
  }

  const link = (s: Section) => <a key={s.id} href={address(s.id)} className={s.number.includes('.') ? 'part' : ''} aria-current={!search.trim() && s === reading ? 'location' : undefined}><span>{s.number}</span>{s.title}</a>
  return (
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
            <input type="search" placeholder="Search the manual" aria-label="Search the manual" value={search} onChange={(e) => setSearch(e.target.value)} />
          </label>
          <nav aria-label={search.trim() ? 'Search results' : 'Contents'}>
            {search.trim()
              ? found.length ? found.map(link) : <p className="muted">Nothing found. Try fewer words.</p>
              : SECTIONS.filter((s) => s.id === s.chapter || s.chapter === reading.chapter).map(link)}
          </nav>
        </aside>
        <article>
          <div className="manual-head">
            <div><h2>User manual</h2>{authors.length > 0 && <p className="muted">Developed by {inLine(authors)}</p>}</div>
            <button type="button" title="On paper, or as a PDF file" onClick={() => printPage(page.current!)}><Icon name="download" /> Print or save as PDF</button>
          </div>
          {SECTIONS.map((s) => {
            const Heading = s.id === s.chapter ? 'h3' : 'h4'
            return (
              <section key={s.id}>
                <Heading id={`manual-${s.id}`}><span>{s.number}</span>{s.title}</Heading>
                <Blocks blocks={s.blocks} />
              </section>
            )
          })}
        </article>
      </main>
    </div>
  )
}

const Blocks = ({ blocks }: { blocks: Block[] }) => blocks.map((block, i) => <Shown key={i} block={block} />)

function Shown({ block }: { block: Block }) {
  switch (block.type) {
    case 'text': return <p><Text>{block.text}</Text></p>
    case 'question': return <p className="manual-question"><Text>{block.text}</Text></p>
    case 'answer': return <p><Text>{block.text}</Text></p>
    case 'steps': return <ol>{block.items.map((x) => <li key={x}><Text>{x}</Text></li>)}</ol>
    case 'list': return <ul>{block.items.map((x) => <li key={x}><Text>{x}</Text></li>)}</ul>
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

/** **Bold**, `keys` and [links](#id) in a text. */
const Text = ({ children }: { children: string }) => (
  <>{children.split(/(\*\*.+?\*\*|`[^`]+`|\[[^\]]+\]\(#[\w-]+\))/).map((part, i) => {
    const link = /^\[(.+)\]\(#(.+)\)$/.exec(part)
    return <Fragment key={i}>{link ? <a href={address(link[2]!)}>{link[1]}</a> : part.startsWith('**') ? <b>{part.slice(2, -2)}</b> : part.startsWith('`') ? <code>{part.slice(1, -1)}</code> : part}</Fragment>
  })}</>
)
