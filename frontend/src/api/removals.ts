/**
 * Library removals the host runs in the background (ADR-0088).
 *
 * Deleting a long series' files outlasts a browser's patience, so a removal is
 * started and then followed: one read lists those running and the newest
 * finished ones, polled only while one runs. Every page reads the same list,
 * for its notices and to mark the titles on their way out.
 */

import {
  queryOptions,
  useMutation,
  useQueryClient,
  type QueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { getLibraryRemoval, listLibraryRemovals, startLibraryRemoval } from './generated/sdk.gen'
import type { LibraryRemovalResponse } from './generated/types.gen'
import { HostError, installHostErrors } from './host-error'
import { libraryResolveKey } from './queries'

/** How often a running removal is asked about. */
export const REMOVAL_POLL_MS = 1000

export type RemovalTitle = {
  target: string
  owner: string
  key: string
  /** Empty when the host could not name it. */
  title: string
  state: 'pending' | 'removing' | 'removed' | 'failed'
  filesDone: number
  /** Zero until counted, and when the files stay on disk. */
  filesTotal: number
  failedFiles: readonly { item: string; path: string; error: string | null }[]
  error: string | null
}

export type LibraryRemoval = {
  id: string
  /** ISO time; the host takes removals in this order. */
  created: string
  running: boolean
  removed: number
  failed: number
  titles: readonly RemovalTitle[]
}

function toRemoval(row: LibraryRemovalResponse): LibraryRemoval {
  return {
    created: row.created,
    failed: row.failed,
    id: row.id,
    removed: row.removed,
    running: row.state === 'running',
    titles: row.titles.map((title) => ({
      error: title.error,
      failedFiles: title.failed_files.map((file) => ({
        error: file.error ?? null,
        item: file.item,
        path: file.path,
      })),
      filesDone: title.files_done,
      filesTotal: title.files_total,
      key: title.key,
      owner: title.owner,
      state: title.state,
      target: title.target,
      title: title.title,
    })),
  }
}

function options() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

const removalsKey = ['library-removals'] as const

export const libraryRemovalsQuery = () =>
  queryOptions({
    queryKey: removalsKey,
    queryFn: async (): Promise<readonly LibraryRemoval[]> =>
      (await listLibraryRemovals(options())).data.map(toRemoval),
    refetchInterval: (query) =>
      (query.state.data ?? []).some((removal) => removal.running) ? REMOVAL_POLL_MS : false,
    staleTime: 0,
  })

/**
 * One removal by id, which names every title also where the list leaves some
 * out. Asked until the host answers, or says it does not know it.
 */
export const libraryRemovalQuery = (id: string) =>
  queryOptions({
    queryKey: ['library-removal', id] as const,
    queryFn: async (): Promise<LibraryRemoval> =>
      toRemoval((await getLibraryRemoval({ ...options(), path: { removal_id: id } })).data),
    retry: (_count, error) => !(error instanceof HostError && error.status === 404),
    retryDelay: REMOVAL_POLL_MS,
    refetchInterval: (query) => (query.state.data?.running === true ? REMOVAL_POLL_MS : false),
    staleTime: 0,
  })

/** Titles on their way out. One that failed is an ordinary title again. */
export function titlesBeingRemoved(removals: readonly LibraryRemoval[]): readonly string[] {
  return removals
    .filter((removal) => removal.running)
    .flatMap((removal) => removal.titles)
    .filter((title) => title.state !== 'failed')
    .map((title) => title.target)
}

/**
 * The removals this tab started and has not dismissed, as the host first answered them.
 *
 * A short one can be over before the list is next read, and would then look
 * like any removal that finished before the page opened, which is not news.
 */
export const startedRemovalsQuery = () =>
  queryOptions({
    queryKey: ['library-removals-started'] as const,
    queryFn: (): readonly LibraryRemoval[] => [],
    gcTime: Number.POSITIVE_INFINITY,
    initialData: [] as readonly LibraryRemoval[],
    staleTime: Number.POSITIVE_INFINITY,
  })

export type StartRemovalInput = { targets: readonly string[]; deleteFiles: boolean }

/**
 * Start removing titles; the answer comes before any of the work.
 *
 * Not retried: a start whose answer was lost may be running already.
 */
export function useStartRemoval(): UseMutationResult<LibraryRemoval, Error, StartRemovalInput> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: StartRemovalInput): Promise<LibraryRemoval> => {
      const result = await startLibraryRemoval({
        ...options(),
        body: { delete_files: input.deleteFiles, targets: [...input.targets] },
      })
      return toRemoval(result.data)
    },
    onSuccess: (started) => {
      const add = (known: readonly LibraryRemoval[] | undefined) => [...(known ?? []), started]
      queryClient.setQueryData(startedRemovalsQuery().queryKey, add)
      queryClient.setQueryData(libraryRemovalsQuery().queryKey, add)
      // `cancelRefetch` drops a list asked for before this start: it would
      // answer without the removal, which reads as one a restart ended.
      void queryClient.invalidateQueries({ queryKey: removalsKey }, { cancelRefetch: true })
      void queryClient.invalidateQueries({ queryKey: libraryResolveKey })
    },
    retry: false,
  })
}

/** Refresh every read that named a removal's titles, once it is over. */
export function refreshAfterRemoval(queryClient: QueryClient, removal: LibraryRemoval): void {
  for (const { key, owner, state } of removal.titles) {
    // Nothing is left to read of a removed title, and asking would answer 404.
    if (state === 'removed') queryClient.removeQueries({ queryKey: ['target', owner, key] })
    else void queryClient.invalidateQueries({ queryKey: ['target', owner, key] })
  }
  for (const scope of [
    'library',
    'calendar',
    // Its rows join the title's name, which nothing answers for any more.
    'history',
    'wanted',
    'release-candidates',
    // A removed title can be added again.
    'metadata-search',
    libraryResolveKey[0],
  ])
    void queryClient.invalidateQueries({ queryKey: [scope] })
}
