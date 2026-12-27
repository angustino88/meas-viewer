type Win = Window & typeof globalThis

let used: Win | null = null

/** A second window of this page. What is opened by a click there, such as a dialog, belongs there too. */
export function watchWindow(win: Window) {
  const own = win as Win
  for (const type of ['pointerdown', 'keydown'] as const) {
    own.addEventListener(type, () => { used = own }, true)
    window.addEventListener(type, () => { used = window }, true)
  }
}

/** Where the user has clicked or typed last. */
export const usedWindow = (): Win => (used && !used.closed ? used : window)

export const windowOf = (element: Element): Win => (element.ownerDocument.defaultView ?? window) as Win
