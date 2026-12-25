/** Prints the page. On paper, dark colors only cost ink. Pictures that were not scrolled to are loaded first. */
export async function printPage(page?: HTMLElement) {
  await Promise.all([...(page?.querySelectorAll('img') ?? [])].map((img) => {
    img.loading = 'eager'
    return img.decode().catch(() => {}) // a missing picture must not stop the rest
  }))
  const root = document.documentElement
  const theme = root.dataset.theme
  root.dataset.theme = 'light'
  window.print()
  root.dataset.theme = theme
}
