import { type ButtonHTMLAttributes, type ReactNode, useEffect, useId, useRef } from 'react'
import { useTheme } from './theme'
import { isVideo } from './videos'

const ICONS = {
  back: 'M15 5l-7 7 7 7',
  close: 'M6 6l12 12M18 6L6 18',
  plus: 'M12 5v14M5 12h14',
  layers: 'M8 4h12v12M4 8h12v12H4z',
  up: 'M6 15l6-6 6 6',
  down: 'M6 9l6 6 6-6',
  right: 'M9 6l6 6-6 6',
  search: 'M11 4a7 7 0 100 14 7 7 0 000-14zM16 16l5 5',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 9a3 3 0 100 6 3 3 0 000-6z',
  eyeOff: 'M3 3l18 18M6 7c-2.600 1.700-4 5-4 5s4 7 10 7c1.800 0 3.400-.6 4.800-1.500M10 5.200A10 10 0 0112 5c6 0 10 7 10 7s-.8 1.500-2.300 3',
  sun: 'M12 8a4 4 0 100 8 4 4 0 000-8zM12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.500 1.500M17.500 17.500L19 19M5 19l1.500-1.500M17.500 6.500L19 5',
  moon: 'M20 14A8 8 0 0110 4a8 8 0 1010 10z',
  trash: 'M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13',
  folder: 'M3 6h6l2 2h10v11H3z',
  folderOpen: 'M3 19V6h6l2 2h8v3M3 19l3-8h16l-3 8z',
  folderIn: 'M3 6h6l2 2h10v11H3zM12 16.500v-5.500M9.500 13l2.500-2.500 2.500 2.500',
  openAll: 'M7 4l5 5 5-5M7 13l5 5 5-5', closeAll: 'M7 9l5-5 5 5M7 18l5-5 5 5',
  file: 'M6 3h8l4 4v14H6zM14 3v4h4',
  zip: 'M6 3h8l4 4v14H6zM14 3v4h4M9.500 6h1.500M9.500 9h1.500M9.500 12h1.500M9 15h2.500v3H9z',
  branch: 'M7 3.500a2.300 2.300 0 100 4.600 2.300 2.300 0 000-4.600zM7 15.900a2.300 2.300 0 100 4.600 2.300 2.300 0 000-4.600zM17 5.500a2.300 2.300 0 100 4.600 2.300 2.300 0 000-4.600zM7 8.100v7.800M17 10.100c0 4-10 2-10 5.800',
  move: 'M3 6h6l2 2h10v11H3zM9 13.500h7M13 10.500l3 3-3 3',
  share: 'M9 11a3.500 3.500 0 100-7 3.500 3.500 0 000 7zM2 20c0-4 3-6 7-6s7 2 7 6M16 4.500a3.500 3.500 0 010 6M18.500 14.500c2.200.8 3.500 2.600 3.500 5.500',
  live: 'M12 10.5a1.5 1.5 0 100 3 1.5 1.5 0 000-3zM8.5 8.5a5 5 0 000 7M15.5 8.5a5 5 0 010 7M5.5 5.5a9.2 9.2 0 000 13M18.5 5.5a9.2 9.2 0 010 13',
  pin: 'M9 4h6l-1 7 4 3H6l4-3zM12 14v7',
  retry: 'M4 12a8 8 0 108-8 8 8 0 00-6 2.700M6 3v4h4',
  warning: 'M12 4l9 16H3zM12 10v4M12 17v.5',
  stepBack: 'M6 5v14M19 6l-8 6 8 6zM11 12H6',
  stepOn: 'M18 5v14M5 6l8 6-8 6zM13 12h5',
  undo: 'M8 5L4 9l4 4M4 9h10a6 6 0 010 12h-3',
  zoomIn: 'M10.500 4a6.500 6.500 0 100 13 6.500 6.500 0 000-13zM15.500 15.500L21 21M10.500 7.500v6M7.500 10.500h6',
  zoomOut: 'M10.500 4a6.500 6.500 0 100 13 6.500 6.500 0 000-13zM15.500 15.500L21 21M7.500 10.500h6',
  target: 'M12 5a7 7 0 100 14 7 7 0 000-14zM12 2v5M12 17v5M2 12h5M17 12h5',
  fitY: 'M5 3h14M5 21h14M12 6.500v11M9 9l3-3 3 3M9 15l3 3 3-3',
  stack: 'M4 4v16M7 7c3-3 5 3 8 0s3-1 5 0M7 12.500c3-3 5 3 8 0s3-1 5 0M7 18c3-3 5 3 8 0s3-1 5 0',
  home: 'M4 11l8-7 8 7M6 9.500V20h12V9.500',
  grid: 'M4 4h16v16H4zM4 9.300h16M4 14.700h16M9.300 4v16M14.700 4v16',
  dots: 'M4 17L9 9l6 5 5-8M4 17h.010M9 9h.010M15 14h.010M20 6h.010',
  only: 'M3 6h6M3 18h6M3 12h18M15 6h.5M19 6h.5M15 18h.5M19 18h.5',
  bell: 'M6 16V11a6 6 0 0112 0v5l1.500 2h-15zM10 20.500a2.200 2.200 0 004 0',
  mail: 'M3 6h18v13H3zM3.500 7l8.500 6.500L20.500 7',
  lock: 'M6 11h12v9H6zM8.500 11V8a3.500 3.500 0 017 0v3M12 14.500v2',
  star: 'M12 3.500l2.600 5.500 6 .8-4.400 4.200 1.100 6-5.300-2.900L6.700 20l1.100-6L3.400 9.800l6-.8z',
  checks: 'M3 6.500l2 2 3.500-4M3 16.500l2 2 3.500-4M12 7h9M12 17h9',
  chart: 'M4 20h16M7 20v-6M12 20V6M17 20v-9',
  guide: 'M12 6.500C10 5 7 4.500 3 5v13c4-.5 7 0 9 1.500 2-1.500 5-2 9-1.500V5c-4-.5-7 0-9 1.500zM12 6.500v13',
  ticket: 'M3 7h18v3.500a1.500 1.500 0 000 3V17H3v-3.500a1.500 1.500 0 000-3zM14.500 7v2M14.500 11v2M14.500 15v2',
  book: 'M5 4h12a2 2 0 012 2v14H7a2 2 0 01-2-2zM5 18a2 2 0 012-2h12M9 8h6M9 11.500h4',
  keyboard: 'M2 6h20v12H2zM6 10h.5M10 10h.5M14 10h.5M18 10h.5M7 14h10',
  sidebar: 'M4 5h16v14H4zM9.500 5v14',
  panel: 'M4 5h16v14H4zM4 14h16',
  upload: 'M12 16V5M7.500 9.500L12 5l4.500 4.500M5 19h14',
  wave: 'M2 13h3l3-7 4 12 3.500-9 2 4H22',
  frames: 'M3 7h18M3 12h18M3 17h18M8 5v4M14 10v4M10 15v4',
  box: 'M4 7l8-4 8 4v10l-8 4-8-4zM4 7l8 4 8-4M12 11v10',
  pause: 'M9 5v14M15 5v14',
  play: 'M7 5l12 7-12 7z',
  offline: 'M3 3l18 18M8.500 16a5 5 0 016 0M5 12.500a10 10 0 014-2.300M14 10.200a10 10 0 015 2.300M12 20h.010',
  check: 'M5 12.500l4.500 4.500L19 7.500',
  formula: 'M4 20c3 0 3-3 3.500-7S9 4 12 4M4.500 11h6M13 11l6 8M19 11l-6 8',
  edit: 'M4 20l1-4L16 5l3 3L8 19zM13.500 7.500l3 3',
  download: 'M12 5v11M7.500 11.500L12 16l4.500-4.500M5 20h14',
  layout: 'M4 5h16v14H4zM4 10h16M10 10v9',
  bars: 'M4 20h16M6 20v-5M10 20V9M14 20V5M18 20v-8',
  spectrum: 'M4 4v16h16M7 17l2-1 1.500-9 1.500 9 3 .5 1-5 1 5 3 .5',
  table: 'M4 5h16v14H4zM4 9.500h16M4 14.200h16M10 5v14',
  copy: 'M8 8h12v12H8zM16 8V4H4v12h4',
  scatter: 'M4 4v16h16M9 15h.010M12 11h.010M15 13h.010M13 7h.010M18 8h.010',
  compare: 'M3 8c3-4 5 4 9 0s6-4 9 0M3 16h4l2-3 4 6 2-3h6',
  comment: 'M4 5h16v11h-9l-4 4v-4H4z',
  feedback: 'M4 5h16v11h-9l-4 4v-4H4zM12 7.500v3.500M12 13.500v.010',
  bug: 'M8 10h8v5a4 4 0 01-8 0zM9.500 10V8.500a2.500 2.500 0 015 0V10M3.500 13H8M16 13h4.500M5 20l3.500-2.500M19 20l-3.500-2.500M5 6.500L8 10M19 6.500L16 10',
  question: 'M12 3a9 9 0 100 18 9 9 0 000-18zM9.500 9.500a2.500 2.500 0 115 0c0 1.700-2.500 2-2.500 4M12 16.500v.010',
  bookmark: 'M7 4h10v16l-5-4-5 4z',
  outside: 'M14 4h6v6M20 4l-9 9M18 13.500V20H4V6h6.500',
  inside: 'M12 6v6h6M12 12l8-8M18 15v5H4V6h5',
  full: 'M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5',
  small: 'M9 4v5H4M20 9h-5V4M15 20v-5h5M4 15h5v5',
  video: 'M4 7h11v10H4zM15 11l5-3v8l-5-3',
  camera: 'M4 8h4l1.500-3h5L16 8h4v11H4zM12 10a3.300 3.300 0 100 6.600 3.300 3.300 0 000-6.600z',
  swap: 'M7 4v15M3.500 15.500L7 19l3.500-3.500M17 20V5M13.500 8.500L17 5l3.500 3.500',
  code: 'M8 7l-5 5 5 5M16 7l5 5-5 5M13.500 5l-3 14',
  tabs: 'M3.500 19.500v-15h7V9h10v10.500zM10.500 4.500H17V9',
  columns: 'M4 5h16v14H4zM9.500 5v14M14.500 5v14',
  spark: 'M10.500 4l1.900 5.600L18 11.500l-5.600 1.900L10.500 19l-1.900-5.600L3 11.500l5.600-1.900zM18.500 3v4M16.500 5h4M19 16.500v4M17 18.500h4',
  grip: 'M9 6v.5M15 6v.5M9 12v.5M15 12v.5M9 18v.5M15 18v.5',
}
export type IconName = keyof typeof ICONS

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

/** How much of a limit is used: 0 to 1, or more when it was exceeded */
export const Meter = ({ part }: { part: number }) => <span className={`meter ${part >= 1 ? 'critical' : part >= 0.9 ? 'warning' : ''}`}><i style={{ width: `${Math.min(100, part * 100)}%` }} /></span>
