import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { classNames } from '../lib/format'
import { AlertIcon, CheckIcon, XIcon } from './icons'

type ToastKind = 'error' | 'success' | 'info'

interface Toast {
  id: number
  kind: ToastKind
  message: string
}

interface ToastContextValue {
  push: (message: string, kind?: ToastKind) => void
}

const ToastContext = createContext<ToastContextValue>({ push: () => {} })

export function useToast(): ToastContextValue {
  return useContext(ToastContext)
}

const KIND_STYLES: Record<ToastKind, string> = {
  error: 'border-l-red-500',
  success: 'border-l-emerald-500',
  info: 'border-l-blue-900',
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const nextId = useRef(1)

  const dismiss = useCallback((id: number) => {
    setToasts((prev) => prev.filter((t) => t.id !== id))
  }, [])

  const push = useCallback(
    (message: string, kind: ToastKind = 'info') => {
      const id = nextId.current++
      setToasts((prev) => [...prev.slice(-3), { id, kind, message }])
      window.setTimeout(() => dismiss(id), 5000)
    },
    [dismiss],
  )

  const value = useMemo(() => ({ push }), [push])

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed top-4 right-4 z-[100] flex w-80 flex-col gap-2">
        {toasts.map((t) => (
          <div
            key={t.id}
            role="status"
            className={classNames(
              'pointer-events-auto flex items-start gap-2 rounded-xl border border-slate-200 border-l-4 bg-white p-3 shadow-lg',
              KIND_STYLES[t.kind],
            )}
          >
            <span
              className={classNames(
                'mt-0.5 shrink-0',
                t.kind === 'error' && 'text-red-500',
                t.kind === 'success' && 'text-emerald-600',
                t.kind === 'info' && 'text-blue-900',
              )}
            >
              {t.kind === 'success' ? <CheckIcon /> : <AlertIcon />}
            </span>
            <p className="grow text-sm text-slate-700">{t.message}</p>
            <button
              type="button"
              onClick={() => dismiss(t.id)}
              className="shrink-0 rounded p-0.5 text-slate-400 hover:text-slate-600"
              aria-label="Dismiss notification"
            >
              <XIcon className="h-3.5 w-3.5" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}
