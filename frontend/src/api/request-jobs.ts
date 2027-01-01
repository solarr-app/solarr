import { queryOptions, type QueryClient } from '@tanstack/react-query'

export type RequestJobPhase = 'submitting' | 'requested' | 'available' | 'removed' | 'failed'

/** One request action notice shown in this browser tab. */
export type TrackedRequestJob = {
  id: string
  title: string
  partLabel: string | null
  partsCount: number
  phase: RequestJobPhase
  error: string | null
}

export const trackedRequestsKey = ['request-jobs'] as const

/** Client-only cache of request confirmation and error notices in this tab. */
export const trackedRequestsQuery = () =>
  queryOptions({
    enabled: false,
    initialData: [] as readonly TrackedRequestJob[],
    queryFn: (): readonly TrackedRequestJob[] => [],
    queryKey: trackedRequestsKey,
    staleTime: Infinity,
  })

let nextJobId = 0

export function startRequestJob(
  queryClient: QueryClient,
  input: Readonly<{ partsCount: number; title: string }>,
): string {
  nextJobId += 1
  const id = `request-job-${nextJobId}`
  const job: TrackedRequestJob = {
    error: null,
    id,
    partLabel: null,
    partsCount: input.partsCount,
    phase: 'submitting',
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
  update: Partial<Pick<TrackedRequestJob, 'error' | 'phase'>>,
): void {
  queryClient.setQueryData<readonly TrackedRequestJob[]>(trackedRequestsKey, (known = []) =>
    known.map((job) => (job.id === id ? { ...job, ...update } : job)),
  )
}

export function notifyRequestRemoved(
  queryClient: QueryClient,
  input: Readonly<{ partLabel: string | null; title: string }>,
): string {
  nextJobId += 1
  const id = `request-job-${nextJobId}`
  const job: TrackedRequestJob = {
    error: null,
    id,
    partLabel: input.partLabel,
    partsCount: 0,
    phase: 'removed',
    title: input.title,
  }
  queryClient.setQueryData<readonly TrackedRequestJob[]>(trackedRequestsKey, (known = []) => [
    ...known,
    job,
  ])
  return id
}

export function dismissRequestJob(queryClient: QueryClient, id: string): void {
  queryClient.setQueryData<readonly TrackedRequestJob[]>(trackedRequestsKey, (known = []) =>
    known.filter((job) => job.id !== id),
  )
}
