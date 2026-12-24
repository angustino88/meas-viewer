import { setAiWhere, useAiWhere } from './ai'

/** Which messages and channels the AI may see. The same for all recordings. */
export function AiWhere({ disabled }: { disabled: boolean }) {
  const where = useAiWhere((s) => s.where)
  return (
    <label className="ai-where" title="Messages and channels, with commas between them. ESP* starts with ESP, and -Diag* leaves out what starts with Diag. The AI gets no signals of the others">
      Look only in
      <input type="text" value={where} maxLength={500} disabled={disabled} spellCheck={false} autoComplete="off" placeholder="All messages, or ESP*, CAN 1, -Diag*" onChange={(e) => setAiWhere(e.target.value)} />
    </label>
  )
}
