import type { Insights, RecurringItem } from '../api/types'
import { Amount } from './Amount'
import { Card, CardHeader } from './Card'
import { classNames, formatDateShort } from '../lib/format'
import { RepeatIcon } from './icons'

const CADENCE_LABEL: Record<RecurringItem['cadence'], string> = {
  weekly: 'Weekly',
  biweekly: 'Every 2 weeks',
  monthly: 'Monthly',
  quarterly: 'Quarterly',
  annual: 'Annual',
}

function isSubscription(item: RecurringItem): boolean {
  return item.category.toLowerCase().includes('subscript')
}

/** Detected recurring payments (salary, rent, subscriptions…). */
export function RecurringCard({ insights }: { insights: Insights }) {
  const { recurring, currency } = insights

  return (
    <Card>
      <CardHeader
        title="Recurring payments"
        subtitle="Detected from repeating merchants and cadence"
      />
      {recurring.length === 0 ? (
        <p className="px-5 py-10 text-center text-sm text-slate-400">
          No recurring payments detected in this statement.
        </p>
      ) : (
        <ul className="divide-y divide-slate-100 px-2 pb-2">
          {recurring.map((item) => {
            const subscription = isSubscription(item)
            return (
              <li
                key={item.merchant_key}
                className={classNames(
                  'flex items-center gap-3 rounded-lg px-3 py-2.5',
                  subscription && 'bg-indigo-50/60',
                )}
              >
                <span
                  className={classNames(
                    'flex h-8 w-8 shrink-0 items-center justify-center rounded-full',
                    subscription
                      ? 'bg-indigo-100 text-indigo-700'
                      : 'bg-slate-100 text-slate-500',
                  )}
                >
                  <RepeatIcon className="h-3.5 w-3.5" />
                </span>
                <div className="min-w-0 grow">
                  <p className="truncate text-sm font-medium text-slate-900">
                    {item.merchant}
                  </p>
                  <p className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                    <span
                      className={classNames(
                        'rounded-full px-1.5 py-0.5 text-[11px] font-medium',
                        subscription
                          ? 'bg-indigo-100 text-indigo-700'
                          : 'bg-slate-100 text-slate-600',
                      )}
                    >
                      {CADENCE_LABEL[item.cadence]}
                    </span>
                    <span>{item.category}</span>
                    <span>· {item.occurrences}×</span>
                  </p>
                </div>
                <div className="shrink-0 text-right">
                  <Amount
                    cents={
                      item.direction === 'in'
                        ? Math.abs(item.typical_amount_cents)
                        : item.typical_amount_cents
                    }
                    currency={currency}
                    signed={item.direction === 'in'}
                    className={classNames(
                      'block text-sm font-semibold',
                      item.direction === 'in'
                        ? 'text-emerald-600'
                        : 'text-slate-900',
                    )}
                  />
                  <p className="mt-0.5 text-xs text-slate-400">
                    {item.next_expected_date
                      ? `Next ${formatDateShort(item.next_expected_date)}`
                      : `Last ${formatDateShort(item.last_date)}`}
                  </p>
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </Card>
  )
}
