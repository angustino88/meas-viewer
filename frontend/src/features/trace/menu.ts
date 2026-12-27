import type { KeyboardEvent } from 'react'
import { windowOf } from '../../shared/windows'

/** Opens a menu at the pointer, and moves it where the window ends. */
export function placeMenu(menu: HTMLElement, x: number, y: number) {
  menu.showPopover()
  const { innerWidth, innerHeight } = windowOf(menu)
  const { width, height } = menu.getBoundingClientRect()
  Object.assign(menu.style, { left: `${Math.max(Math.min(x, innerWidth - width - 8), 8)}px`, top: `${Math.max(Math.min(y, innerHeight - height - 8), 8)}px` })
  menu.querySelector<HTMLElement>('button:enabled')?.focus()
}

export function moveFocus(menu: HTMLElement, e: KeyboardEvent) {
  if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
  e.preventDefault()
  const all = [...menu.querySelectorAll<HTMLElement>('button:enabled')]
  all.at((all.indexOf(menu.ownerDocument.activeElement as HTMLElement) + (e.key === 'ArrowDown' ? 1 : -1)) % all.length)?.focus()
}
