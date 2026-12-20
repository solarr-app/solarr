/**
 * Unmonitor deleted items (ADR-0078). A refresh forgets the record of a file
 * deleted outside Solarr either way; on, its item also stops being monitored,
 * so it is not acquired again. Off by default, as upstream.
 */

import {
  queryOptions,
  useMutation,
  useQueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { getUnmonitorDeleted, updateUnmonitorDeleted } from './generated/sdk.gen'
import { installHostErrors } from './host-error'

const unmonitorDeletedKey = ['settings', 'unmonitor-deleted'] as const

function options() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

export const unmonitorDeletedQuery = () =>
  queryOptions({
    queryKey: unmonitorDeletedKey,
    queryFn: async (): Promise<boolean> => (await getUnmonitorDeleted(options())).data.enabled,
  })

/** Save the setting; the host answers with what it now holds. */
export function useUpdateUnmonitorDeleted(): UseMutationResult<boolean, Error, boolean> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (enabled: boolean): Promise<boolean> =>
      (await updateUnmonitorDeleted({ ...options(), body: { enabled } })).data.enabled,
    onSuccess: (saved) => {
      queryClient.setQueryData(unmonitorDeletedKey, saved)
    },
    retry: false,
  })
}
