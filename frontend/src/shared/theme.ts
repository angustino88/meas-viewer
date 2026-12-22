import { create } from 'zustand'

type Theme = 'light' | 'dark'

function initial(): Theme {
  try {
    const saved = localStorage.getItem('theme')
    if (saved === 'light' || saved === 'dark') return saved
  } catch { /* storage not available */ }
  return matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

export const useTheme = create<{ theme: Theme; toggle: () => void }>()((set, get) => ({
  theme: initial(),
  toggle: () => {
    const theme = get().theme === 'dark' ? 'light' : 'dark'
    set({ theme })
    apply(theme)
    try {
      localStorage.setItem('theme', theme)
    } catch { /* storage not available */ }
  },
}))

function apply(theme: Theme) {
  document.documentElement.dataset.theme = theme
}
apply(useTheme.getState().theme)

/** Resolved CSS variables, for drawing on a canvas. */
export const cssVar = (name: string) =>
  getComputedStyle(document.documentElement).getPropertyValue(name).trim()
