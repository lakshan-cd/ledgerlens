import { useCallback, useEffect, useRef, useState } from 'react'
import {
  ApiError,
  deleteSession,
  getInsights,
  getStatement,
  getTransactions,
  patchTransactionCategory,
  persistSession,
  postSummary,
} from '../api/client'
import type {
  Insights,
  StatementAlert,
  StatementDetail,
  SummaryResponse,
  Transaction,
} from '../api/types'
import { PrivacyContext } from '../components/Amount'
import { AlertsPanel } from '../components/AlertsPanel'
import { CashflowChart } from '../components/CashflowChart'
import { CategoryDonut } from '../components/CategoryDonut'
import { ChatDrawer } from '../components/ChatDrawer'
import { DashboardHeader } from '../components/DashboardHeader'
import { KpiRow } from '../components/KpiRow'
import { PiiPanel } from '../components/PiiPanel'
import { RecurringCard } from '../components/RecurringCard'
import { Skeleton } from '../components/Skeleton'
import { SpikesCard } from '../components/SpikesCard'
import { SummaryCard } from '../components/SummaryCard'
import { useToast } from '../components/Toast'
import { TransactionsTable } from '../components/TransactionsTable'
import { WarningsBanner } from '../components/WarningsBanner'
import { formatTime } from '../lib/format'
import { seedCategoryColors } from '../lib/palette'

interface DashboardViewProps {
  sessionId: string
  optIn: boolean
  onReset: () => void
}

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.message : fallback
}

export function DashboardView({ sessionId, optIn, onReset }: DashboardViewProps) {
  const { push: toast } = useToast()

  const [detail, setDetail] = useState<StatementDetail | null>(null)
  const [insights, setInsights] = useState<Insights | null>(null)
  const [alerts, setAlerts] = useState<StatementAlert[]>([])
  const [transactions, setTransactions] = useState<Transaction[] | null>(null)
  const [txTotal, setTxTotal] = useState(0)
  const [summary, setSummary] = useState<SummaryResponse | null>(null)
  const [summaryLoading, setSummaryLoading] = useState(true)
  const [summaryError, setSummaryError] = useState(false)
  const [privacy, setPrivacy] = useState(false)
  const [categoryFilter, setCategoryFilter] = useState<string | null>(null)
  const tableRef = useRef<HTMLDivElement>(null)

  // Core data: statement meta, insights + alerts, first 500 transactions
  // (the transaction set is reused for the table and alert lookups).
  useEffect(() => {
    let cancelled = false
    Promise.all([
      getStatement(sessionId),
      getInsights(sessionId),
      getTransactions(sessionId, { page: 1, page_size: 500 }),
    ])
      .then(([d, ins, tx]) => {
        if (cancelled) return
        // Stable chart colors: donut top-categories claim slots first.
        seedCategoryColors(ins.insights.top_categories.map((c) => c.category))
        seedCategoryColors(d.categories)
        setDetail(d)
        setInsights(ins.insights)
        setAlerts(ins.alerts)
        setTransactions(tx.transactions)
        setTxTotal(tx.total)
      })
      .catch((err: unknown) => {
        if (cancelled) return
        toast(
          errorMessage(err, 'We could not load your analysis. Please try again.'),
          'error',
        )
      })
    return () => {
      cancelled = true
    }
  }, [sessionId, toast])

  // NL summary is generated on demand and can be retried independently.
  const loadSummary = useCallback(() => {
    setSummaryLoading(true)
    setSummaryError(false)
    postSummary(sessionId)
      .then(setSummary)
      .catch(() => setSummaryError(true))
      .finally(() => setSummaryLoading(false))
  }, [sessionId])

  useEffect(() => {
    loadSummary()
  }, [loadSummary])

  const handlePatchCategory = useCallback(
    async (txnId: string, category: string) => {
      try {
        const res = await patchTransactionCategory(sessionId, txnId, category)
        setTransactions((prev) =>
          prev
            ? prev.map((t) => (t.txn_id === txnId ? res.transaction : t))
            : prev,
        )
        setInsights(res.insights)
        setAlerts(res.alerts)
        toast('Category updated — insights refreshed.', 'success')
      } catch (err) {
        toast(
          errorMessage(err, 'Could not update that category. Please try again.'),
          'error',
        )
      }
    },
    [sessionId, toast],
  )

  const handleDelete = useCallback(async () => {
    try {
      await deleteSession(sessionId)
      toast('Your data has been deleted from this session.', 'success')
      onReset()
    } catch (err) {
      toast(errorMessage(err, 'Could not delete your data. Please try again.'), 'error')
    }
  }, [sessionId, toast, onReset])

  const handlePersist = useCallback(() => {
    persistSession(sessionId)
      .then((res) =>
        toast(`Analysis saved (encrypted) at ${formatTime(res.saved_at)}.`, 'success'),
      )
      .catch((err: unknown) =>
        toast(errorMessage(err, 'Could not save your analysis.'), 'error'),
      )
  }, [sessionId, toast])

  const handleDonutSelect = useCallback((category: string) => {
    setCategoryFilter((prev) => (prev === category ? null : category))
    tableRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [])

  const currency = insights?.currency ?? detail?.meta?.currency ?? 'USD'

  return (
    <PrivacyContext.Provider value={privacy}>
      <div className="min-h-screen pb-24">
        <DashboardHeader
          meta={detail?.meta ?? null}
          validation={detail?.validation ?? null}
          optIn={optIn}
          privacy={privacy}
          onPrivacyChange={setPrivacy}
          onDelete={handleDelete}
          onPersist={handlePersist}
        />

        <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 lg:px-6">
          <WarningsBanner meta={detail?.meta ?? null} />

          <KpiRow insights={insights} />

          <div className="grid gap-6 lg:grid-cols-3">
            <div className="lg:col-span-2">
              <SummaryCard
                summary={summary}
                loading={summaryLoading}
                error={summaryError}
                onRetry={loadSummary}
              />
            </div>
            <PiiPanel pii={detail?.pii ?? null} />
          </div>

          {insights ? (
            <div className="grid gap-6 lg:grid-cols-2">
              <CashflowChart insights={insights} />
              <CategoryDonut
                insights={insights}
                activeCategory={categoryFilter}
                onSelect={handleDonutSelect}
              />
            </div>
          ) : (
            <div className="grid gap-6 lg:grid-cols-2">
              <Skeleton className="h-80" />
              <Skeleton className="h-80" />
            </div>
          )}

          {insights ? (
            <div className="grid gap-6 lg:grid-cols-2">
              <RecurringCard insights={insights} />
              <SpikesCard insights={insights} />
            </div>
          ) : (
            <div className="grid gap-6 lg:grid-cols-2">
              <Skeleton className="h-56" />
              <Skeleton className="h-56" />
            </div>
          )}

          <AlertsPanel
            alerts={alerts}
            transactions={transactions}
            currency={currency}
          />

          <div ref={tableRef} className="scroll-mt-20">
            <TransactionsTable
              transactions={transactions}
              total={txTotal || detail?.transaction_count || 0}
              categories={detail?.categories ?? []}
              currency={currency}
              activeCategory={categoryFilter}
              onCategoryChange={setCategoryFilter}
              onPatchCategory={handlePatchCategory}
            />
          </div>
        </main>

        <ChatDrawer sessionId={sessionId} currency={currency} />
      </div>
    </PrivacyContext.Provider>
  )
}
