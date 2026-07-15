import { useEffect, useRef, useState } from 'react'
import type { StatementMeta, ValidationInfo } from '../api/types'
import { classNames, formatTime } from '../lib/format'
import {
  CheckIcon,
  ChevronDownIcon,
  EyeIcon,
  EyeOffIcon,
  ShieldIcon,
  TrashIcon,
  XIcon,
} from './icons'

interface DashboardHeaderProps {
  meta: StatementMeta | null
  validation: ValidationInfo | null
  optIn: boolean
  privacy: boolean
  onPrivacyChange: (value: boolean) => void
  onDelete: () => Promise<void>
  onPersist?: () => void
}

const QUALITY_STYLES: Record<
  ValidationInfo['status'],
  { label: string; className: string }
> = {
  verified: {
    label: 'Verified to the cent',
    className: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  },
  partial: {
    label: 'Partially verified',
    className: 'bg-amber-50 text-amber-700 border-amber-200',
  },
  not_verifiable: {
    label: 'Not verifiable',
    className: 'bg-slate-100 text-slate-600 border-slate-200',
  },
}

function CheckStatusIcon({ status }: { status: 'passed' | 'failed' | 'skipped' }) {
  if (status === 'passed')
    return <CheckIcon className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
  if (status === 'failed')
    return <XIcon className="h-3.5 w-3.5 shrink-0 text-red-500" />
  return <span className="mt-1 block h-1.5 w-1.5 shrink-0 rounded-full bg-slate-300" />
}

export function DashboardHeader({
  meta,
  validation,
  optIn,
  privacy,
  onPrivacyChange,
  onDelete,
  onPersist,
}: DashboardHeaderProps) {
  const [popoverOpen, setPopoverOpen] = useState(false)
  const [confirmingDelete, setConfirmingDelete] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const popoverRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!popoverOpen) return
    const onClick = (e: MouseEvent) => {
      if (!popoverRef.current?.contains(e.target as Node)) setPopoverOpen(false)
    }
    document.addEventListener('mousedown', onClick)
    return () => document.removeEventListener('mousedown', onClick)
  }, [popoverOpen])

  const quality = validation ? QUALITY_STYLES[validation.status] : null

  return (
    <header className="sticky top-0 z-40 border-b border-slate-200 bg-white/95 backdrop-blur">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2.5 lg:px-6">
        {/* Brand */}
        <div className="flex items-center gap-2">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-blue-900 text-sm font-bold text-white">
            L
          </span>
          <span className="text-base font-semibold tracking-tight text-slate-900">
            LedgerLens
          </span>
        </div>

        {/* Bank + masked account */}
        {meta && (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-600">
            <span className="font-medium text-slate-900">
              {meta.bank_name ?? 'Unknown bank'}
            </span>
            {meta.account_number && (
              <span className="tabular">{meta.account_number}</span>
            )}
          </span>
        )}

        {/* Data quality pill with popover */}
        {validation && quality && (
          <div className="relative" ref={popoverRef}>
            <button
              type="button"
              onClick={() => setPopoverOpen((v) => !v)}
              className={classNames(
                'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium',
                quality.className,
              )}
              aria-expanded={popoverOpen}
            >
              {validation.status === 'verified' && (
                <CheckIcon className="h-3.5 w-3.5" />
              )}
              {quality.label}
              <ChevronDownIcon className="h-3 w-3 opacity-60" />
            </button>
            {popoverOpen && (
              <div className="absolute left-0 top-full z-50 mt-2 w-80 rounded-xl border border-slate-200 bg-white p-4 shadow-lg">
                <p className="mb-2 text-xs font-semibold text-slate-900">
                  Validation checks
                </p>
                <ul className="space-y-2">
                  {validation.checks.map((check) => (
                    <li key={check.name} className="flex items-start gap-2">
                      <CheckStatusIcon status={check.status} />
                      <div className="min-w-0">
                        <p className="text-xs font-medium text-slate-700">
                          {check.name}
                        </p>
                        {check.detail && (
                          <p className="text-xs text-slate-500">{check.detail}</p>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
                <p className="mt-3 border-t border-slate-100 pt-2 text-xs text-slate-500">
                  {validation.rows_balance_verified} of {validation.rows_total}{' '}
                  rows verified against the running balance
                  {validation.sign_flip_applied
                    ? ' · sign convention normalised'
                    : ''}
                </p>
              </div>
            )}
          </div>
        )}

        {/* File deleted badge */}
        {meta?.file_destroyed_at && (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700">
            <ShieldIcon className="h-3.5 w-3.5" />
            File deleted at {formatTime(meta.file_destroyed_at)}
          </span>
        )}

        <div className="ml-auto flex flex-wrap items-center gap-2">
          {/* Privacy mode toggle */}
          <button
            type="button"
            onClick={() => onPrivacyChange(!privacy)}
            className={classNames(
              'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors',
              privacy
                ? 'border-blue-900 bg-blue-900 text-white'
                : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50',
            )}
            aria-pressed={privacy}
          >
            {privacy ? (
              <EyeOffIcon className="h-3.5 w-3.5" />
            ) : (
              <EyeIcon className="h-3.5 w-3.5" />
            )}
            Privacy mode
          </button>

          {/* Storage pill */}
          <button
            type="button"
            onClick={optIn && onPersist ? onPersist : undefined}
            disabled={!optIn || !onPersist}
            title={
              optIn
                ? 'Storage is on — click to save your analysis now'
                : 'Storage is off — nothing is kept after this session'
            }
            className={classNames(
              'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium',
              optIn
                ? 'border-blue-200 bg-blue-50 text-blue-900 hover:bg-blue-100'
                : 'cursor-default border-slate-200 bg-slate-50 text-slate-500',
            )}
          >
            Storage: {optIn ? 'on' : 'off'}
          </button>

          {/* Delete my data */}
          {confirmingDelete ? (
            <span className="inline-flex items-center gap-1.5">
              <button
                type="button"
                disabled={deleting}
                onClick={() => {
                  setDeleting(true)
                  void onDelete().finally(() => {
                    setDeleting(false)
                    setConfirmingDelete(false)
                  })
                }}
                className="rounded-full bg-red-600 px-3 py-1 text-xs font-medium text-white hover:bg-red-700 disabled:bg-red-300"
              >
                {deleting ? 'Deleting…' : 'Confirm delete'}
              </button>
              <button
                type="button"
                onClick={() => setConfirmingDelete(false)}
                className="rounded-full border border-slate-200 px-3 py-1 text-xs font-medium text-slate-600 hover:bg-slate-50"
              >
                Cancel
              </button>
            </span>
          ) : (
            <button
              type="button"
              onClick={() => setConfirmingDelete(true)}
              className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-600 hover:border-red-200 hover:bg-red-50 hover:text-red-600"
            >
              <TrashIcon className="h-3.5 w-3.5" />
              Delete my data
            </button>
          )}
        </div>
      </div>
    </header>
  )
}
