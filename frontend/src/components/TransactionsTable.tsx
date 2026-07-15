import { useEffect, useMemo, useState } from 'react'
import type { Transaction } from '../api/types'
import { Amount } from './Amount'
import { Card, CardHeader } from './Card'
import { Skeleton } from './Skeleton'
import { classNames, formatDate } from '../lib/format'
import { colorForCategory } from '../lib/palette'
import { PencilIcon, SearchIcon } from './icons'

const PAGE_SIZE = 50

interface TransactionsTableProps {
  transactions: Transaction[] | null
  total: number
  categories: string[]
  currency: string
  activeCategory: string | null
  onCategoryChange: (category: string | null) => void
  onPatchCategory: (txnId: string, category: string) => Promise<void>
}

const SOURCE_LABEL: Record<Transaction['category_source'], string> = {
  rule: 'Categorised by rule',
  llm: 'Categorised by AI',
  user: 'Set by you',
  none: 'Uncategorised',
}

const SOURCE_SHORT: Record<Transaction['category_source'], string> = {
  rule: 'rule',
  llm: 'AI',
  user: 'you',
  none: '—',
}

function humanizeFlag(flag: string): string {
  return flag.replaceAll('_', ' ')
}

function FlagBadges({ flags }: { flags: string[] }) {
  if (flags.length === 0) return null
  return (
    <span className="inline-flex items-center gap-1">
      {flags.map((flag) => {
        if (flag === 'balance_mismatch') {
          return (
            <span key={flag} className="group relative inline-flex">
              <span className="h-2 w-2 rounded-full bg-amber-500" />
              <span className="pointer-events-none absolute bottom-full left-1/2 z-20 mb-1.5 hidden w-48 -translate-x-1/2 rounded-lg bg-slate-900 px-2.5 py-1.5 text-[11px] leading-snug text-white shadow-lg group-hover:block">
                Running balance doesn't line up with this row's amount.
              </span>
            </span>
          )
        }
        if (flag === 'failed_or_returned') {
          return (
            <span
              key={flag}
              className="rounded-full bg-red-50 px-1.5 py-0.5 text-[10px] font-medium text-red-600"
            >
              failed
            </span>
          )
        }
        return (
          <span key={flag} className="group relative inline-flex">
            <span className="h-2 w-2 rounded-full bg-slate-300" />
            <span className="pointer-events-none absolute bottom-full left-1/2 z-20 mb-1.5 hidden -translate-x-1/2 rounded-lg bg-slate-900 px-2.5 py-1.5 text-[11px] whitespace-nowrap text-white shadow-lg group-hover:block">
              {humanizeFlag(flag)}
            </span>
          </span>
        )
      })}
    </span>
  )
}

function CategoryCell({
  txn,
  categories,
  saving,
  onPatch,
}: {
  txn: Transaction
  categories: string[]
  saving: boolean
  onPatch: (category: string) => void
}) {
  const [editing, setEditing] = useState(false)

  if (saving) {
    return <span className="text-xs text-slate-400">Saving…</span>
  }

  if (editing) {
    return (
      <select
        autoFocus
        defaultValue={txn.category}
        onBlur={() => setEditing(false)}
        onChange={(e) => {
          setEditing(false)
          if (e.target.value !== txn.category) onPatch(e.target.value)
        }}
        className="rounded-lg border border-slate-300 bg-white px-2 py-1 text-xs outline-none focus:border-blue-900"
      >
        {categories.map((c) => (
          <option key={c} value={c}>
            {c}
          </option>
        ))}
      </select>
    )
  }

  return (
    <span className="group/cat relative inline-flex items-center gap-1">
      <span className="inline-flex cursor-default items-center gap-1.5 rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-700">
        <span
          className="h-2 w-2 rounded-full"
          style={{ backgroundColor: colorForCategory(txn.category) }}
        />
        {txn.category}
      </span>
      <button
        type="button"
        onClick={() => setEditing(true)}
        className="rounded p-0.5 text-slate-300 opacity-0 transition-opacity group-hover/cat:opacity-100 hover:text-blue-900 focus:opacity-100"
        aria-label={`Change category for ${txn.description}`}
      >
        <PencilIcon className="h-3 w-3" />
      </button>
      <span className="pointer-events-none absolute bottom-full left-0 z-20 mb-1.5 hidden w-56 rounded-lg bg-slate-900 px-2.5 py-1.5 text-[11px] leading-snug text-white shadow-lg group-hover/cat:block">
        <span className="font-semibold">{SOURCE_LABEL[txn.category_source]}</span>
        {txn.category_reason ? <> — {txn.category_reason}</> : null}
        <span className="mt-0.5 block text-slate-400">
          source: {SOURCE_SHORT[txn.category_source]}
          {txn.confidence !== null &&
            ` · confidence ${Math.round(txn.confidence * 100)}%`}
        </span>
      </span>
    </span>
  )
}

function TableSkeleton() {
  return (
    <div className="space-y-2 px-5 pb-5">
      {Array.from({ length: 8 }, (_, i) => (
        <Skeleton key={i} className="h-9 w-full" />
      ))}
    </div>
  )
}

