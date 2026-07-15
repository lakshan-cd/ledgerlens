import type {
  DeleteResponse,
  InsightsResponse,
  PatchTransactionResponse,
  PersistResponse,
  StatementDetail,
  SummaryResponse,
  TransactionsPage,
  UploadResponse,
} from './types'

/** Backend API prefix. Set `VITE_API_BASE_URL` at build/deploy time (include `/api`). */
const BASE = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')

/** Error thrown for any non-2xx API response. */
export class ApiError extends Error {
  status: number
  detail: unknown

  constructor(status: number, detail: unknown, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

/** True when the upload was rejected because the PDF needs a password. */
export function isPasswordRequired(err: unknown): err is ApiError {
  if (!(err instanceof ApiError) || err.status !== 422) return false
  const d = err.detail
  return (
    typeof d === 'object' &&
    d !== null &&
    (d as Record<string, unknown>).password_required === true
  )
}

function friendlyMessage(status: number, detail: unknown): string {
  if (typeof detail === 'string' && detail.trim().length > 0) return detail
  if (typeof detail === 'object' && detail !== null) {
    const msg = (detail as Record<string, unknown>).message
    if (typeof msg === 'string' && msg.trim().length > 0) return msg
  }
  switch (status) {
    case 413:
      return 'That file is too large. Please upload a statement under the size limit.'
    case 415:
      return 'That file type is not supported. Please upload a PDF or CSV statement.'
    case 422:
      return 'We could not read any transactions in that file. Please try a different statement.'
    case 403:
      return 'This action is not allowed for the current session.'
    case 404:
      return 'This session has expired or was deleted. Please upload your statement again.'
    case 501:
      return 'Saved storage is not configured on this server.'
    default:
      return 'Something went wrong talking to the server. Please try again.'
  }
}

async function parseError(res: Response): Promise<never> {
  let detail: unknown = null
  try {
    const body = (await res.json()) as Record<string, unknown>
    detail = body.detail ?? body
  } catch {
    // Non-JSON error body; fall through to status-based message.
  }
  throw new ApiError(res.status, detail, friendlyMessage(res.status, detail))
}

async function handle<T>(res: Response): Promise<T> {
  if (!res.ok) await parseError(res)
  return (await res.json()) as T
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${BASE}${path}`, init)
  } catch {
    throw new ApiError(
      0,
      null,
      'Could not reach the server. Is the backend running?',
    )
  }
  return handle<T>(res)
}

export function uploadStatement(
  file: File,
  optIn: boolean,
  password?: string,
): Promise<UploadResponse> {
  const form = new FormData()
  form.append('file', file)
  form.append('opt_in', String(optIn))
  if (password) form.append('password', password)
  return request<UploadResponse>('/statements', { method: 'POST', body: form })
}

export function eventsUrl(sessionId: string): string {
  return `${BASE}/statements/${encodeURIComponent(sessionId)}/events`
}

export function getStatement(sessionId: string): Promise<StatementDetail> {
  return request<StatementDetail>(`/statements/${encodeURIComponent(sessionId)}`)
}

export interface TransactionQuery {
  q?: string
  category?: string
  page?: number
  page_size?: number
}

export function getTransactions(
  sessionId: string,
  query: TransactionQuery = {},
): Promise<TransactionsPage> {
  const params = new URLSearchParams()
  if (query.q) params.set('q', query.q)
  if (query.category) params.set('category', query.category)
  if (query.page) params.set('page', String(query.page))
  if (query.page_size) params.set('page_size', String(query.page_size))
  const qs = params.toString()
  return request<TransactionsPage>(
    `/statements/${encodeURIComponent(sessionId)}/transactions${qs ? `?${qs}` : ''}`,
  )
}

export function patchTransactionCategory(
  sessionId: string,
  txnId: string,
  category: string,
): Promise<PatchTransactionResponse> {
  return request<PatchTransactionResponse>(
    `/statements/${encodeURIComponent(sessionId)}/transactions/${encodeURIComponent(txnId)}`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ category }),
    },
  )
}

export function getInsights(sessionId: string): Promise<InsightsResponse> {
  return request<InsightsResponse>(
    `/statements/${encodeURIComponent(sessionId)}/insights`,
  )
}

export function postSummary(sessionId: string): Promise<SummaryResponse> {
  return request<SummaryResponse>(
    `/statements/${encodeURIComponent(sessionId)}/summary`,
    { method: 'POST' },
  )
}

export function chatUrl(sessionId: string): string {
  return `${BASE}/statements/${encodeURIComponent(sessionId)}/chat`
}

export function persistSession(sessionId: string): Promise<PersistResponse> {
  return request<PersistResponse>(
    `/statements/${encodeURIComponent(sessionId)}/persist`,
    { method: 'POST' },
  )
}

export function deleteSession(sessionId: string): Promise<DeleteResponse> {
  return request<DeleteResponse>(`/statements/${encodeURIComponent(sessionId)}`, {
    method: 'DELETE',
  })
}
