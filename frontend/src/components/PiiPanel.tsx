import type { PiiSummary } from '../api/types'
import { Card } from './Card'
import { Skeleton } from './Skeleton'
import { ShieldIcon } from './icons'

/** Small card summarising what PII was masked before display or AI. */
export function PiiPanel({ pii }: { pii: PiiSummary | null }) {
  const items: Array<{ label: string; count: number }> = pii
    ? [
        { label: 'account numbers', count: pii.account_numbers },
        { label: 'card numbers', count: pii.card_numbers },
        { label: 'IBANs', count: pii.ibans },
        { label: 'emails', count: pii.emails },
        { label: 'phone numbers', count: pii.phones },
        { label: 'names', count: pii.names },
      ]
    : []

  return (
    <Card className="p-5">
      <div className="flex items-center gap-2">
        <span className="flex h-8 w-8 items-center justify-center rounded-full bg-blue-900/10 text-blue-900">
          <ShieldIcon className="h-4 w-4" />
        </span>
        <div>
          <h2 className="text-sm font-semibold text-slate-900">Privacy shield</h2>
          <p className="text-xs text-slate-500">
            Masked before display or AI
          </p>
        </div>
      </div>
      {pii ? (
        <>
          <p className="mt-4 text-2xl font-semibold text-slate-900">
            {pii.total}
            <span className="ml-1.5 text-sm font-normal text-slate-500">
              items masked
            </span>
          </p>
          <ul className="mt-3 flex flex-wrap gap-1.5">
            {items.map((item) => (
              <li
                key={item.label}
                className={
                  item.count > 0
                    ? 'rounded-full bg-slate-100 px-2.5 py-1 text-xs text-slate-700'
                    : 'rounded-full bg-slate-50 px-2.5 py-1 text-xs text-slate-400'
                }
              >
                {item.count} {item.label}
              </li>
            ))}
          </ul>
        </>
      ) : (
        <div className="mt-4 space-y-2">
          <Skeleton className="h-7 w-24" />
          <Skeleton className="h-4 w-full" />
        </div>
      )}
    </Card>
  )
}
