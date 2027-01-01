import { inLine } from '../account/authors'
import { useAuthors } from '../login/Login'
import { pictureOf, SECTIONS } from './content'
import { TextPage } from './TextPage'

/** The whole user manual */
export default function ManualPage({ section }: { section?: string }) {
  const authors = useAuthors()
  return <TextPage name="manual" title="User manual" search="Search the manual" sections={SECTIONS} section={section} pictureOf={pictureOf} below={authors.length > 0 && <p className="muted">Developed by {inLine(authors)}</p>} />
}
