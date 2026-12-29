const KEY = 'asked-back', QUIET = 12 * 3_600_000 // ms

/** Whether Meadas may ask “What was it?” now. It leaves people alone for some hours after each answer, and when they have closed the question. */
export const asks = () => { try { return Date.now() - (Number(localStorage.getItem(KEY)) || 0) > QUIET } catch { return true } }
export const enough = () => { try { localStorage.setItem(KEY, String(Date.now())) } catch { /* storage full or not available */ } }
