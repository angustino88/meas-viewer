import { usedWindow } from './windows'

/** Without https, browsers only offer the old way to copy. */
export async function copyText(text: string): Promise<boolean> {
  const { navigator, document } = usedWindow() // a window without the focus must not copy
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    const field = document.createElement('textarea')
    field.value = text
    field.style.cssText = 'position: fixed; opacity: 0'
    document.body.append(field)
    const before = document.activeElement as HTMLElement | null
    field.select()
    const done = document.execCommand('copy')
    field.remove()
    before?.focus()
    return done
  }
}
