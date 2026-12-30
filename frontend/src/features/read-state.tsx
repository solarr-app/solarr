import type { ReactNode } from 'react'

import { useTranslate } from '../i18n/i18n-context'
import { useFailureMessage } from '../shell/permissions'
import { ErrorState, PendingSkeleton, PendingState, type SkeletonShape } from '../ui'

export type ReadStateProps<TData> = {
  /** What is loading, in the operator's words: "the queue". */
  subject: string
  isPending: boolean
  error: unknown
  data: TData | undefined
  /** Left out where asking again cannot help. */
  onRetry?: (() => void) | undefined
  /**
   * The sentence for a failure, where the host's own words are not for this
   * reader. Undefined says only that it did not load.
   */
  describe?: ((error: unknown) => string | undefined) | undefined
  /** What a person can do about a failure besides retrying, beside the retry. */
  action?: ReactNode
  /**
   * Shape the pending state takes: the content it stands in for (rows of a
   * list or table, a poster grid, a title's header), or the one-line pending
   * pattern for anything without a shape of its own, or nothing where a
   * neighbouring read already stands for the wait.
   */
  pending?: SkeletonShape | 'state' | 'none'
  children: (data: TData) => ReactNode
}

/**
 * The one place a read's three outcomes are rendered.
 *
 * Pending and error are announced (`role="status"`, `role="alert"`) by the 3.1
 * patterns, so a page that uses this gate cannot forget to announce a change.
 * The content is a function of loaded data, which is what keeps a page from
 * rendering half a read.
 *
 * A refresh that fails keeps what was already read, with the failure above it:
 * taking the content away would also discard whatever it holds, such as an
 * unsaved edit or a search it is watching. The failure keeps its own
 * slot, so its coming and going never remounts the content.
 */
export function ReadState<TData>({
  action,
  children,
  data,
  describe,
  error,
  isPending,
  onRetry,
  pending = 'state',
  subject,
}: ReadStateProps<TData>) {
  const t = useTranslate()
  const failure = useFailureMessage()
  const refusal =
    error === null || error === undefined ? null : (
      <ErrorState
        action={action}
        description={
          describe === undefined ? failure(error, t('state.error.title')) : describe(error)
        }
        {...(onRetry === undefined ? {} : { onRetry })}
      />
    )
  if (refusal !== null && data === undefined) return refusal
  if (isPending || data === undefined) {
    if (pending === 'none') return null
    return pending === 'state' ? (
      <PendingState subject={subject} />
    ) : (
      <PendingSkeleton shape={pending} subject={subject} />
    )
  }
  return (
    <>
      {refusal}
      {children(data)}
    </>
  )
}
