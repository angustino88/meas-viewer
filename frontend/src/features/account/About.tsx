import { create } from 'zustand'
import { Dialog, Icon } from '../../shared/ui'
import { useAuthor } from '../login/Login'

/** The window is there once, over all pages. */
const useDialog = create<{ open: boolean }>()(() => ({ open: false }))
const close = () => useDialog.setState({ open: false })

/** In the account, only where the server says who made the tool. */
export function AboutButton({ onOpen }: { onOpen: () => void }) {
  if (!useAuthor()) return null
  return <button type="button" onClick={() => { onOpen(); useDialog.setState({ open: true }) }}>About Meadas</button>
}

export function AboutDialog() {
  const { open } = useDialog()
  const author = useAuthor()
  return (
    <Dialog title="About Meadas" className="about-dialog" open={open} onClose={close}>
      <div className="about-tool">
        <Icon name="wave" size={52} />
        <p className="tool">Meadas</p>
        <p className="muted">Measurement Data Analysis System</p>
        <p className="author"><span className="muted">Created by</span><b>{author}</b></p>
        <a className="button" href="#/manual" target="_blank" title="Everything step by step, in a new tab"><Icon name="book" /> Manual</a>
      </div>
    </Dialog>
  )
}
