import type { ReactNode } from 'react'

import { useTranslate } from '../i18n/i18n-context'
import { useFailureMessage } from '../shell/permissions'
import { ErrorState, PendingState, ToastCard, ToastStack } from '../ui'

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
  /**
   * Draw at the foot of the viewport instead of in place, for a write whose
   * control is not where its answer would be. A selection toolbar follows the
   * reader down a list and goes away with the selection, and a row goes with
   * what it was asked to remove.
   */
  floating?: boolean
  /** Keep a floating write's refusal beside its form, where it can be corrected. */
  errorInPlace?: boolean
  /**
   * What a floating message is about, such as a row's title: away from its row,
   * neither "it was not removed" nor its Dismiss would say which one.
   */
  about?: string | undefined
  /** A floating outcome that names something that went wrong stays until dismissed. */
  needsReading?: boolean
}

/**
 * The one place a write's three outcomes are rendered.
 *
 * Pending, failed and succeeded are announced — `role="status"` and
 * `role="alert"` through the 3.1 patterns — rather than drawn as a button that
 * changes colour, because a write whose result a reader cannot perceive is the
 * failure this slice exists to avoid. The error carries the host's own message,
 * and dismissing it is a keyboard-reachable control rather than a timeout. Only a
 * clean `floating` receipt passes by itself.
 */
export function WriteState({
  about,
  error,
  errorInPlace = false,
  failedTitle,
  floating = false,
  isPending,
  needsReading = false,
  onDismiss,
  outcome,
  subject,
}: WriteStateProps) {
  const t = useTranslate()
  const failure = useFailureMessage()
  const failed = error !== null && error !== undefined
  if (floating && !(errorInPlace && failed && !isPending)) {
    if (!isPending && !failed && (outcome === undefined || outcome === null)) return null
    return (
      <ToastStack>
        {isPending ? (
          <PendingState className="shadow-raised" delayMs={0} subject={subject} />
        ) : (
          <ToastCard
            isAlert={failed}
            dismissLabel={about && t('queue.notice.dismiss', { title: about })}
            detail={failed ? failure(error, t('state.error.title')) : undefined}
            message={
              !failed
                ? outcome
                : about === undefined
                  ? failedTitle
                  : t('queue.notice.failed', { failed: failedTitle, title: about })
            }
            onDismiss={onDismiss}
            persistent={failed || needsReading}
            tone={failed || needsReading ? 'critical' : 'neutral'}
          />
        )}
      </ToastStack>
    )
  }
  // Drawn at once: a person who just pressed the control is waiting for it.
  if (isPending) return <PendingState delayMs={0} subject={subject} />
  if (failed) {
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
