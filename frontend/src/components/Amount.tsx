import { createContext, useContext } from 'react'
import { classNames, formatMoney, formatMoneySigned } from '../lib/format'

/**
 * Privacy Mode: when enabled, every amount on screen is blurred and
 * unselectable. Components read the flag from this context; the <Amount>
 * component (and the `usePrivacyClass` helper for charts) apply the blur.
 */
export const PrivacyContext = createContext(false)

export function usePrivacy(): boolean {
  return useContext(PrivacyContext)
}

/** Class to slap on any element whose content is a monetary amount. */
export function usePrivacyClass(): string {
  return usePrivacy() ? 'blur-sm select-none' : ''
}

interface AmountProps {
  cents: number
  currency: string | null | undefined
  /** Render an explicit + for positive values. */
  signed?: boolean
  className?: string
}

export function Amount({ cents, currency, signed = false, className }: AmountProps) {
  const privacy = usePrivacy()
  const text = signed
    ? formatMoneySigned(cents, currency)
    : formatMoney(cents, currency)
  return (
    <span
      className={classNames('tabular', className, privacy && 'blur-sm select-none')}
    >
      {text}
    </span>
  )
}
