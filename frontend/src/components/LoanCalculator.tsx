import { useMemo, useState } from 'react'
import type { LoanAffordabilityData } from '../api/types'
import { Amount } from './Amount'
import { formatPercent } from '../lib/format'

interface LoanCalculatorProps {
  data: LoanAffordabilityData
  currency: string
}

/**
 * Client-side affordability estimate:
 *   P = EMI * (1 - (1 + r)^-n) / r,  r = annualRate/12, n = years*12
 * EMI is the backend-computed max sustainable EMI in cents.
 */
export function LoanCalculator({ data, currency }: LoanCalculatorProps) {
  const [ratePct, setRatePct] = useState(() =>
    Math.min(15, Math.max(1, data.example_rate * 100)),
  )
  const [years, setYears] = useState(() =>
    Math.min(30, Math.max(1, data.example_years)),
  )

  const principalCents = useMemo(() => {
    const emi = data.max_emi_cents
    const r = ratePct / 100 / 12
    const n = years * 12
    if (n <= 0 || emi <= 0) return 0
    if (r === 0) return emi * n
    return Math.round((emi * (1 - Math.pow(1 + r, -n))) / r)
  }, [data.max_emi_cents, ratePct, years])

  return (
    <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-4">
      <div className="grid grid-cols-2 gap-4">
        <div>
          <p className="text-xs text-slate-500">Max sustainable EMI</p>
          <Amount
            cents={data.max_emi_cents}
            currency={currency}
            className="text-lg font-semibold text-slate-900"
          />
          <p className="mt-0.5 text-[11px] text-slate-400">
            from a monthly surplus of{' '}
            <Amount cents={data.monthly_surplus_cents} currency={currency} />
            {data.existing_emi_cents > 0 && (
              <>
                {' '}
                after existing EMIs of{' '}
                <Amount cents={data.existing_emi_cents} currency={currency} />
              </>
            )}
          </p>
        </div>
        <div>
          <p className="text-xs text-slate-500">You could borrow about</p>
          <Amount
            cents={principalCents}
            currency={currency}
            className="text-lg font-semibold text-blue-900"
          />
          <p className="mt-0.5 text-[11px] text-slate-400">
            at {ratePct.toFixed(2)}% over {years} {years === 1 ? 'year' : 'years'}
          </p>
        </div>
      </div>

      <div className="mt-4 space-y-3">
        <label className="block">
          <span className="flex justify-between text-xs text-slate-600">
            <span>Interest rate</span>
            <span className="tabular font-medium text-slate-900">
              {ratePct.toFixed(2)}%
            </span>
          </span>
          <input
            type="range"
            min={1}
            max={15}
            step={0.25}
            value={ratePct}
            onChange={(e) => setRatePct(Number(e.target.value))}
            className="mt-1 w-full accent-blue-900"
          />
        </label>
        <label className="block">
          <span className="flex justify-between text-xs text-slate-600">
            <span>Term</span>
            <span className="tabular font-medium text-slate-900">
              {years} {years === 1 ? 'year' : 'years'}
            </span>
          </span>
          <input
            type="range"
            min={1}
            max={30}
            step={1}
            value={years}
            onChange={(e) => setYears(Number(e.target.value))}
            className="mt-1 w-full accent-blue-900"
          />
        </label>
      </div>

      <p className="mt-3 text-[11px] leading-relaxed text-slate-400">
        Illustrative estimate, not credit advice. Assumes{' '}
        {formatPercent(data.dti_cap)} debt-to-income cap.
      </p>
    </div>
  )
}
