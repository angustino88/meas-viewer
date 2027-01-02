import { useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import { Icon } from '../../shared/ui'
import { addPictures, MOST_PICTURES, PICTURES } from './feedback'

/** Pictures to send: chosen, dropped anywhere on the page, or pasted. Only for a dialog, because everything below it does nothing then. */
export function PictureField({ pictures, change }: { pictures: File[]; change: (pictures: File[]) => void }) {
  const input = useRef<HTMLInputElement>(null)
  const [problem, setProblem] = useState('')
  const add = (files: File[]) => {
    const x = addPictures(pictures, files)
    setProblem(x.problem)
    change(x.pictures)
  }
  const latest = useRef(add)
  useEffect(() => { latest.current = add })
  useEffect(() => {
    const paste = (e: ClipboardEvent) => {
      const files = [...(e.clipboardData?.files ?? [])]
      // Word and Excel also copy a picture of the text. Then the text is wanted.
      if (!files.length || e.clipboardData!.types.includes('text/plain')) return
      e.preventDefault()
      latest.current(files)
    }
    // Without this, the browser would leave the page and show the file.
    const over = (e: DragEvent) => { if (e.dataTransfer?.types.includes('Files')) e.preventDefault() }
    const drop = (e: DragEvent) => {
      if (!e.dataTransfer?.types.includes('Files')) return
      e.preventDefault()
      latest.current([...e.dataTransfer.files])
    }
    addEventListener('paste', paste)
    addEventListener('dragover', over)
    addEventListener('drop', drop)
    return () => { removeEventListener('paste', paste); removeEventListener('dragover', over); removeEventListener('drop', drop) }
  }, [])
  return (
    <div className="picture-field">
      <button type="button" disabled={pictures.length >= MOST_PICTURES} title="PNG, JPEG or WebP, up to 5 MB. You can also paste a picture with Ctrl+V, or drop it here" onClick={() => input.current!.click()}><Icon name="camera" /> Add picture</button>
      <input ref={input} type="file" hidden multiple accept={PICTURES.join()} aria-label="Pictures" onChange={(e) => { add([...(e.target.files ?? [])]); e.target.value = '' }} />
      <span className="muted small">{pictures.length ? 'Make sure that the pictures contain no confidential information.' : 'or paste it. Only the sender and the administrators can see this.'}</span>
      {problem && <p className="error-text" role="alert">{problem}</p>}
      {pictures.length > 0 && (
        <ul className="pictures" aria-label="Added pictures">
          {pictures.map((x, i) => <li key={i}><Preview file={x} /><button type="button" className="icon-button" aria-label={`Remove picture ${i + 1}`} title="Remove" onClick={() => { setProblem(''); change(pictures.filter((_, k) => k !== i)) }}><Icon name="close" size={12} /></button></li>)}
        </ul>
      )}
    </div>
  )
}

function Preview({ file }: { file: File }) {
  const [url, setUrl] = useState<string>()
  useEffect(() => {
    const made = URL.createObjectURL(file)
    setUrl(made)
    return () => URL.revokeObjectURL(made)
  }, [file])
  return <img src={url} alt={file.name} title={file.name} />
}

/** Pictures that were sent. A click shows one in its full size. */
export const Pictures = ({ of, ids }: { of: string; ids: string[] }) => ids.length > 0 && (
  <ul className="pictures sent">
    {ids.map((x, i) => <li key={x}><a href={api.feedbackPicture(of, x)} target="_blank" rel="noreferrer" title="Show it in full size"><img src={api.feedbackPicture(of, x)} alt={`Picture ${i + 1}`} /></a></li>)}
  </ul>
)
