import { Icon } from '../../shared/ui'
import { setAiWhere, useAiWhere } from './ai'

/** Which messages and channels the AI may see. The same for all recordings. `setting`: among the settings of a question, which all have an icon */
export function AiWhere({ disabled, setting = false }: { disabled: boolean; setting?: boolean }) {
  const where = useAiWhere((s) => s.where)
  return (
    <label className="ai-where" title="Messages and channels, separated by commas. ESP* matches names that start with ESP, and -Diag* excludes names that start with Diag. Only matching signals are sent to the AI">
      {setting ? <span className="ask-label"><Icon name="filter" /> Look only in</span> : 'Look only in'}
      <input type="text" value={where} maxLength={500} disabled={disabled} spellCheck={false} autoComplete="off" placeholder="All messages, or ESP*, CAN 1, -Diag*" onChange={(e) => setAiWhere(e.target.value)} />
    </label>
  )
}
