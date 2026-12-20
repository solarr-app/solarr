/**
 * Automatic per-episode scene numbering from TheXEM (ADR-0080).
 *
 * Enabled by default, matching upstream Sonarr: adding or refreshing a
 * TVDB-numbered series pulls its scene mapping from TheXEM while keeping any
 * numbers entered manually.
 */

import {
  queryOptions,
  useMutation,
  useQueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { getSceneNumbering, updateSceneNumbering } from './generated/sdk.gen'
import { installHostErrors } from './host-error'

const sceneNumberingKey = ['settings', 'scene-numbering'] as const

function options() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

export const sceneNumberingQuery = () =>
  queryOptions({
    queryKey: sceneNumberingKey,
    queryFn: async (): Promise<boolean> => (await getSceneNumbering(options())).data.enabled,
  })

/** Save the setting; the host answers with what it now holds. */
export function useUpdateSceneNumbering(): UseMutationResult<boolean, Error, boolean> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (enabled: boolean): Promise<boolean> =>
      (await updateSceneNumbering({ ...options(), body: { enabled } })).data.enabled,
    onSuccess: (saved) => {
      queryClient.setQueryData(sceneNumberingKey, saved)
    },
    retry: false,
  })
}
