import type { StatementMeta } from '../api/types'
import { AlertIcon } from './icons'

/** Amber banner for partial extraction and backend warnings. */
export function WarningsBanner({ meta }: { meta: StatementMeta | null }) {
  if (!meta) return null
  const items: string[] = []
  if (meta.partial) {
    items.push(
      'Some pages could not be fully read — figures below may be incomplete.',
    )
  }
  items.push(...meta.warnings)
  if (items.length === 0) return null

  return (
    <div
      className="flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3"
      role="alert"
    >
      <span className="mt-0.5 shrink-0 text-amber-600">
        <AlertIcon className="h-4 w-4" />
      </span>
      <div className="min-w-0">
        <p className="text-sm font-medium text-amber-800">
          A few things to know about this statement
        </p>
        <ul className="mt-1 list-inside list-disc space-y-0.5 text-xs text-amber-700">
          {items.map((w, i) => (
            <li key={i}>{w}</li>
          ))}
        </ul>
      </div>
    </div>
  )
}
