import { useMemo, useState } from 'react'
import type {
  LoanAffordabilityData,
  StatementAlert,
  Transaction,
} from '../api/types'
import { Amount } from './Amount'
import { Card } from './Card'
import { classNames, formatDate } from '../lib/format'
import { ChevronDownIcon } from './icons'
import { LoanCalculator } from './LoanCalculator'

interface AlertsPanelProps {
  alerts: StatementAlert[]
  transactions: Transaction[] | null
  currency: string
}

const SEVERITY_BORDER: Record<StatementAlert['severity'], string> = {
  high: 'border-l-red-500',
  warn: 'border-l-amber-500',
  info: 'border-l-slate-400',
}

const SEVERITY_TAG: Record<StatementAlert['severity'], string> = {
  high: 'bg-red-50 text-red-700',
  warn: 'bg-amber-50 text-amber-700',
  info: 'bg-slate-100 text-slate-600',
}

const SEVERITY_LABEL: Record<StatementAlert['severity'], string> = {
  high: 'Needs attention',
  warn: 'Worth a look',
  info: 'Good to know',
}

function isLoanData(data: unknown): data is LoanAffordabilityData {
  return (
    typeof data === 'object' &&
    data !== null &&
    typeof (data as Record<string, unknown>).max_emi_cents === 'number'
  )
}

function LinkedTransactions({
  txnIds,
  transactions,
  currency,
}: {
  txnIds: string[]
  transactions: Transaction[]
  currency: string
}) {
  const linked = useMemo(() => {
    const wanted = new Set(txnIds)
    return transactions.filter((t) => wanted.has(t.txn_id))
  }, [txnIds, transactions])

  if (linked.length === 0) {
    return (
      <p className="mt-2 text-xs text-slate-400">
        Linked transactions are outside the loaded set.
      </p>
    )
  }
  return (
    <ul className="mt-2 divide-y divide-slate-100 rounded-lg border border-slate-100 bg-slate-50">
      {linked.map((t) => (
        <li key={t.txn_id} className="flex items-center gap-3 px-3 py-2">
          <span className="w-16 shrink-0 text-xs text-slate-500">
            {formatDate(t.date)}
          </span>
          <span className="min-w-0 grow truncate text-xs text-slate-700" title={t.description}>
            {t.description}
          </span>
          <Amount
            cents={t.amount_cents}
            currency={currency}
            signed
            className={classNames(
              'shrink-0 text-xs font-medium',
              t.amount_cents > 0 ? 'text-emerald-600' : 'text-slate-900',
            )}
          />
        </li>
      ))}
    </ul>
  )
}

function AlertCard({
  alert,
  transactions,
  currency,
}: {
  alert: StatementAlert
  transactions: Transaction[] | null
  currency: string
}) {
  const [expanded, setExpanded] = useState(false)
  const loanData =
    alert.type === 'loan_affordability' && isLoanData(alert.data)
      ? alert.data
      : null

  return (
    <Card
      className={classNames('border-l-4 p-4', SEVERITY_BORDER[alert.severity])}
    >
      <div className="flex items-start justify-between gap-3">
        <h3 className="text-sm font-semibold text-slate-900">{alert.title}</h3>
        <span
          className={classNames(
            'shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium',
            SEVERITY_TAG[alert.severity],
          )}
        >
          {SEVERITY_LABEL[alert.severity]}
        </span>
      </div>
      <p className="mt-1 text-xs leading-relaxed text-slate-600">{alert.detail}</p>

      {loanData && <LoanCalculator data={loanData} currency={currency} />}

      {alert.txn_ids.length > 0 && (
        <>
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-blue-900 hover:underline"
            aria-expanded={expanded}
          >
            <ChevronDownIcon
              className={classNames(
                'h-3 w-3 transition-transform',
                expanded && 'rotate-180',
              )}
            />
            {expanded ? 'Hide' : 'Show'} {alert.txn_ids.length} linked{' '}
            {alert.txn_ids.length === 1 ? 'transaction' : 'transactions'}
          </button>
          {expanded && transactions && (
            <LinkedTransactions
              txnIds={alert.txn_ids}
              transactions={transactions}
              currency={currency}
            />
          )}
        </>
      )}
    </Card>
  )
}

/** "Watchlist": one severity-coded card per backend alert. */
export function AlertsPanel({ alerts, transactions, currency }: AlertsPanelProps) {
  if (alerts.length === 0) return null
  return (
    <section>
      <div className="mb-3 flex items-baseline gap-2">
        <h2 className="text-sm font-semibold text-slate-900">Watchlist</h2>
        <span className="text-xs text-slate-500">
          {alerts.length} {alerts.length === 1 ? 'item' : 'items'} spotted in this
          statement
        </span>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        {alerts.map((alert) => (
          <AlertCard
            key={alert.id}
            alert={alert}
            transactions={transactions}
            currency={currency}
          />
        ))}
      </div>
    </section>
  )
}
