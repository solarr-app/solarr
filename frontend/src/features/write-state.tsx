import type { ReactNode } from 'react'

import { useTranslate } from '../i18n/i18n-context'
import { useFailureMessage } from '../shell/permissions'
import { ErrorState, PendingState } from '../ui'

export type WriteStateProps = {
  /** What is being written, in the operator's words: "the search". */
  subject: string
  isPending: boolean
  error: unknown
  /** What happened, once it did. `null` while nothing has been written yet. */
  outcome?: ReactNode
  /** The title an error is announced under. */
  failedTitle: string
  onDismiss: () => void
}

/**
 * The one place a write's three outcomes are rendered.
 *
 * Pending, failed and succeeded are announced — `role="status"` and
 * `role="alert"` through the 3.1 patterns — rather than drawn as a button that
 * changes colour, because a write whose result a reader cannot perceive is the
 * failure this slice exists to avoid. The error carries the host's own message,
 * and dismissing it is a keyboard-reachable control rather than a timeout.
 */
export function WriteState({
  error,
  failedTitle,
  isPending,
  onDismiss,
  outcome,
  subject,
}: WriteStateProps) {
  const t = useTranslate()
  const failure = useFailureMessage()
  // Drawn at once: a person who just pressed the control is waiting for it.
  if (isPending) return <PendingState delayMs={0} subject={subject} />
  if (error !== null && error !== undefined) {
    return (
      <ErrorState
        description={failure(error, t('state.error.title'))}
        onRetry={onDismiss}
        retryLabel={t('action.dismiss')}
        title={failedTitle}
      />
    )
  }
  if (outcome === undefined || outcome === null) return null
  return (
    <div className="grid gap-2 rounded-sm bg-surface-sunken p-panel" role="status">
      {outcome}
    </div>
  )
}
