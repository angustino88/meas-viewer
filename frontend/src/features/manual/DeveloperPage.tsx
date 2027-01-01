import { DEVELOPER, fileOf, outside, pictureOf } from './developer'
import { Text, TextPage } from './TextPage'

/** How Meadas is built. Only Administration leads to it, but everybody who has signed in can open the address: nothing in it is secret. */
export default function DeveloperPage({ section }: { section?: string }) {
  const { title, intro, sections } = DEVELOPER
  return <TextPage name="developer" title={title} tab="For developers" search="Search this page" sections={sections} section={section} pictureOf={pictureOf} outside={outside} fileOf={fileOf} below={<p><Text>{intro}</Text></p>} />
}
