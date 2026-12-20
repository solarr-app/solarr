/**
 * Completed download handling (ADR-0071). Off, an imported download stays in
 * its client; on, the host removes it with its data once the client is done
 * with it, such as a torrent stopped at its share limit. The host decides; the
 * browser only sets the one value.
 */

import {
  queryOptions,
  useMutation,
  useQueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { getCompletedDownloads, updateCompletedDownloads } from './generated/sdk.gen'
import { installHostErrors } from './host-error'

export type CompletedDownloads = {
  remove: boolean
}

const completedDownloadsKey = ['settings', 'completed-downloads'] as const

function options() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

export const completedDownloadsQuery = () =>
  queryOptions({
    queryKey: completedDownloadsKey,
    queryFn: async (): Promise<CompletedDownloads> => ({
      remove: (await getCompletedDownloads(options())).data.remove,
    }),
  })

/** Save the setting; the host answers with what it now holds. */
export function useUpdateCompletedDownloads(): UseMutationResult<
  CompletedDownloads,
  Error,
  CompletedDownloads
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (settings: CompletedDownloads): Promise<CompletedDownloads> => ({
      remove: (await updateCompletedDownloads({ ...options(), body: { remove: settings.remove } }))
        .data.remove,
    }),
    onSuccess: (settings) => {
      queryClient.setQueryData(completedDownloadsKey, settings)
    },
    retry: false,
  })
}
