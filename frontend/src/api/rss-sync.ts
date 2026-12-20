/**
 * RSS sync of each indexer's recent releases (ADR-0057). Every value here is
 * the host's own answer; whether a pass is due, and what the last one did, is
 * never worked out in the browser.
 */

import {
  queryOptions,
  useMutation,
  useQueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { getRssSync, updateRssSync } from './generated/sdk.gen'
import type { RssSyncResponse } from './generated/types.gen'
import { installHostErrors } from './host-error'

/** The bounds the host enforces on the interval; it answers 422 outside them. */
export const RSS_INTERVAL_MINUTES = { max: 120, min: 10 } as const

/** What a person sets: whether feeds are read, and how often. */
export type RssSyncSettings = {
  enabled: boolean
  intervalMinutes: number
}

export type RssSync = RssSyncSettings & {
  /** False when this host was started without scheduled tasks: nothing runs on its own. */
  running: boolean
  lastStarted: string | null
  lastFinished: string | null
  /** Null while RSS sync is off. */
  nextDue: string | null
  /** What the last pass did, in the host's words; empty before the first pass. */
  lastSummary: string
}

const rssSyncKey = ['settings', 'rss-sync'] as const

function options() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

function toRssSync(sync: RssSyncResponse): RssSync {
  return {
    enabled: sync.enabled,
    intervalMinutes: sync.interval_minutes,
    lastFinished: sync.last_finished,
    lastStarted: sync.last_started,
    lastSummary: sync.last_summary,
    nextDue: sync.next_due,
    running: sync.running,
  }
}

/** Re-read while open: a pass finishing moves the last and next times. */
export const rssSyncQuery = () =>
  queryOptions({
    queryKey: rssSyncKey,
    queryFn: async (): Promise<RssSync> => toRssSync((await getRssSync(options())).data),
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    staleTime: 10_000,
  })

/** Save the schedule; the host answers with RSS sync as it now stands. */
export function useUpdateRssSync(): UseMutationResult<RssSync, Error, RssSyncSettings> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (settings: RssSyncSettings): Promise<RssSync> =>
      toRssSync(
        (
          await updateRssSync({
            ...options(),
            body: { enabled: settings.enabled, interval_minutes: settings.intervalMinutes },
          })
        ).data,
      ),
    onSuccess: (sync) => {
      queryClient.setQueryData(rssSyncKey, sync)
    },
    retry: false,
  })
}
