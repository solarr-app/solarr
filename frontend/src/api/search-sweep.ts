/**
 * The scheduled missing/cutoff search sweep (ADR-0055). Every value here is the
 * host's own answer; whether a pass is due, and what the last one did, is never
 * worked out in the browser.
 */

import {
  queryOptions,
  useMutation,
  useQueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { getSearchSweep, updateSearchSweep } from './generated/sdk.gen'
import type { SearchSweepResponse } from './generated/types.gen'
import { installHostErrors } from './host-error'

/** The bounds the host enforces on the two numbers; it answers 422 outside them. */
export const SWEEP_INTERVAL_HOURS = { max: 168, min: 1 } as const
export const SWEEP_BUDGET = { max: 500, min: 1 } as const

/** What a person sets: whether the sweep runs, how often and how much per pass. */
export type SearchSweepSettings = {
  enabled: boolean
  intervalHours: number
  budget: number
}

export type SearchSweep = SearchSweepSettings & {
  /** False when this host was started without scheduled tasks: nothing runs on its own. */
  running: boolean
  lastStarted: string | null
  lastFinished: string | null
  /** Null while the sweep is off. */
  nextDue: string | null
  /** What the last pass did, in the host's words; empty before the first pass. */
  lastSummary: string
}

const searchSweepKey = ['settings', 'search-sweep'] as const

function options() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

function toSearchSweep(sweep: SearchSweepResponse): SearchSweep {
  return {
    budget: sweep.budget,
    enabled: sweep.enabled,
    intervalHours: sweep.interval_hours,
    lastFinished: sweep.last_finished,
    lastStarted: sweep.last_started,
    lastSummary: sweep.last_summary,
    nextDue: sweep.next_due,
    running: sweep.running,
  }
}

/** Re-read while open: a pass finishing moves the last and next times. */
export const searchSweepQuery = () =>
  queryOptions({
    queryKey: searchSweepKey,
    queryFn: async (): Promise<SearchSweep> =>
      toSearchSweep((await getSearchSweep(options())).data),
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    staleTime: 10_000,
  })

/** Save the schedule; the host answers with the sweep as it now stands. */
export function useUpdateSearchSweep(): UseMutationResult<SearchSweep, Error, SearchSweepSettings> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (settings: SearchSweepSettings): Promise<SearchSweep> =>
      toSearchSweep(
        (
          await updateSearchSweep({
            ...options(),
            body: {
              budget: settings.budget,
              enabled: settings.enabled,
              interval_hours: settings.intervalHours,
            },
          })
        ).data,
      ),
    onSuccess: (sweep) => {
      queryClient.setQueryData(searchSweepKey, sweep)
    },
    retry: false,
  })
}
