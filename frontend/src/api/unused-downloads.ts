/**
 * Finished downloads no library file uses (ADR-0071 Decision 6): the host asks
 * each download client for its own category and compares their files with the
 * library on disk, on every read. Removal is checked again by the host.
 */

import {
  queryOptions,
  useMutation,
  useQueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { listUnusedTransfers, removeUnusedTransfers } from './generated/sdk.gen'
import { installHostErrors } from './host-error'

export type UnusedDownload = {
  /** `client:handle`, unique across clients. */
  id: string
  client: string
  clientName: string
  handle: string
  name: string | null
  size: number | null
  ratio: number | null
  seedGoalMet: boolean | null
  acquisition: string | null
}

export type UnlistedClient = { client: string; clientName: string; reason: string }

export type UnusedDownloads = {
  downloads: readonly UnusedDownload[]
  unlisted: readonly UnlistedClient[]
}

export type DownloadRemoval = {
  id: string
  removed: boolean
  error: string | null
}

const unusedDownloadsKey = ['unused-downloads'] as const

function options() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

export const unusedDownloadsQuery = () =>
  queryOptions({
    queryKey: unusedDownloadsKey,
    queryFn: async ({ signal }): Promise<UnusedDownloads> => {
      const { data } = await listUnusedTransfers({ ...options(), signal })
      return {
        downloads: data.transfers.map((row) => ({
          acquisition: row.acquisition,
          client: row.client,
          clientName: row.client_name,
          handle: row.handle,
          id: `${row.client}:${row.handle}`,
          name: row.name,
          ratio: row.ratio,
          seedGoalMet: row.seed_goal_met,
          size: row.size,
        })),
        unlisted: data.unlisted.map((row) => ({
          client: row.client,
          clientName: row.client_name,
          reason: row.reason,
        })),
      }
    },
  })

/**
 * Remove the chosen downloads with their data, in one request. Not retried:
 * the data is gone once a removal held, and the host answers every one.
 */
export function useRemoveUnusedDownloads(): UseMutationResult<
  readonly DownloadRemoval[],
  Error,
  readonly UnusedDownload[]
> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (chosen: readonly UnusedDownload[]): Promise<readonly DownloadRemoval[]> => {
      const { data } = await removeUnusedTransfers({
        ...options(),
        body: { transfers: chosen.map((row) => ({ client: row.client, handle: row.handle })) },
      })
      return data.outcomes.map((outcome) => ({
        error: outcome.error,
        id: `${outcome.client}:${outcome.handle}`,
        removed: outcome.removed,
      }))
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: unusedDownloadsKey })
      // A removed download unbinds its imported entries.
      void queryClient.invalidateQueries({ queryKey: ['queue'] })
      void queryClient.invalidateQueries({ queryKey: ['history'] })
    },
    retry: false,
  })
}
