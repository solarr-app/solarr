import { useQueryClient } from '@tanstack/react-query'
import { type RefObject, useRef, useState } from 'react'

import { codedRefusal } from '../../api/host-error'
import { useRequestTitle } from '../../api/mutations'
import type { OwnRequest, RemainingRequests, RequestableTitle } from '../../api/reads'
import { startRequestJob, updateRequestJob } from '../../api/request-jobs'
import { type Translate, useTranslate } from '../../i18n/i18n-context'
import { usePermission } from '../../shell/permissions'
import { ErrorState } from '../../ui'
import { kindNotAllowedMessage, notSetUpMessage, refusalMessage } from './request-status'

export type TitleRequest = {
  /** The reader's own requests for the title that still stand. */
  activeRequests: readonly OwnRequest[]
  /** What was just asked for, or that it had already arrived. */
  announcement: string | null
  /** Why nothing of this title can be requested, or null. */
  blocked: string | null
  /** Whether this reader may remove recorded requests for this title. */
  canRemove: boolean
  /** Whether this reader may submit new requests for this title's media type. */
  canSubmit: boolean
  /** Why the last request was refused, where that is a failure. */
  refusal: string | null
  clearAnnouncement: () => void
  isPending: boolean
  kindRemaining: RemainingRequests | undefined
  /** How many are left this week; null without a limit. */
  left: number | null
  statusRef: RefObject<HTMLDivElement | null>
  /** Asks for the named parts, or for the whole title with none. */
  submit: (parts: readonly string[], onRequested?: () => void) => void
}

/** Asking for one title, wherever it is offered: what is left, refused and said. */
export function useTitleRequest(
  title: RequestableTitle,
  remaining: readonly RemainingRequests[] | undefined,
): TitleRequest {
  const t = useTranslate()
  const isRequester = usePermission('requests.own')
  const canManageLibrary = usePermission('library.manage')
  const canViewRequests = usePermission('requests.view')
  const canRemove = isRequester || canManageLibrary || canViewRequests
  const queryClient = useQueryClient()
  const requestMutation = useRequestTitle()
  const [requested, setRequested] = useState<string | null>(null)
  const statusRef = useRef<HTMLDivElement>(null)

  const kindRemaining = remaining?.find((entry) => entry.kind === title.kind)
  const canSubmit = canRemove && (kindRemaining?.canRequest ?? false)
  const anyAllowed = remaining !== undefined && remaining.length > 0
  const kindAllowed = remaining === undefined || kindRemaining !== undefined
  // Why nothing of this title can be requested; what is already asked for or
  // complete is said instead. Viewers are read-only rather than blocked.
  const blocked = !canRemove
    ? null
    : !kindAllowed
      ? anyAllowed
        ? kindNotAllowedMessage(t, title.kind)
        : t('requests.noneAllowed')
      : !(kindRemaining?.setUp ?? true)
        ? notSetUpMessage(t, title.kind)
        : null

  const { error } = requestMutation
  // Asked from a page gone stale: good news, so it is told as such.
  const arrived = error !== null && codedRefusal(error, 'already_available') !== null
  // Keep keyboard focus off <body> when controls are replaced by status.
  const focusStatus = () => requestAnimationFrame(() => statusRef.current?.focus())

  return {
    activeRequests: title.requests.filter((row) => row.status !== 'removed'),
    announcement:
      requested ??
      (arrived
        ? t(
            (requestMutation.variables?.parts.length ?? 0) > 1
              ? 'requests.refusal.alreadyAvailableSeveral'
              : 'requests.refusal.alreadyAvailable',
          )
        : null),
    blocked,
    canRemove,
    canSubmit,
    clearAnnouncement: () => setRequested(null),
    isPending: requestMutation.isPending,
    kindRemaining,
    left: kindRemaining?.left ?? null,
    refusal: error === null || arrived ? null : refusalMessage(t, title.kind, error),
    statusRef,
    submit: (parts, onRequested) => {
      setRequested(null)
      const jobId = startRequestJob(queryClient, {
        partsCount: parts.length,
        title: title.title,
      })
      requestMutation.mutate(
        { kind: title.kind, namespace: title.namespace, parts, value: title.value },
        {
          onSuccess: () => {
            updateRequestJob(queryClient, jobId, { phase: 'requested' })
            onRequested?.()
            setRequested(
              parts.length === 0
                ? t('requests.title.requested.whole', { title: title.title })
                : t('requests.title.requested.seasons', {
                    count: parts.length,
                    title: title.title,
                  }),
            )
            focusStatus()
          },
          onError: (failure) => {
            if (codedRefusal(failure, 'already_available') !== null) {
              updateRequestJob(queryClient, jobId, { phase: 'available' })
              focusStatus()
            } else {
              updateRequestJob(queryClient, jobId, {
                error: refusalMessage(t, title.kind, failure),
                phase: 'failed',
              })
            }
          },
        },
      )
    },
  }
}

/** What became of a request: announced, and explained where it was refused. */
export function TitleRequestOutcome({ request }: Readonly<{ request: TitleRequest }>) {
  const t = useTranslate()
  return (
    <>
      <div className="outline-none" ref={request.statusRef} role="status" tabIndex={-1}>
        {request.announcement === null ? null : (
          <p className="text-body font-medium text-status-ok">{request.announcement}</p>
        )}
      </div>
      {request.refusal === null ? null : (
        <ErrorState description={request.refusal} title={t('requests.refusal.title')} />
      )}
    </>
  )
}

/** The button that asks for a whole title, by what the title is. */
export function wholeRequestLabel(t: Translate, kind: string): string {
  if (kind === 'movie') return t('requests.title.request.movie')
  if (kind === 'audiobook') return t('requests.title.request.audiobook')
  return t('requests.title.request.other')
}
