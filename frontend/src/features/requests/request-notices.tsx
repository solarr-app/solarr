import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'

import { allRequestsQuery, myRequestsQuery } from '../../api/queries'
import {
  dismissRequestJob,
  phaseOfRows,
  trackedRequestsQuery,
  updateRequestJob,
  type TrackedRequestJob,
} from '../../api/request-jobs'
import { useTranslate } from '../../i18n/i18n-context'
import { usePermission } from '../../shell/permissions'
import { IndeterminateBar, ToastCard, ToastStack } from '../../ui'

/** How often an active background search for a submitted request is checked. */
export const REQUEST_JOB_POLL_MS = 2_000

/**
 * Progress and outcome notices for requests submitted in this tab, following
 * the same background-job toast pattern as `RemovalNotices`.
 */
export function RequestNotices() {
  const queryClient = useQueryClient()
  const isAdminView = usePermission('requests.view')
  const { data: jobs } = useQuery(trackedRequestsQuery())
  const hasSearching = jobs.some((job) => job.phase === 'searching')

  const mine = useQuery({
    ...myRequestsQuery(),
    enabled: hasSearching && !isAdminView,
    refetchInterval: hasSearching ? REQUEST_JOB_POLL_MS : false,
  })
  const everyone = useQuery({
    ...allRequestsQuery(),
    enabled: hasSearching && isAdminView,
    refetchInterval: hasSearching ? REQUEST_JOB_POLL_MS : false,
  })
  const rows = isAdminView ? everyone.data : mine.data

  useEffect(() => {
    if (rows === undefined || !hasSearching) return
    const byId = new Map(rows.map((row) => [row.id, row]))
    let settledAny = false
    for (const job of jobs) {
      if (job.phase !== 'searching' || job.rowIds === null) continue
      const matched = job.rowIds.flatMap((id) => {
        const found = byId.get(id)
        return found === undefined ? [] : [found]
      })
      if (matched.length === 0) continue
      const nextPhase = phaseOfRows(matched)
      if (nextPhase !== 'searching') {
        updateRequestJob(queryClient, job.id, { phase: nextPhase })
        settledAny = true
      }
    }
    if (settledAny) {
      void queryClient.invalidateQueries({ queryKey: ['requests'] })
    }
  }, [hasSearching, jobs, queryClient, rows])

  if (jobs.length === 0) return null

  return (
    <ToastStack>
      {jobs.map((job) => (
        <RequestJobToast
          job={job}
          key={job.id}
          onDismiss={() => dismissRequestJob(queryClient, job.id)}
        />
      ))}
    </ToastStack>
  )
}

function RequestJobToast({
  job,
  onDismiss,
}: Readonly<{ job: TrackedRequestJob; onDismiss: () => void }>) {
  const t = useTranslate()
  const { error, partsCount, phase, title } = job

  if (phase === 'submitting') {
    const label = t('requests.job.submitting', { title })
    return (
      <ToastCard
        detail={
          partsCount > 0 ? t('requests.job.submitting.seasons', { count: partsCount }) : undefined
        }
        message={
          <div className="grid gap-1.5">
            <span>{label}</span>
            <IndeterminateBar />
          </div>
        }
        onDismiss={onDismiss}
        persistent
      />
    )
  }

  if (phase === 'searching') {
    const label = t('requests.job.searching', { title })
    return (
      <ToastCard
        detail={
          partsCount > 0
            ? t('requests.job.searching.seasons', { count: partsCount })
            : t('requests.job.searching.detail')
        }
        message={
          <div className="grid gap-1.5">
            <span>{label}</span>
            <IndeterminateBar />
          </div>
        }
        onDismiss={onDismiss}
        persistent
      />
    )
  }

  if (phase === 'failed') {
    return (
      <ToastCard
        detail={error ?? undefined}
        isAlert
        message={t('requests.job.failed', { title })}
        onDismiss={onDismiss}
        persistent
        tone="critical"
      />
    )
  }

  const outcome: Readonly<{ detail?: string; message: string; persistent?: boolean }> =
    phase === 'downloading'
      ? {
          detail: t('requests.job.downloading.detail'),
          message: t('requests.job.downloading', { title }),
        }
      : phase === 'available'
        ? {
            message: t('requests.job.available', { title }),
          }
        : phase === 'not_out_yet'
          ? {
              detail: t('requests.job.notOutYet.detail'),
              message: t('requests.job.notOutYet', { title }),
            }
          : phase === 'on_hold'
            ? {
                detail: t('requests.job.onHold.detail'),
                message: t('requests.job.onHold', { title }),
                persistent: true,
              }
            : {
                detail: t('requests.job.notFoundYet.detail'),
                message: t('requests.job.notFoundYet', { title }),
              }

  return (
    <ToastCard
      detail={outcome.detail}
      message={outcome.message}
      onDismiss={onDismiss}
      persistent={outcome.persistent}
    />
  )
}
