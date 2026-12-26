/**
 * How much of a season pack must be new or better for an automatic grab
 * (ADR-0085). The host counts the episodes; the browser only sets the rule.
 */

import {
  queryOptions,
  useMutation,
  useQueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { getSeasonPacks, updateSeasonPacks } from './generated/sdk.gen'
import type { SeasonPacksResponse } from './generated/types.gen'
import { installHostErrors } from './host-error'

/** The bounds the host enforces on the threshold; it answers 422 outside them. */
export const SEASON_PACK_THRESHOLD = { max: 100, min: 1 } as const

export type SeasonPacks = SeasonPacksResponse

const seasonPacksKey = ['settings', 'season-packs'] as const

function options() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

export const seasonPacksQuery = () =>
  queryOptions({
    queryKey: seasonPacksKey,
    queryFn: async (): Promise<SeasonPacks> => (await getSeasonPacks(options())).data,
  })

/** Save both values; the host answers with what it now holds. */
export function useUpdateSeasonPacks(): UseMutationResult<SeasonPacks, Error, SeasonPacks> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (settings: SeasonPacks): Promise<SeasonPacks> =>
      (await updateSeasonPacks({ ...options(), body: settings })).data,
    onSuccess: (settings) => {
      queryClient.setQueryData(seasonPacksKey, settings)
    },
    retry: false,
  })
}
