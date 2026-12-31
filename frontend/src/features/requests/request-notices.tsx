import { useQuery, useQueryClient } from '@tanstack/react-query'

import {
  dismissRequestJob,
  trackedRequestsQuery,
  type TrackedRequestJob,
} from '../../api/request-jobs'
import { useTranslate } from '../../i18n/i18n-context'
import { IndeterminateBar, ToastCard, ToastStack } from '../../ui'

/**
 * Confirmation and failure notices for request actions in this browser tab.
 */
export function RequestNotices() {
  const queryClient = useQueryClient()
  const { data: jobs } = useQuery(trackedRequestsQuery())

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
  const { error, partLabel, partsCount, phase, title } = job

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

  if (phase === 'removed') {
    return (
      <ToastCard
        message={
          partLabel === null
            ? t('requests.job.removed', { title })
            : t('requests.job.removed.part', { part: partLabel, title })
        }
        onDismiss={onDismiss}
      />
    )
  }

  if (phase === 'available') {
    return <ToastCard message={t('requests.job.available', { title })} onDismiss={onDismiss} />
  }

  return (
    <ToastCard
      detail={
        partsCount > 0 ? t('requests.job.requested.seasons', { count: partsCount }) : undefined
      }
      message={t('requests.job.requested', { title })}
      onDismiss={onDismiss}
    />
  )
}
