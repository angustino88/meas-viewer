/** Amounts are whole millionths of the currency, as on the server in services/money.py. */
export const ONE = 1_000_000
const CENT = ONE / 100
const SIGNS: Record<string, string> = { EUR: '€', USD: '$', GBP: '£' }

/** To cents. Half a cent goes up, also below zero as with its opposite. */
const rounded = (amount: number) => Math.sign(amount) * Math.floor((Math.abs(amount) + CENT / 2) / CENT) * CENT

const written = (amount: number, currency: string, least: number, most = least) =>
  `${amount < 0 ? '-' : ''}${SIGNS[currency] ?? `${currency} `}${(Math.abs(amount) / ONE).toLocaleString('en-GB', { minimumFractionDigits: least, maximumFractionDigits: most })}`

/** “€1,234.50”, or “CHF 1,234.50” */
export const formatMoney = (amount: number, currency: string) => written(rounded(amount), currency, 2)
/** A limit or an axis, which is a round number: “€900” */
export const formatRound = (amount: number, currency: string) => written(rounded(amount), currency, rounded(amount) % ONE ? 2 : 0)
/** A price, which can be less than a cent: “€0.075” */
export const formatPrice = (amount: number, currency: string) => written(amount, currency, 2, 6)

/** What is in a field for an amount. Empty: null, and no number: undefined */
export function readAmount(text: string): number | null | undefined {
  if (!text.trim()) return null
  const amount = Math.round(Number(text.replace(',', '.')) * ONE)
  return Number.isFinite(amount) ? amount : undefined
}
export const amountText = (amount: number | null) => (amount === null ? '' : String(amount / ONE))

/** “January 2027” of its first day */
export const monthName = (month: string, year = true) => new Date(month).toLocaleDateString('en-GB', { month: 'long', ...(year && { year: 'numeric' }), timeZone: 'UTC' })
