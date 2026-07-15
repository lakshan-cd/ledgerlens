// API contract types for the LedgerLens backend.
// All *_cents fields are integer cents — divide by 100 before display.

export type StatementStatus = 'processing' | 'ready' | 'error'
export type StatementType = 'bank_account' | 'credit_card' | 'unknown'

export interface UploadResponse {
  session_id: string
}

export interface StatementMeta {
  statement_type: StatementType
  bank_name: string | null
  account_holder: string | null
  /** Already masked by the backend, e.g. "ACCT-****4821". */
  account_number: string | null
  currency: string | null
  period_start: string | null
  period_end: string | null
  opening_balance_cents: number | null
  closing_balance_cents: number | null
  source_format: string | null
  extraction_method: string | null
  file_destroyed_at: string | null
  page_count: number | null
  partial: boolean
  warnings: string[]
}

export type CheckStatus = 'passed' | 'failed' | 'skipped'

export interface ValidationCheck {
  name: string
  status: CheckStatus
  detail: string | null
}

export type ValidationStatus = 'verified' | 'partial' | 'not_verifiable'

export interface ValidationInfo {
  status: ValidationStatus
  checks: ValidationCheck[]
  reconciliation_delta_cents: number | null
  row_mismatch_txn_ids: string[]
  sign_flip_applied: boolean
  rows_total: number
  rows_balance_verified: number
}

export interface PiiSummary {
  account_numbers: number
  card_numbers: number
  ibans: number
  emails: number
  phones: number
  names: number
  total: number
}

export interface StatementDetail {
  session_id: string
  status: StatementStatus
  error: string | null
  meta: StatementMeta | null
  validation: ValidationInfo | null
  pii: PiiSummary | null
  opt_in: boolean
  categories: string[]
  transaction_count: number
}

export type CategorySource = 'rule' | 'llm' | 'user' | 'none'

export interface Transaction {
  txn_id: string
  date: string
  description: string
  merchant_key: string
  /** Signed; credits are positive. */
  amount_cents: number
  debit_cents: number | null
  credit_cents: number | null
  balance_cents: number | null
  reference: string | null
  category: string
  category_source: CategorySource
  category_reason: string | null
  confidence: number | null
  flags: string[]
}

export interface TransactionsPage {
  total: number
  page: number
  page_size: number
  transactions: Transaction[]
}

export interface MonthlyPoint {
  /** "YYYY-MM" */
  month: string
  month_label: string
  income_cents: number | null
  other_inflows_cents: number
  expenses_cents: number
  inflows_cents: number
  outflows_cents: number
  net_cents: number
  opening_cents: number | null
  closing_cents: number | null
  savings_rate: number | null
}

export interface InsightTotals {
  income_cents: number | null
  expenses_cents: number
  net_cents: number
  savings_rate: number | null
  transaction_count: number
}

export interface TopCategory {
  category: string
  total_cents: number
  count: number
  share: number
}

export interface LargeTransaction {
  txn_id: string
  date: string
  description: string
  amount_cents: number
  category: string
}

export type Cadence = 'weekly' | 'biweekly' | 'monthly' | 'quarterly' | 'annual'

export interface RecurringItem {
  merchant: string
  merchant_key: string
  cadence: Cadence
  typical_amount_cents: number
  direction: 'in' | 'out'
  occurrences: number
  category: string
  last_date: string
  next_expected_date: string | null
  txn_ids: string[]
}

export interface Spike {
  kind: 'monthly' | 'transaction'
  category: string
  month: string
  month_label: string
  amount_cents: number
  baseline_cents: number
  driver_txn_ids: string[]
}

export interface Insights {
  currency: string
  statement_type: StatementType
  months: string[]
  monthly: MonthlyPoint[]
  totals: InsightTotals
  top_categories: TopCategory[]
  by_category_month: Record<string, Record<string, number>>
  largest_debits: LargeTransaction[]
  largest_credits: LargeTransaction[]
  recurring: RecurringItem[]
  spikes: Spike[]
  cashflow_continuity_breaks: string[]
}

export type AlertType =
  | 'duplicate_charge'
  | 'hidden_fees'
  | 'failed_transaction'
  | 'salary_consistency'
  | 'cash_heavy'
  | 'loan_affordability'

export type AlertSeverity = 'high' | 'warn' | 'info'

export interface LoanAffordabilityData {
  median_income_cents: number
  monthly_surplus_cents: number
  existing_emi_cents: number
  max_emi_cents: number
  dti_cap: number
  /** Decimal annual rate, e.g. 0.095. */
  example_rate: number
  example_years: number
  example_principal_cents: number
}

export interface StatementAlert {
  id: string
  type: AlertType
  severity: AlertSeverity
  title: string
  detail: string
  txn_ids: string[]
  data: Record<string, unknown> | null
}

export interface InsightsResponse {
  insights: Insights
  alerts: StatementAlert[]
}

export interface PatchTransactionResponse {
  transaction: Transaction
  insights: Insights
  alerts: StatementAlert[]
}

export interface SummaryResponse {
  summary: string
  verified: boolean
  suggestions: string[]
}

export interface PersistResponse {
  persisted: boolean
  saved_at: string
}

export interface DeleteResponse {
  deleted: boolean
}

// ---- SSE payloads ----

export interface ProcessingEvent {
  stage: string
  at: string
  detail?: string
  progress?: number
  counts?: Record<string, number>
}

export type ProcessingEventName =
  | 'received'
  | 'extracting'
  | 'file_destroyed'
  | 'validating'
  | 'categorising'
  | 'insights'
  | 'done'
  | 'error'

export interface ChatSource {
  txn_id: string
  date: string
  description: string
  amount: string
  amount_cents: number
  category: string
}

export interface ChatTextDelta {
  text: string
}

export interface ChatToolActivity {
  tool: string
  summary: string
}

export interface ChatError {
  message: string
}

export interface ChatDone {
  sources: ChatSource[]
}
