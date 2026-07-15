/** Formatting helpers. All monetary inputs are integer cents. */

const FALLBACK_CURRENCY = 'USD'

function currencyFormatter(currency: string | null | undefined): Intl.NumberFormat {
  const code = currency && currency.trim() ? currency : FALLBACK_CURRENCY
  try {
    return new Intl.NumberFormat(undefined, { style: 'currency', currency: code })
  } catch {
    return new Intl.NumberFormat(undefined, {
      style: 'currency',
      currency: FALLBACK_CURRENCY,
    })
  }
}

export function formatMoney(
  cents: number,
  currency: string | null | undefined,
): string {
  return currencyFormatter(currency).format(cents / 100)
}

/** Formats with an explicit "+" for positive amounts. */
export function formatMoneySigned(
  cents: number,
  currency: string | null | undefined,
): string {
  const formatted = formatMoney(cents, currency)
  return cents > 0 ? `+${formatted}` : formatted
}

/** Compact form for chart axes, e.g. "$1.2K". */
export function formatMoneyCompact(
  cents: number,
  currency: string | null | undefined,
): string {
  const code = currency && currency.trim() ? currency : FALLBACK_CURRENCY
  try {
    return new Intl.NumberFormat(undefined, {
      style: 'currency',
      currency: code,
      notation: 'compact',
      maximumFractionDigits: 1,
    }).format(cents / 100)
  } catch {
    return formatMoney(cents, code)
  }
}

/** 0.234 -> "23%" (digits controls decimal places). */
export function formatPercent(ratio: number, digits = 0): string {
  return `${(ratio * 100).toFixed(digits)}%`
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleDateString(undefined, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  })
}

export function formatDateShort(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
}

/** "14:05" from an ISO timestamp. */
export function formatTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
}

/** Signed delta like "+12%" for month-over-month movement. */
export function formatDeltaPercent(ratio: number): string {
  const pct = Math.round(ratio * 100)
  return `${pct > 0 ? '+' : ''}${pct}%`
}

export function classNames(
  ...parts: Array<string | false | null | undefined>
): string {
  return parts.filter(Boolean).join(' ')
}
