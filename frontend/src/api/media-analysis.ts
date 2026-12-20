/**
 * File analysis (ADR-0070). The host reads each managed file with ffprobe and
 * keeps what it found; the browser turns the reading on or off and shows what
 * was found, per item, on the title page.
 */

import {
  queryOptions,
  useMutation,
  useQueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { getMediaAnalysis, readTargetMedia, updateMediaAnalysis } from './generated/sdk.gen'
import type { ItemMediaResponse, MediaFactsResponse } from './generated/types.gen'
import { installHostErrors } from './host-error'

export type MediaAnalysis = {
  enabled: boolean
  /** The ffprobe the host runs; null when none was found. */
  ffprobe: string | null
}

export type MediaFacts = MediaFactsResponse

export type ItemMedia = {
  error: string | null
  item: string
  path: string
  media: MediaFacts | null
  /** Only `pending` can change without the file changing (ADR-0070). */
  state: ItemMediaResponse['state']
}

const mediaAnalysisKey = ['settings', 'media-analysis'] as const

function options() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

export const mediaAnalysisQuery = () =>
  queryOptions({
    queryKey: mediaAnalysisKey,
    queryFn: async (): Promise<MediaAnalysis> => (await getMediaAnalysis(options())).data,
  })

export function useUpdateMediaAnalysis(): UseMutationResult<MediaAnalysis, Error, boolean> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (enabled: boolean): Promise<MediaAnalysis> =>
      (await updateMediaAnalysis({ ...options(), body: { enabled } })).data,
    onSuccess: (saved) => {
      queryClient.setQueryData(mediaAnalysisKey, saved)
    },
    retry: false,
  })
}

function toItemMedia(row: ItemMediaResponse): ItemMedia {
  return { error: row.error, item: row.item, path: row.path, media: row.media, state: row.state }
}

/**
 * One title's files and their readings, by item. Under the target's own key,
 * so whatever refreshes the title refreshes this too.
 */
/**
 * How long to wait before asking again about files still pending, by how many
 * answers have come so far: soon after an import, then less often, then not
 * at all. A file can stay pending for hours behind a large library's first
 * pass, and an open page must not ask every two seconds for all of that.
 */
const PENDING_BACKOFF_MS = [2_000, 2_000, 5_000, 5_000, 15_000, 15_000] as const
const PENDING_STEADY_MS = 30_000
/** About fifteen minutes of asking; reopening the page asks again. */
const PENDING_ANSWERS = 32

export function pendingMediaInterval(
  readings: ReadonlyMap<string, ItemMedia> | undefined,
  answers: number,
): number | false {
  if (readings === undefined || answers >= PENDING_ANSWERS) return false
  if (![...readings.values()].some((reading) => reading.state === 'pending')) return false
  return PENDING_BACKOFF_MS[answers] ?? PENDING_STEADY_MS
}

export const targetMediaQuery = (owner: string, key: string) =>
  queryOptions({
    queryKey: ['target', owner, key, 'media'] as const,
    queryFn: async (): Promise<ReadonlyMap<string, ItemMedia>> => {
      const rows = (await readTargetMedia({ ...options(), path: { key, owner } })).data
      return new Map(rows.map((row) => [row.item, toItemMedia(row)]))
    },
  })
