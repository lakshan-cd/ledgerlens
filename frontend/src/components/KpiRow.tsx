import type { ReactNode } from 'react'
import type { Insights, MonthlyPoint } from '../api/types'
import { Amount } from './Amount'
import { Card } from './Card'
import { Skeleton } from './Skeleton'
import { classNames, formatPercent } from '../lib/format'
import { ArrowDownIcon, ArrowUpIcon } from './icons'

interface KpiRowProps {
  insights: Insights | null
}

interface Delta {
  /** Relative change, e.g. 0.12 for +12%. */
  ratio: number | null
  /** Absolute change in raw units (cents or rate points). */
  diff: number
  good: boolean
  vsLabel: string
}

function computeDelta(
  monthly: MonthlyPoint[],
  pick: (m: MonthlyPoint) => number | null,
  upIsGood: boolean,
): Delta | null {
  if (monthly.length < 2) return null
  const cur = pick(monthly[monthly.length - 1])
  const prev = pick(monthly[monthly.length - 2])
  if (cur === null || prev === null) return null
  const diff = cur - prev
  const ratio = prev !== 0 ? diff / Math.abs(prev) : null
  return {
    ratio,
    diff,
    good: upIsGood ? diff >= 0 : diff <= 0,
    vsLabel: monthly[monthly.length - 2].month_label,
  }
}

function DeltaBadge({ delta, unit }: { delta: Delta | null; unit: 'pct' | 'pp' }) {
  if (!delta || delta.diff === 0) {
    return <p className="mt-1 text-xs text-slate-400">no change</p>
  }
  const up = delta.diff > 0
  const text =
    unit === 'pp'
      ? `${up ? '+' : ''}${(delta.diff * 100).toFixed(1)} pp`
      : delta.ratio !== null
        ? `${up ? '+' : ''}${Math.round(delta.ratio * 100)}%`
        : up
          ? 'up'
          : 'down'
  return (
    <p
      className={classNames(
        'mt-1 inline-flex items-center gap-1 text-xs font-medium',
        delta.good ? 'text-emerald-600' : 'text-red-600',
      )}
    >
      {up ? (
        <ArrowUpIcon className="h-3 w-3" />
      ) : (
        <ArrowDownIcon className="h-3 w-3" />
      )}
      {text}
      <span className="font-normal text-slate-400">vs {delta.vsLabel}</span>
    </p>
  )
}

function StatTile({
  label,
  value,
  delta,
  unit = 'pct',
}: {
  label: string
  value: ReactNode
  delta: Delta | null
  unit?: 'pct' | 'pp'
}) {
  return (
    <Card className="px-5 py-4">
      <p className="text-xs font-medium tracking-wide text-slate-500 uppercase">
        {label}
      </p>
      <div className="mt-1.5 text-2xl font-semibold text-slate-900">{value}</div>
      <DeltaBadge delta={delta} unit={unit} />
    </Card>
  )
}

function KpiSkeleton() {
  return (
    <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
      {Array.from({ length: 4 }, (_, i) => (
        <Card key={i} className="px-5 py-4">
          <Skeleton className="h-3 w-20" />
          <Skeleton className="mt-3 h-7 w-32" />
          <Skeleton className="mt-2.5 h-3 w-24" />
        </Card>
      ))}
    </div>
  )
}

export function KpiRow({ insights }: KpiRowProps) {
  if (!insights) return <KpiSkeleton />

  const { monthly, totals, currency, statement_type } = insights
  const isCreditCard = statement_type === 'credit_card'

  if (isCreditCard) {
    // Credit cards: no income or savings concept — show charges vs payments.
    const charges = monthly.reduce((sum, m) => sum + m.outflows_cents, 0)
    const payments = monthly.reduce((sum, m) => sum + m.inflows_cents, 0)
    return (
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatTile
          label="Charges"
          value={<Amount cents={charges} currency={currency} />}
          delta={computeDelta(monthly, (m) => m.outflows_cents, false)}
        />
        <StatTile
          label="Payments"
          value={<Amount cents={payments} currency={currency} />}
          delta={computeDelta(monthly, (m) => m.inflows_cents, true)}
        />
        <StatTile
          label="Net movement"
          value={<Amount cents={totals.net_cents} currency={currency} signed />}
          delta={computeDelta(monthly, (m) => m.net_cents, true)}
        />
        <StatTile
          label="Transactions"
          value={totals.transaction_count.toLocaleString()}
          delta={null}
        />
      </div>
    )
  }

  return (
    <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
      <StatTile
        label="Income"
        value={
          totals.income_cents !== null ? (
            <Amount cents={totals.income_cents} currency={currency} />
          ) : (
            <span className="text-slate-400">—</span>
          )
        }
        delta={computeDelta(monthly, (m) => m.income_cents, true)}
      />
      <StatTile
        label="Expenses"
        value={<Amount cents={totals.expenses_cents} currency={currency} />}
        delta={computeDelta(monthly, (m) => m.expenses_cents, false)}
      />
      <StatTile
        label="Savings rate"
        value={
          totals.savings_rate !== null ? (
            formatPercent(totals.savings_rate)
          ) : (
            <span className="text-slate-400">—</span>
          )
        }
        delta={computeDelta(monthly, (m) => m.savings_rate, true)}
        unit="pp"
      />
      <StatTile
        label="Net movement"
        value={<Amount cents={totals.net_cents} currency={currency} signed />}
        delta={computeDelta(monthly, (m) => m.net_cents, true)}
      />
    </div>
  )
}
