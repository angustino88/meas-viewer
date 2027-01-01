import { DEVELOPER, fileOf, outside, pictureOf } from './developer'
import { Text, TextPage } from './TextPage'

/** How Meadas is built, for administrators. Its text is in the files of the web page, which are not behind the login: nothing in it may be secret. */
export default function DeveloperPage({ section }: { section?: string }) {
  const { title, intro, sections } = DEVELOPER
  return <TextPage name="developer" title={title} tab="For developers" search="Search this page" sections={sections} section={section} pictureOf={pictureOf} outside={outside} fileOf={fileOf} below={<p><Text>{intro}</Text></p>} />
}
