/**
 * Stalled download handling (ADR-0064). Off, a stalled download is only
 * marked in Downloads; on, the host fails one that made no progress for the
 * timeout. The clock lives in the host; the browser only sets the two values.
 */

import {
  queryOptions,
  useMutation,
  useQueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { getStalledDownloads, updateStalledDownloads } from './generated/sdk.gen'
import type { StalledDownloadsResponse } from './generated/types.gen'
import { installHostErrors } from './host-error'

/** The bounds the host enforces on the timeout; it answers 422 outside them. */
export const STALLED_TIMEOUT_MINUTES = { max: 1440, min: 15 } as const

export type StalledDownloads = {
  enabled: boolean
  timeoutMinutes: number
}

const stalledDownloadsKey = ['settings', 'stalled-downloads'] as const

function options() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

function toStalledDownloads(settings: StalledDownloadsResponse): StalledDownloads {
  return { enabled: settings.enabled, timeoutMinutes: settings.timeout_minutes }
}

export const stalledDownloadsQuery = () =>
  queryOptions({
    queryKey: stalledDownloadsKey,
    queryFn: async (): Promise<StalledDownloads> =>
      toStalledDownloads((await getStalledDownloads(options())).data),
  })

/** Save both values; the host answers with what it now holds. */
export function useUpdateStalledDownloads(): UseMutationResult<
  StalledDownloads,
  Error,
  StalledDownloads
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (settings: StalledDownloads): Promise<StalledDownloads> =>
      toStalledDownloads(
        (
          await updateStalledDownloads({
            ...options(),
            body: { enabled: settings.enabled, timeout_minutes: settings.timeoutMinutes },
          })
        ).data,
      ),
    onSuccess: (settings) => {
      queryClient.setQueryData(stalledDownloadsKey, settings)
    },
    retry: false,
  })
}
