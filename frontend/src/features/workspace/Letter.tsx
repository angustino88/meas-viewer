import { useWorkspace } from './store'

/** Which recording a signal belongs to. Shown only while recordings are compared. */
export function Letter({ recording }: { recording: string | null }) {
  const letter = useWorkspace((s) => (s.compared.length ? s.compared.find((c) => c.id === recording)?.letter ?? 'A' : null))
  return letter && <b className="letter">{letter}</b>
}