export function TransactionsTable({
  transactions,
  total,
  categories,
  currency,
  activeCategory,
  onCategoryChange,
  onPatchCategory,
}: TransactionsTableProps) {
  const [query, setQuery] = useState('')
  const [debouncedQuery, setDebouncedQuery] = useState('')
  const [page, setPage] = useState(1)
  const [savingId, setSavingId] = useState<string | null>(null)

  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedQuery(query), 250)
    return () => window.clearTimeout(t)
  }, [query])

  useEffect(() => {
    setPage(1)
  }, [debouncedQuery, activeCategory])

  const counts = useMemo(() => {
    const map = new Map<string, number>()
    for (const t of transactions ?? []) {
      map.set(t.category, (map.get(t.category) ?? 0) + 1)
    }
    return map
  }, [transactions])

  const filtered = useMemo(() => {
    if (!transactions) return []
    const q = debouncedQuery.trim().toLowerCase()
    return transactions.filter((t) => {
      if (activeCategory && t.category !== activeCategory) return false
      if (!q) return true
      return (
        t.description.toLowerCase().includes(q) ||
        t.merchant_key.toLowerCase().includes(q) ||
        (t.reference ?? '').toLowerCase().includes(q) ||
        t.category.toLowerCase().includes(q)
      )
    })
  }, [transactions, debouncedQuery, activeCategory])

  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const safePage = Math.min(page, pageCount)
  const rows = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE)

  const handlePatch = (txnId: string, category: string) => {
    setSavingId(txnId)
    void onPatchCategory(txnId, category).finally(() => setSavingId(null))
  }

  return (
    <Card>
      <CardHeader
        title="Transactions"
        subtitle={
          transactions && total > transactions.length
            ? `Showing the first ${transactions.length.toLocaleString()} of ${total.toLocaleString()} transactions`
            : `${total.toLocaleString()} transactions in this statement`
        }
      />

      {/* Search + category chips */}
      <div className="space-y-3 px-5 pb-3">
        <div className="relative max-w-sm">
          <span className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-slate-400">
            <SearchIcon className="h-4 w-4" />
          </span>
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search description, reference…"
            className="w-full rounded-lg border border-slate-300 py-2 pr-3 pl-9 text-sm outline-none focus:border-blue-900 focus:ring-2 focus:ring-blue-900/20"
          />
        </div>
        <div className="flex flex-wrap gap-1.5">
          <button
            type="button"
            onClick={() => onCategoryChange(null)}
            className={classNames(
              'rounded-full border px-2.5 py-1 text-xs font-medium transition-colors',
              activeCategory === null
                ? 'border-blue-900 bg-blue-900 text-white'
                : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50',
            )}
          >
            All
          </button>
          {categories.map((c) => (
            <button
              key={c}
              type="button"
              onClick={() => onCategoryChange(activeCategory === c ? null : c)}
              className={classNames(
                'rounded-full border px-2.5 py-1 text-xs font-medium transition-colors',
                activeCategory === c
                  ? 'border-blue-900 bg-blue-900 text-white'
                  : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50',
              )}
            >
              {c}
              {counts.has(c) && (
                <span
                  className={classNames(
                    'ml-1',
                    activeCategory === c ? 'text-blue-200' : 'text-slate-400',
                  )}
                >
                  {counts.get(c)}
                </span>
              )}
            </button>
          ))}
        </div>
      </div>

      {transactions === null ? (
        <TableSkeleton />
      ) : rows.length === 0 ? (
        <div className="px-5 py-12 text-center">
          <p className="text-sm text-slate-500">
            No transactions match your filters.
          </p>
          <button
            type="button"
            onClick={() => {
              setQuery('')
              onCategoryChange(null)
            }}
            className="mt-2 text-xs font-medium text-blue-900 hover:underline"
          >
            Clear filters
          </button>
        </div>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-left">
              <thead>
                <tr className="border-y border-slate-100 bg-slate-50/60 text-[11px] tracking-wide text-slate-500 uppercase">
                  <th className="px-5 py-2 font-medium">Date</th>
                  <th className="px-3 py-2 font-medium">Description</th>
                  <th className="px-3 py-2 font-medium">Category</th>
                  <th className="px-3 py-2 text-right font-medium">Amount</th>
                  <th className="px-5 py-2 text-right font-medium">Balance</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rows.map((t) => (
                  <tr key={t.txn_id} className="hover:bg-slate-50/70">
                    <td className="px-5 py-2.5 text-xs whitespace-nowrap text-slate-500">
                      {formatDate(t.date)}
                    </td>
                    <td className="max-w-[280px] px-3 py-2.5">
                      <span className="flex items-center gap-2">
                        <span
                          className="truncate text-sm text-slate-800"
                          title={t.description}
                        >
                          {t.description}
                        </span>
                        <FlagBadges flags={t.flags} />
                      </span>
                    </td>
                    <td className="px-3 py-2.5">
                      <CategoryCell
                        txn={t}
                        categories={categories}
                        saving={savingId === t.txn_id}
                        onPatch={(category) => handlePatch(t.txn_id, category)}
                      />
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <Amount
                        cents={t.amount_cents}
                        currency={currency}
                        signed
                        className={classNames(
                          'text-sm font-medium',
                          t.amount_cents > 0
                            ? 'text-emerald-600'
                            : 'text-slate-900',
                        )}
                      />
                    </td>
                    <td className="px-5 py-2.5 text-right">
                      {t.balance_cents !== null ? (
                        <Amount
                          cents={t.balance_cents}
                          currency={currency}
                          className="text-xs text-slate-500"
                        />
                      ) : (
                        <span className="text-xs text-slate-300">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          <div className="flex items-center justify-between border-t border-slate-100 px-5 py-3">
            <p className="text-xs text-slate-500">
              Showing {(safePage - 1) * PAGE_SIZE + 1}–
              {Math.min(safePage * PAGE_SIZE, filtered.length)} of{' '}
              {filtered.length.toLocaleString()}
            </p>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={safePage <= 1}
                onClick={() => setPage(safePage - 1)}
                className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
              >
                Previous
              </button>
              <span className="text-xs text-slate-500">
                Page {safePage} of {pageCount}
              </span>
              <button
                type="button"
                disabled={safePage >= pageCount}
                onClick={() => setPage(safePage + 1)}
                className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        </>
      )}
    </Card>
  )
}
