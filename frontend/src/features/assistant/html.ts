const SIGNS: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }
/** Texts come from files, people and the AI, so nothing in them can be a part of the page. */
export const escape = (text: string) => text.replace(/[&<>"']/g, (x) => SIGNS[x]!)
