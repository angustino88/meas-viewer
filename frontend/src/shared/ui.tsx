import { type ButtonHTMLAttributes, type ReactNode, useEffect, useId, useRef } from 'react'
import { type IconName, ICONS } from './icons'
import { useTheme } from './theme'
import { isVideo } from './videos'

export type { IconName }

export function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth={name === 'grip' ? 3 : name === 'dots' || name === 'scatter' ? 2.2 : 1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={ICONS[name]} />
    </svg>
  )
}

interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  icon: IconName
  label: string
}
export const IconButton = ({ icon, label, className = '', ...rest }: IconButtonProps) => (
  <button type="button" className={`icon-button ${icon === 'trash' ? 'deletes' : ''} ${className}`} aria-label={label} title={label} {...rest}>
    <Icon name={icon} />
  </button>
)

export function ThemeButton() {
  const { theme, toggle } = useTheme()
  return <IconButton icon={theme === 'dark' ? 'sun' : 'moon'} label={`Use ${theme === 'dark' ? 'light' : 'dark'} colors`} onClick={toggle} />
}

/** What a file contains: signals over time, frames of buses, a video, or other files. */
export const formatName = (format: string) => (format === 'bytesoup' ? 'BS' : format.toUpperCase())
export const FormatBadge = ({ format }: { format: string }) => (
  <span className="format" title={format === 'zip' ? 'ZIP with recordings' : isVideo(format) ? 'Video of a recording' : format === 'blf' || format === 'asc' ? 'Bus log' : 'Measurement file'}>
    <Icon name={format === 'zip' ? 'box' : isVideo(format) ? 'video' : format === 'blf' || format === 'asc' ? 'frames' : 'wave'} size={15} />
    {formatName(format)}
  </span>
)

/** With `onClose` it can be closed. */
export const Notice = ({ tone, children, onClose }: { tone: 'warning' | 'error'; children: ReactNode; onClose?: () => void }) => (
  <div className={`notice ${tone}`} role={tone === 'error' ? 'alert' : 'status'}>
    <Icon name="warning" />
    <div>{children}</div>
    {onClose && <IconButton icon="close" label="Close this message" onClick={onClose} />}
  </div>
)

export const Spinner = ({ label }: { label: string }) => (
  <span className="spinner" role="status"><i aria-hidden="true" />{label}</span>
)

/** `actions` are in the row of the title. */
/** `mayClose`: asks before something that was typed is lost. */
export function Dialog({ title, actions, open, onClose, mayClose = () => true, className = '', children }: { title: string; actions?: ReactNode; open: boolean; onClose: () => void; mayClose?: () => boolean; className?: string; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const id = useId()
  useEffect(() => {
    if (!open) return dialog.current!.close()
    dialog.current!.showModal()
    dialog.current!.querySelector<HTMLElement>('input:not([type=radio]), input:checked, textarea')?.focus() // otherwise the close button gets it. Of radio buttons, the chosen one
  }, [open])
  // React also tells a dialog when another one inside of it is closed.
  return (
    <dialog ref={dialog} className={`dialog ${className}`} aria-labelledby={id} onCancel={(e) => { if (e.target === e.currentTarget && !mayClose()) e.preventDefault() }} onClose={(e) => { if (e.target === e.currentTarget) onClose() }} onClick={(e) => { if (e.target === e.currentTarget && mayClose()) onClose() }}>
      <div>
        <header>
          <h2 id={id}>{title}</h2>
          {open && actions}
          <IconButton icon="close" label="Close" onClick={() => { if (mayClose()) onClose() }} />
        </header>
        {open && children}
      </div>
    </dialog>
  )
}

/** Instead of a content that is not there yet: what will be here, and with `action` how to get it. */
export const Empty = ({ icon, action, children }: { icon: IconName; action?: ReactNode; children: ReactNode }) => (
  <div className="empty blank">
    <span className="blank-mark"><Icon name={icon} size={22} /></span>
    <p>{children}</p>
    {action}
  </div>
)

/** How much of a limit is used: 0 to 1, or more when it was exceeded */
/** A number of a page about all, with what it is made of. */
export const Tile = ({ label, value, about, children }: { label: string; value: string; about: string; children?: ReactNode }) => (
  <div className="card tile"><span>{label}</span><b>{value}</b>{children}<span className="muted small">{about}</span></div>
)

/** `warn`: from which part on it warns */
export const Meter = ({ part, warn = 0.9 }: { part: number; warn?: number }) => <span className={`meter ${part >= 1 ? 'critical' : part >= warn ? 'warning' : ''}`}><i style={{ width: `${Math.min(100, Math.max(0, part) * 100)}%` }} /></span>
