import { queryOptions, type QueryClient } from '@tanstack/react-query'

import type { OwnRequest, RequestStatus } from './reads'

export type RequestJobPhase = 'submitting' | RequestStatus | 'failed'

/** One request submitted from this browser tab, followed through its background search. */
export type TrackedRequestJob = {
  id: string
  title: string
  kind: string
  partsCount: number
  /** Row ids returned by POST /api/v1/requests once recorded. */
  rowIds: readonly number[] | null
  phase: RequestJobPhase
  error: string | null
}

export const trackedRequestsKey = ['request-jobs'] as const

/** Client-only cache of requests submitted in this tab, followed like RemovalNotices. */
export const trackedRequestsQuery = () =>
  queryOptions({
    initialData: [] as readonly TrackedRequestJob[],
    queryFn: (): readonly TrackedRequestJob[] => [],
    queryKey: trackedRequestsKey,
    staleTime: Infinity,
  })

let nextJobId = 0

/** Highest-priority status across one request's rows (searching stays active until all settle). */
export function phaseOfRows(rows: readonly Pick<OwnRequest, 'status'>[]): RequestStatus {
  const statuses = rows.map((row) => row.status)
  if (statuses.includes('searching')) return 'searching'
  if (statuses.includes('downloading')) return 'downloading'
  if (statuses.includes('on_hold')) return 'on_hold'
  if (statuses.includes('partly_available')) return 'partly_available'
  if (statuses.includes('available')) return 'available'
  if (statuses.includes('not_out_yet')) return 'not_out_yet'
  if (statuses.includes('not_found_yet')) return 'not_found_yet'
  return 'removed'
}

export function startRequestJob(
  queryClient: QueryClient,
  input: Readonly<{ kind: string; partsCount: number; title: string }>,
): string {
  nextJobId += 1
  const id = `request-job-${nextJobId}`
  const job: TrackedRequestJob = {
    error: null,
    id,
    kind: input.kind,
    partsCount: input.partsCount,
    phase: 'submitting',
    rowIds: null,
    title: input.title,
  }
  queryClient.setQueryData<readonly TrackedRequestJob[]>(trackedRequestsKey, (known = []) => [
    ...known,
    job,
  ])
  return id
}

export function updateRequestJob(
  queryClient: QueryClient,
  id: string,
  update: Partial<Pick<TrackedRequestJob, 'error' | 'phase' | 'rowIds'>>,
): void {
  queryClient.setQueryData<readonly TrackedRequestJob[]>(trackedRequestsKey, (known = []) =>
    known.map((job) => (job.id === id ? { ...job, ...update } : job)),
  )
}

export function dismissRequestJob(queryClient: QueryClient, id: string): void {
  queryClient.setQueryData<readonly TrackedRequestJob[]>(trackedRequestsKey, (known = []) =>
    known.filter((job) => job.id !== id),
  )
}
