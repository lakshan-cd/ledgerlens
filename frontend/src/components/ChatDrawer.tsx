import { useEffect, useRef, useState, type FormEvent } from 'react'
import { chatUrl } from '../api/client'
import { streamPostSse } from '../api/sse'
import type {
  ChatDone,
  ChatError,
  ChatSource,
  ChatTextDelta,
  ChatToolActivity,
} from '../api/types'
import { Amount } from './Amount'
import { classNames, formatDate } from '../lib/format'
import { ChatIcon, ChevronDownIcon, SearchIcon, SendIcon, XIcon } from './icons'

interface ChatDrawerProps {
  sessionId: string
  currency: string | null
}

interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  text: string
  chips: ChatToolActivity[]
  sources: ChatSource[] | null
  error?: boolean
  streaming?: boolean
}

const SUGGESTIONS = [
  'How much did I spend on Uber?',
  'What subscriptions do I have?',
  'Did my salary come in every month?',
]

function SourcesBlock({
  sources,
  currency,
}: {
  sources: ChatSource[]
  currency: string | null
}) {
  const [open, setOpen] = useState(false)
  return (
    <div className="mt-2 border-t border-slate-100 pt-2">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="inline-flex items-center gap-1 text-xs font-medium text-blue-900 hover:underline"
        aria-expanded={open}
      >
        <ChevronDownIcon
          className={classNames('h-3 w-3 transition-transform', open && 'rotate-180')}
        />
        Sources ({sources.length})
      </button>
      {open && (
        <ul className="mt-1.5 divide-y divide-slate-100 rounded-lg border border-slate-100 bg-slate-50">
          {sources.map((s) => (
            <li key={s.txn_id} className="flex items-center gap-2 px-2.5 py-1.5">
              <span className="w-14 shrink-0 text-[11px] text-slate-500">
                {formatDate(s.date)}
              </span>
              <span
                className="min-w-0 grow truncate text-[11px] text-slate-700"
                title={s.description}
              >
                {s.description}
              </span>
              <Amount
                cents={s.amount_cents}
                currency={currency}
                signed
                className={classNames(
                  'shrink-0 text-[11px] font-medium',
                  s.amount_cents > 0 ? 'text-emerald-600' : 'text-slate-900',
                )}
              />
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function TypingDots() {
  return (
    <span className="inline-flex items-center gap-1 py-1" aria-label="Assistant is typing">
      {[0, 150, 300].map((delay) => (
        <span
          key={delay}
          className="h-1.5 w-1.5 animate-pulse rounded-full bg-slate-400"
          style={{ animationDelay: `${delay}ms` }}
        />
      ))}
    </span>
  )
}

/** Right-side chat drawer grounded in the parsed statement. */
export function ChatDrawer({ sessionId, currency }: ChatDrawerProps) {
  const [open, setOpen] = useState(false)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  const [streaming, setStreaming] = useState(false)
  const nextId = useRef(1)
  const scrollRef = useRef<HTMLDivElement>(null)
  const abortRef = useRef<AbortController | null>(null)

  useEffect(() => {
    return () => abortRef.current?.abort()
  }, [])

  useEffect(() => {
    if (!open) return
    const el = scrollRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [messages, open])

  const send = async (raw: string) => {
    const text = raw.trim()
    if (!text || streaming) return

    const userId = nextId.current++
    const assistantId = nextId.current++
    setMessages((prev) => [
      ...prev,
      { id: userId, role: 'user', text, chips: [], sources: null },
      {
        id: assistantId,
        role: 'assistant',
        text: '',
        chips: [],
        sources: null,
        streaming: true,
      },
    ])
    setInput('')
    setStreaming(true)

    const update = (fn: (m: ChatMessage) => ChatMessage) =>
      setMessages((prev) => prev.map((m) => (m.id === assistantId ? fn(m) : m)))

    abortRef.current = new AbortController()
    try {
      await streamPostSse(
        chatUrl(sessionId),
        { message: text },
        (event, data) => {
          if (event === 'text_delta') {
            const d = data as ChatTextDelta
            update((m) => ({ ...m, text: m.text + (d.text ?? '') }))
          } else if (event === 'tool_activity') {
            const d = data as ChatToolActivity
            update((m) => ({ ...m, chips: [...m.chips, d] }))
          } else if (event === 'error') {
            const d = data as ChatError
            update((m) => ({
              ...m,
              error: true,
              text: d.message || 'Something went wrong answering that.',
            }))
          } else if (event === 'done') {
            const d = data as ChatDone
            update((m) => ({
              ...m,
              sources: d.sources ?? [],
              streaming: false,
            }))
          }
        },
        abortRef.current.signal,
      )
    } catch (err) {
      update((m) => ({
        ...m,
        error: true,
        text:
          m.text ||
          (err instanceof Error
            ? err.message
            : 'The assistant is unavailable right now. Please try again.'),
      }))
    } finally {
      setStreaming(false)
      update((m) => ({ ...m, streaming: false }))
    }
  }

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    void send(input)
  }

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="fixed right-6 bottom-6 z-40 inline-flex items-center gap-2 rounded-full bg-blue-900 px-4 py-3 text-sm font-medium text-white shadow-lg transition-colors hover:bg-blue-800"
      >
        <ChatIcon className="h-4 w-4" />
        Ask your statement
      </button>
    )
  }

  return (
    <aside
      className="fixed inset-y-0 right-0 z-50 flex w-full max-w-md flex-col border-l border-slate-200 bg-white shadow-2xl"
      role="dialog"
      aria-label="Ask your statement"
    >
      {/* Header */}
      <header className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">
            Ask your statement
          </h2>
          <p className="text-xs text-slate-500">
            Answers grounded in your masked transactions
          </p>
        </div>
        <button
          type="button"
          onClick={() => setOpen(false)}
          className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
          aria-label="Close chat"
        >
          <XIcon className="h-4 w-4" />
        </button>
      </header>

      {/* Messages */}
      <div ref={scrollRef} className="grow space-y-4 overflow-y-auto px-4 py-4">
        {messages.length === 0 && (
          <div className="mt-6">
            <p className="mb-3 text-center text-xs text-slate-500">
              Try asking:
            </p>
            <div className="flex flex-col items-stretch gap-2">
              {SUGGESTIONS.map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => void send(s)}
                  className="rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-left text-sm text-slate-700 transition-colors hover:border-blue-900 hover:bg-blue-50"
                >
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((m) =>
          m.role === 'user' ? (
            <div key={m.id} className="flex justify-end">
              <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-blue-900 px-3.5 py-2 text-sm text-white">
                {m.text}
              </div>
            </div>
          ) : (
            <div key={m.id} className="flex justify-start">
              <div
                className={classNames(
                  'max-w-[90%] rounded-2xl rounded-bl-sm border px-3.5 py-2.5 text-sm',
                  m.error
                    ? 'border-red-200 bg-red-50 text-red-700'
                    : 'border-slate-200 bg-white text-slate-800',
                )}
              >
                {m.chips.length > 0 && (
                  <div className="mb-2 flex flex-col gap-1">
                    {m.chips.map((chip, i) => (
                      <span
                        key={i}
                        className="inline-flex items-start gap-1.5 self-start rounded-full bg-slate-100 px-2.5 py-1 text-[11px] text-slate-500"
                      >
                        <SearchIcon className="mt-px h-3 w-3 shrink-0" />
                        {chip.summary}
                      </span>
                    ))}
                  </div>
                )}
                {m.text ? (
                  <p className="leading-relaxed whitespace-pre-wrap">{m.text}</p>
                ) : m.streaming ? (
                  <TypingDots />
                ) : null}
                {m.sources && m.sources.length > 0 && (
                  <SourcesBlock sources={m.sources} currency={currency} />
                )}
              </div>
            </div>
          ),
        )}
      </div>

      {/* Input */}
      <form
        onSubmit={onSubmit}
        className="flex items-center gap-2 border-t border-slate-200 px-4 py-3"
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          disabled={streaming}
          placeholder={streaming ? 'Answering…' : 'Ask about your money…'}
          className="grow rounded-full border border-slate-300 px-4 py-2 text-sm outline-none focus:border-blue-900 focus:ring-2 focus:ring-blue-900/20 disabled:bg-slate-50"
        />
        <button
          type="submit"
          disabled={streaming || !input.trim()}
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-blue-900 text-white transition-colors hover:bg-blue-800 disabled:cursor-not-allowed disabled:bg-slate-300"
          aria-label="Send message"
        >
          <SendIcon className="h-4 w-4" />
        </button>
      </form>
    </aside>
  )
}
