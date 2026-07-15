/**
 * Minimal SSE-over-POST client. Native EventSource only supports GET, so for
 * the chat endpoint we POST with fetch and incrementally parse the SSE wire
 * format from the response body.
 *
 * Wire format handled:
 *   event: <name>\n
 *   data: <json>\n
 *   \n            <- blank line terminates an event
 *   : comment lines are ignored
 * `data:` may repeat within one event; lines are joined with "\n".
 */

export interface SseHandler {
  (event: string, data: unknown): void
}

function dispatchBlock(block: string, onEvent: SseHandler): void {
  let eventName = 'message'
  const dataLines: string[] = []

  for (const rawLine of block.split('\n')) {
    const line = rawLine.replace(/\r$/, '')
    if (line === '' || line.startsWith(':')) continue
    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    let value = colon === -1 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'event') eventName = value
    else if (field === 'data') dataLines.push(value)
    // id/retry fields are irrelevant for our use and ignored.
  }

  if (dataLines.length === 0) return
  const raw = dataLines.join('\n')
  let data: unknown = raw
  try {
    data = JSON.parse(raw)
  } catch {
    // Leave as raw string if the payload is not JSON.
  }
  onEvent(eventName, data)
}

/**
 * POST `body` as JSON to `url` and stream SSE events back through `onEvent`.
 * Resolves when the stream ends; rejects on network/HTTP failure.
 */
export async function streamPostSse(
  url: string,
  body: unknown,
  onEvent: SseHandler,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
    },
    body: JSON.stringify(body),
    signal,
  })

  if (!res.ok || !res.body) {
    let message = 'The assistant is unavailable right now. Please try again.'
    try {
      const parsed = (await res.json()) as { detail?: unknown }
      if (typeof parsed.detail === 'string') message = parsed.detail
    } catch {
      // keep default message
    }
    throw new Error(message)
  }

  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  const pump = (chunk: string) => {
    buffer += chunk
    // Events are separated by a blank line (\n\n, tolerate \r\n\r\n).
    let idx: number
    // eslint-disable-next-line no-cond-assign
    while ((idx = buffer.search(/\n\r?\n/)) !== -1) {
      const sep = buffer.slice(idx).startsWith('\n\r\n') ? 3 : 2
      const block = buffer.slice(0, idx)
      buffer = buffer.slice(idx + sep)
      if (block.trim().length > 0) dispatchBlock(block, onEvent)
    }
  }

  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    pump(decoder.decode(value, { stream: true }))
  }
  pump(decoder.decode())
  if (buffer.trim().length > 0) dispatchBlock(buffer, onEvent)
}
