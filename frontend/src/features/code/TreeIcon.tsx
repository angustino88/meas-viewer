import type { CSSProperties } from 'react'
import { Icon } from '../../shared/ui'
import { kindOf } from './fileKinds'

export const kindColor = (name: string) => ({ '--kind': `var(--type-${kindOf(name).color})` }) as CSSProperties

export const FileBadge = ({ name }: { name: string }) => <span className="file-badge" style={kindColor(name)} aria-hidden="true">{kindOf(name).mark}</span>
export const TreeIcon = ({ name, folder, open }: { name: string; folder: boolean; open: boolean }) => (
  folder ? <span className="tree-folder"><Icon name={open ? 'folderOpen' : 'folder'} size={18} /></span> : <FileBadge name={name} />
)
