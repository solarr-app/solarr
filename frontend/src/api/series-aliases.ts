/**
 * A series' alternative titles, each optionally tied to one of its seasons.
 *
 * A release naming a later season by that season's own title (an anime's
 * second arc) reaches the season through a season-scoped title. The TV
 * module validates the list; the browser only states it.
 */

import {
  queryOptions,
  useMutation,
  useQueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { readSeriesAliases, updateSeriesAliases } from './generated/sdk.gen'
import type { SeriesAliasesResponse } from './generated/types.gen'
import { installHostErrors } from './host-error'

export type SeriesAlias = {
  title: string
  /** The season a release under this title belongs to; null for every season. */
  season: number | null
  /** The season its releases number that one as; null when they use it as is. */
  sceneSeason: number | null
}

/** Another series that binds the same title; its year tells same-titled series apart. */
export type SeriesTitleHolder = { key: string; title: string; year: number | null }

/** An alias as the host holds it. */
export type HeldSeriesAlias = SeriesAlias & {
  /**
   * Other series binding this season-scoped title; while any does, a season
   * pack named only by the title is matched to none of them.
   */
  sharedWith: readonly SeriesTitleHolder[]
}

/**
 * A series' alternative titles as the host holds them, with the titles a
 * person removed, which a refresh does not add back from the provider. A title
 * that stood for several seasons is listed once for each.
 * Listing one again restores it.
 */
export type HeldSeriesAliases = {
  aliases: readonly HeldSeriesAlias[]
  removed: readonly SeriesAlias[]
}

export type SeriesAliasesInput = {
  key: string
  aliases: readonly SeriesAlias[]
}

const seriesAliasesKey = (key: string) => ['series-aliases', key] as const

function options() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

function toAliases(response: SeriesAliasesResponse): HeldSeriesAliases {
  return {
    aliases: response.aliases.map((alias) => ({
      sceneSeason: alias.scene_season,
      season: alias.season,
      sharedWith: alias.shared_with.map((holder) => ({
        key: holder.key,
        title: holder.title,
        year: holder.year ?? null,
      })),
      title: alias.title,
    })),
    removed: response.removed.map((alias) => ({
      sceneSeason: alias.scene_season,
      season: alias.season,
      title: alias.title,
    })),
  }
}

export const seriesAliasesQuery = (key: string) =>
  queryOptions({
    queryKey: seriesAliasesKey(key),
    queryFn: async (): Promise<HeldSeriesAliases> =>
      toAliases((await readSeriesAliases({ ...options(), path: { key } })).data),
  })

/** Replace the whole list; the host answers with what it now holds. */
export function useSaveSeriesAliases(): UseMutationResult<
  HeldSeriesAliases,
  Error,
  SeriesAliasesInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: SeriesAliasesInput): Promise<HeldSeriesAliases> =>
      toAliases(
        (
          await updateSeriesAliases({
            ...options(),
            body: {
              aliases: input.aliases.map((alias) => ({
                scene_season: alias.sceneSeason,
                season: alias.season,
                title: alias.title,
              })),
            },
            path: { key: input.key },
          })
        ).data,
      ),
    onSuccess: (aliases, input) => {
      queryClient.setQueryData(seriesAliasesKey(input.key), aliases)
    },
    retry: false,
  })
}
