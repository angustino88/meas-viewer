/** Lets the browser save something that was made in this page. */
export function download(blob: Blob, name: string) {
  const address = URL.createObjectURL(blob)
  downloadFrom(address, name)
  setTimeout(() => URL.revokeObjectURL(address), 60_000)
}

/** Straight from the server to the disk, so the file can be larger than the memory. */
export function downloadFrom(address: string, name: string) {
  const link = document.createElement('a')
  link.href = address
  link.download = name
  link.click()
}
