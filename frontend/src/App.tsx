import { useState } from 'react'
import { ToastProvider } from './components/Toast'
import { UploadView } from './views/UploadView'
import { ProcessingView } from './views/ProcessingView'
import { DashboardView } from './views/DashboardView'

/**
 * Single-page state machine: upload -> processing -> dashboard.
 * Processing errors render a friendly error card inside ProcessingView with a
 * "Try another file" path back to upload.
 */
type Phase =
  | { name: 'upload' }
  | { name: 'processing'; sessionId: string; optIn: boolean }
  | { name: 'dashboard'; sessionId: string; optIn: boolean }

export default function App() {
  const [phase, setPhase] = useState<Phase>({ name: 'upload' })

  return (
    <ToastProvider>
      {phase.name === 'upload' && (
        <UploadView
          onUploaded={(sessionId, optIn) =>
            setPhase({ name: 'processing', sessionId, optIn })
          }
        />
      )}
      {phase.name === 'processing' && (
        <ProcessingView
          sessionId={phase.sessionId}
          onDone={() =>
            setPhase({
              name: 'dashboard',
              sessionId: phase.sessionId,
              optIn: phase.optIn,
            })
          }
          onReset={() => setPhase({ name: 'upload' })}
        />
      )}
      {phase.name === 'dashboard' && (
        <DashboardView
          sessionId={phase.sessionId}
          optIn={phase.optIn}
          onReset={() => setPhase({ name: 'upload' })}
        />
      )}
    </ToastProvider>
  )
}
