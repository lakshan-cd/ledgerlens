import type { Insights } from '../api/types'
import { Amount } from './Amount'
import { Card, CardHeader } from './Card'
import { ArrowUpIcon } from './icons'

/** Unusual spending months/transactions vs the user's baseline. */
export function SpikesCard({ insights }: { insights: Insights }) {
  const { spikes, currency } = insights

  return (
    <Card>
      <CardHeader
        title="Spending spikes"
        subtitle="Months that stood out against your usual pattern"
      />
      {spikes.length === 0 ? (
        <p className="px-5 py-10 text-center text-sm text-slate-400">
          No unusual spending detected — steady as she goes.
        </p>
      ) : (
        <ul className="divide-y divide-slate-100 px-2 pb-2">
          {spikes.map((spike, i) => {
            const ratio =
              spike.baseline_cents > 0
                ? spike.amount_cents / spike.baseline_cents
                : null
            return (
              <li key={i} className="flex items-start gap-3 px-3 py-2.5">
                <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-amber-50 text-amber-600">
                  <ArrowUpIcon className="h-3.5 w-3.5" />
                </span>
                <div className="min-w-0 grow">
                  <p className="text-sm font-medium text-slate-900">
                    {spike.category} in {spike.month_label}
                  </p>
                  <p className="mt-0.5 text-xs text-slate-500">
                    <Amount
                      cents={spike.amount_cents}
                      currency={currency}
                      className="font-semibold text-slate-900"
                    />{' '}
                    vs your usual{' '}
                    <Amount
                      cents={spike.baseline_cents}
                      currency={currency}
                      className="font-medium"
                    />
                    {spike.kind === 'transaction' &&
                      ' — driven by a single transaction'}
                  </p>
                </div>
                {ratio !== null && ratio > 1 && (
                  <span className="shrink-0 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-700">
                    {ratio.toFixed(1)}×
                  </span>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </Card>
  )
}
