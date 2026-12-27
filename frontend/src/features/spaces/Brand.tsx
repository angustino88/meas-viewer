import { Icon } from '../../shared/ui'
import { useChosen } from './spaces'

/** The name of the tool at the top left. It leads to the start of the workspace, where "All files" goes back to the folder that was open. */
export const Brand = () => (
  <a className="brand" href="#/" title="To the start: all files" onClick={() => useChosen.setState({ folder: null })}><Icon name="wave" size={20} /><h1>Meadas</h1></a>
)
