/**
 * How release names number a series' episodes where they differ from TVDB
 * (ADR-0077, ADR-0080).
 *
 * A release named by an episode's scene numbers is matched to that episode,
 * and searches ask for them. The TV module validates the list; the browser
 * only states it.
 */

import {
  queryOptions,
  useMutation,
  useQueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { readSeriesSceneNumbers, updateSeriesSceneNumbers } from './generated/sdk.gen'
import type { SeriesSceneNumbersResponse } from './generated/types.gen'
import { installHostErrors } from './host-error'

export type SceneNumberSource = 'manual' | 'thexem'

/** One episode's scene numbering: a season with a number, an absolute number, or both. */
export type SceneNumber = {
  /** The episode's item key. */
  episode: string
  season: number | null
  number: number | null
  absolute: number | null
  source: SceneNumberSource
  unverified: boolean
}

export type SceneNumbersInput = {
  key: string
  sceneNumbers: readonly SceneNumber[]
}

// Nested under the target's key so manual Refresh and SSE TargetRefreshed
// prefix-invalidations on ['target', 'tv', key] reload scene numbering too.
const sceneNumbersKey = (key: string) => ['target', 'tv', key, 'scene-numbers'] as const

function options() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

function toSceneNumbers(response: SeriesSceneNumbersResponse): readonly SceneNumber[] {
  return response.scene_numbers.map((entry) => ({
    absolute: entry.absolute ?? null,
    episode: entry.episode,
    number: entry.number ?? null,
    season: entry.season ?? null,
    source: entry.source === 'thexem' ? 'thexem' : 'manual',
    unverified: entry.unverified === true,
  }))
}

export const sceneNumbersQuery = (key: string) =>
  queryOptions({
    queryKey: sceneNumbersKey(key),
    queryFn: async (): Promise<readonly SceneNumber[]> =>
      toSceneNumbers((await readSeriesSceneNumbers({ ...options(), path: { key } })).data),
  })

/** Replace the whole list; the host answers with what it now holds, in episode order. */
export function useSaveSceneNumbers(): UseMutationResult<
  readonly SceneNumber[],
  Error,
  SceneNumbersInput
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: SceneNumbersInput): Promise<readonly SceneNumber[]> =>
      toSceneNumbers(
        (
          await updateSeriesSceneNumbers({
            ...options(),
            body: {
              scene_numbers: input.sceneNumbers.map((entry) => ({
                absolute: entry.absolute,
                episode: entry.episode,
                number: entry.number,
                season: entry.season,
                source: entry.source,
              })),
            },
            path: { key: input.key },
          })
        ).data,
      ),
    onSuccess: (entries, input) => {
      queryClient.setQueryData(sceneNumbersKey(input.key), entries)
    },
    retry: false,
  })
}
