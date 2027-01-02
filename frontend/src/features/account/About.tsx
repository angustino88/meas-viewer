import { create } from 'zustand'
import { formatBuilt } from '../../shared/format'
import { Dialog, Icon } from '../../shared/ui'
import { useAuthors } from '../login/Login'

/** The window is there once, over all pages. */
const useDialog = create<{ open: boolean }>()(() => ({ open: false }))
const close = () => useDialog.setState({ open: false })

/** Three signals behind the name, as on the start page: speed, engine speed and brake pressure */
const CURVES = [
  'M150 124C230 122 262 96 300 74S390 30 440 14',
  'M150 130C215 128 240 104 262 100L268 114C300 104 318 86 336 82L342 96C376 84 408 70 440 64',
  'M150 135H282C296 134 298 108 308 108S318 122 326 118S338 106 346 112S362 136 384 136H440',
]

/** In the account, only where the server says who made the tool. */
export function AboutButton({ onOpen }: { onOpen: () => void }) {
  if (!useAuthors().length) return null
  return <button type="button" onClick={() => { onOpen(); useDialog.setState({ open: true }) }}>About Meadas</button>
}

export function AboutDialog() {
  const { open } = useDialog()
  const authors = useAuthors()
  return (
    <Dialog title="About Meadas" className="about-dialog" open={open} onClose={close}>
      <div className="about-banner">
        <svg viewBox="0 0 440 150" preserveAspectRatio="xMaxYMid slice" fill="none" strokeWidth="2" strokeLinejoin="round" aria-hidden="true">
          {CURVES.map((d, i) => <path key={d} d={d} className={`curve-${i + 1}`} />)}
        </svg>
        <p className="tool">Meadas</p>
        <p>Measurement Data Analysis System</p>
      </div>
      <dl className="about-facts">
        <dt>Developed by</dt>{authors.map((name, i) => <dd key={i}><b>{name}</b></dd>)}
        <dt>Version</dt><dd>{formatBuilt(__BUILT__)}</dd>
      </dl>
      <footer><a className="button" href="#/manual" target="_blank" title="Step-by-step instructions, in a new tab"><Icon name="book" /> Manual</a></footer>
    </Dialog>
  )
}
