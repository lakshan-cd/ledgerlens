import { useRef, useState, type DragEvent, type FormEvent } from 'react'
import { isPasswordRequired, uploadStatement, ApiError } from '../api/client'
import { useToast } from '../components/Toast'
import { classNames } from '../lib/format'
import {
  DocumentIcon,
  LockIcon,
  ShieldIcon,
  UploadIcon,
  XIcon,
} from '../components/icons'

interface UploadViewProps {
  onUploaded: (sessionId: string, optIn: boolean) => void
}

const ACCEPTED_EXTENSIONS = ['.pdf', '.csv']

function isAccepted(file: File): boolean {
  const name = file.name.toLowerCase()
  return ACCEPTED_EXTENSIONS.some((ext) => name.endsWith(ext))
}

function formatSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function UploadView({ onUploaded }: UploadViewProps) {
  const { push: toast } = useToast()
  const inputRef = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [optIn, setOptIn] = useState(false)
  const [dragOver, setDragOver] = useState(false)
  const [uploading, setUploading] = useState(false)

  // Password modal state
  const [passwordPrompt, setPasswordPrompt] = useState<string | null>(null)
  const [password, setPassword] = useState('')
  const [passwordFailed, setPasswordFailed] = useState(false)

  const stageFile = (candidate: File | null | undefined) => {
    if (!candidate) return
    if (!isAccepted(candidate)) {
      toast('Please choose a PDF or CSV bank statement.', 'error')
      return
    }
    setFile(candidate)
  }

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    setDragOver(false)
    stageFile(e.dataTransfer.files?.[0])
  }

  const doUpload = async (withPassword?: string) => {
    if (!file || uploading) return
    setUploading(true)
    try {
      const res = await uploadStatement(file, optIn, withPassword)
      onUploaded(res.session_id, optIn)
    } catch (err) {
      if (isPasswordRequired(err)) {
        const detail = err.detail as { message?: string } | null
        setPasswordFailed(Boolean(withPassword))
        setPasswordPrompt(
          detail?.message ?? 'This statement is password protected.',
        )
      } else {
        const message =
          err instanceof ApiError
            ? err.message
            : 'Something went wrong uploading your statement. Please try again.'
        toast(message, 'error')
      }
    } finally {
      setUploading(false)
    }
  }

  const submitPassword = (e: FormEvent) => {
    e.preventDefault()
    if (!password.trim()) return
    setPasswordPrompt(null)
    void doUpload(password.trim())
  }

  return (
    <main className="flex min-h-screen flex-col items-center justify-center px-4 py-12">
      <div className="w-full max-w-lg">
        {/* Brand */}
        <div className="mb-8 text-center">
          <div className="mb-3 inline-flex items-center gap-2.5">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-900 text-lg font-bold text-white">
              L
            </span>
            <span className="text-2xl font-semibold tracking-tight text-slate-900">
              LedgerLens
            </span>
          </div>
          <p className="text-sm text-slate-500">Clarity for your money</p>
        </div>

        {/* Upload card */}
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div
            role="button"
            tabIndex={0}
            aria-label="Upload a bank statement"
            onClick={() => inputRef.current?.click()}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') inputRef.current?.click()
            }}
            onDragOver={(e) => {
              e.preventDefault()
              setDragOver(true)
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={handleDrop}
            className={classNames(
              'flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors',
              dragOver
                ? 'border-blue-900 bg-blue-50'
                : 'border-slate-300 bg-slate-50 hover:border-blue-800 hover:bg-blue-50/50',
            )}
          >
            <span className="mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-blue-900/10 text-blue-900">
              <UploadIcon className="h-5 w-5" />
            </span>
            <p className="text-sm font-medium text-slate-900">
              Drop your bank statement here
            </p>
            <p className="mt-1 text-xs text-slate-500">
              or <span className="font-medium text-blue-900">browse files</span>{' '}
              — PDF or CSV
            </p>
            <input
              ref={inputRef}
              type="file"
              accept=".pdf,.csv"
              className="hidden"
              onChange={(e) => {
                stageFile(e.target.files?.[0])
                e.target.value = ''
              }}
            />
          </div>

          {file && (
            <div className="mt-4 flex items-center gap-3 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5">
              <DocumentIcon className="h-4 w-4 shrink-0 text-blue-900" />
              <div className="min-w-0 grow">
                <p className="truncate text-sm font-medium text-slate-900">
                  {file.name}
                </p>
                <p className="text-xs text-slate-500">{formatSize(file.size)}</p>
              </div>
              <button
                type="button"
                onClick={() => setFile(null)}
                className="shrink-0 rounded p-1 text-slate-400 hover:text-slate-600"
                aria-label="Remove file"
              >
                <XIcon className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          <label className="mt-4 flex items-start gap-2.5 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={optIn}
              onChange={(e) => setOptIn(e.target.checked)}
              className="mt-0.5 h-4 w-4 rounded border-slate-300 accent-blue-900"
            />
            <span>
              Save my analysis{' '}
              <span className="text-slate-500">(encrypted, masked data only)</span>
            </span>
          </label>

          <button
            type="button"
            disabled={!file || uploading}
            onClick={() => void doUpload()}
            className="mt-4 w-full rounded-lg bg-blue-900 px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-blue-800 disabled:cursor-not-allowed disabled:bg-slate-300"
          >
            {uploading ? 'Uploading…' : 'Analyse statement'}
          </button>
        </div>

        {/* Privacy explainer */}
        <div className="mt-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-start gap-3">
            <span className="mt-0.5 shrink-0 text-blue-900">
              <ShieldIcon className="h-4 w-4" />
            </span>
            <div>
              <p className="text-sm font-medium text-slate-900">
                Private by design
              </p>
              <p className="mt-1 text-xs leading-relaxed text-slate-500">
                Processed in memory · PII masked everywhere · Deleted after
                processing · Storage off by default
              </p>
            </div>
          </div>
        </div>

        <p className="mt-6 text-center text-xs text-slate-400">
          Files are analysed with AI. Never upload another person's data without
          consent.
        </p>
      </div>

      {/* Password modal */}
      {passwordPrompt !== null && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 px-4"
          role="dialog"
          aria-modal="true"
          aria-label="Statement password required"
        >
          <form
            onSubmit={submitPassword}
            className="w-full max-w-sm rounded-xl border border-slate-200 bg-white p-6 shadow-xl"
          >
            <div className="mb-3 flex items-center gap-2.5">
              <span className="flex h-9 w-9 items-center justify-center rounded-full bg-blue-900/10 text-blue-900">
                <LockIcon className="h-4 w-4" />
              </span>
              <h2 className="text-sm font-semibold text-slate-900">
                This statement is protected
              </h2>
            </div>
            <p className="text-xs leading-relaxed text-slate-500">
              {passwordPrompt}
            </p>
            <p className="mt-1 text-xs leading-relaxed text-slate-500">
              Bank statements are often protected with your date of birth or
              account digits.
            </p>
            {passwordFailed && (
              <p className="mt-2 text-xs font-medium text-red-600">
                That password didn't work — please try again.
              </p>
            )}
            <input
              type="password"
              autoFocus
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Statement password"
              className="mt-3 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-blue-900 focus:ring-2 focus:ring-blue-900/20"
            />
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  setPasswordPrompt(null)
                  setPassword('')
                }}
                className="rounded-lg px-3 py-2 text-sm font-medium text-slate-600 hover:bg-slate-100"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={!password.trim()}
                className="rounded-lg bg-blue-900 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:bg-slate-300"
              >
                Unlock &amp; analyse
              </button>
            </div>
          </form>
        </div>
      )}
    </main>
  )
}
