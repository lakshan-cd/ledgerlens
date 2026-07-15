import { useEffect, useRef, useState } from 'react'
import { eventsUrl } from '../api/client'
import type { ProcessingEvent } from '../api/types'
import { classNames } from '../lib/format'
import { AlertIcon, CheckIcon, ShieldIcon } from '../components/icons'

interface ProcessingViewProps {
  sessionId: string
  onDone: () => void
  onReset: () => void
}

const STAGES = [
  { key: 'received', label: 'Received' },
  { key: 'extracting', label: 'Extracting' },
  { key: 'validating', label: 'Validating' },
  { key: 'categorising', label: 'Categorising' },
  { key: 'insights', label: 'Insights' },
] as const

type StageKey = (typeof STAGES)[number]['key']

const STAGE_INDEX: Record<StageKey, number> = {
  received: 0,
  extracting: 1,
  validating: 2,
  categorising: 3,
  insights: 4,
}

function parseEvent(e: Event): ProcessingEvent | null {
  const data = (e as MessageEvent).data
  if (typeof data !== 'string') return null
  try {
    return JSON.parse(data) as ProcessingEvent
  } catch {
    return null
  }
}

export function ProcessingView({ sessionId, onDone, onReset }: ProcessingViewProps) {
  const [activeStage, setActiveStage] = useState(-1)
  const [details, setDetails] = useState<Partial<Record<StageKey, string>>>({})
  const [fileDestroyed, setFileDestroyed] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [finishing, setFinishing] = useState(false)
  const finishedRef = useRef(false)

  useEffect(() => {
    const es = new EventSource(eventsUrl(sessionId))
    let doneTimer: number | undefined

    const onStage = (key: StageKey) => (e: Event) => {
      const payload = parseEvent(e)
      setActiveStage((prev) => Math.max(prev, STAGE_INDEX[key]))
      if (payload?.detail) {
        setDetails((prev) => ({ ...prev, [key]: payload.detail }))
      }
    }

    for (const stage of STAGES) {
      es.addEventListener(stage.key, onStage(stage.key))
    }

    es.addEventListener('file_destroyed', () => {
      setFileDestroyed(true)
    })

    es.addEventListener('done', () => {
      finishedRef.current = true
      es.close()
      setActiveStage(STAGES.length)
      setFinishing(true)
      // Brief pause so the completed checklist registers before the swap.
      doneTimer = window.setTimeout(onDone, 600)
    })

    es.addEventListener('error', (e: Event) => {
      // Named "error" SSE events carry a friendly message; plain transport
      // errors (EventSource onerror) do not have a data field.
      const payload = parseEvent(e)
      if (payload) {
        finishedRef.current = true
        es.close()
        setError(
          payload.detail ??
            'We could not process that statement. Please try another file.',
        )
        return
      }
      if (finishedRef.current) return
      if (es.readyState === EventSource.CLOSED) {
        finishedRef.current = true
        setError(
          'We lost the connection while processing your statement. Please try again.',
        )
      }
      // Otherwise EventSource is reconnecting; let it retry silently.
    })

    return () => {
      es.close()
      if (doneTimer !== undefined) window.clearTimeout(doneTimer)
    }
  }, [sessionId, onDone])

  if (error) {
    return (
      <main className="flex min-h-screen items-center justify-center px-4">
        <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-8 text-center shadow-sm">
          <span className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-red-50 text-red-500">
            <AlertIcon className="h-5 w-5" />
          </span>
          <h1 className="text-base font-semibold text-slate-900">
            We couldn't read that statement
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-slate-500">{error}</p>
          <button
            type="button"
            onClick={onReset}
            className="mt-6 rounded-lg bg-blue-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-800"
          >
            Try another file
          </button>
        </div>
      </main>
    )
  }

  return (
    <main className="flex min-h-screen items-center justify-center px-4">
      <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-8 shadow-sm">
        <div className="mb-6 flex items-center justify-between">
          <h1 className="text-base font-semibold text-slate-900">
            Analysing your statement
          </h1>
          {fileDestroyed && (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700">
              <ShieldIcon className="h-3.5 w-3.5" />
              Original file deleted
            </span>
          )}
        </div>

        {/* Indeterminate progress bar */}
        <div className="relative mb-6 h-1.5 overflow-hidden rounded-full bg-slate-100">
          {finishing ? (
            <div className="absolute inset-0 rounded-full bg-emerald-500" />
          ) : (
            <div className="ll-indeterminate bg-blue-900" />
          )}
        </div>

        <ol className="space-y-4">
          {STAGES.map((stage, i) => {
            const isDone = activeStage > i
            const isActive = activeStage === i
            const detail = details[stage.key]
            return (
              <li key={stage.key} className="flex items-start gap-3">
                <span
                  className={classNames(
                    'mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-white',
                    isDone && 'bg-emerald-500',
                    isActive && 'bg-blue-900',
                    !isDone && !isActive && 'border-2 border-slate-200 bg-white',
                  )}
                >
                  {isDone ? (
                    <CheckIcon className="h-3.5 w-3.5" />
                  ) : isActive ? (
                    <span className="h-2 w-2 animate-pulse rounded-full bg-white" />
                  ) : null}
                </span>
                <div className="min-w-0">
                  <p
                    className={classNames(
                      'text-sm font-medium',
                      isDone || isActive ? 'text-slate-900' : 'text-slate-400',
                    )}
                  >
                    {stage.label}
                  </p>
                  {(isActive || isDone) && detail && (
                    <p className="mt-0.5 text-xs text-slate-500">{detail}</p>
                  )}
                </div>
              </li>
            )
          })}
        </ol>

        <p className="mt-8 text-center text-xs text-slate-400">
          Your file is processed in memory and destroyed as soon as the text is
          extracted.
        </p>
      </div>
    </main>
  )
}
