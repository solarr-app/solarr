/**
 * Naming settings (ADR-0050): one read, a side-effect-free preview, and a save.
 *
 * Kept beside the other reads and writes rather than inside them because the
 * three operations only ever serve the naming page, and the preview is a POST
 * that writes nothing — it is a mutation in transport terms only, so it must
 * not invalidate anything.
 */

import {
  useMutation,
  useQueryClient,
  queryOptions,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { installHostErrors } from './host-error'
import { previewNaming, readNaming, updateNaming } from './generated/sdk.gen'
import type { NamingPreviewResponse, NamingSchemeResponse } from './generated/types.gen'

export type NamingScheme = NamingSchemeResponse
export type NamingPreview = NamingPreviewResponse

const namingKey = ['naming'] as const

function requestOptions() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

export const namingQuery = () =>
  queryOptions({
    queryKey: namingKey,
    queryFn: async (): Promise<readonly NamingScheme[]> =>
      (await readNaming(requestOptions())).data.schemes,
    staleTime: 30_000,
  })

export type NamingInput = { owner: string; values: Readonly<Record<string, string>> }

export function usePreviewNaming(): UseMutationResult<NamingPreview, Error, NamingInput> {
  return useMutation({
    mutationFn: async (input) =>
      (
        await previewNaming({
          ...requestOptions(),
          body: { values: { ...input.values } },
          path: { owner: input.owner },
        })
      ).data,
  })
}

export function useSaveNaming(): UseMutationResult<NamingScheme, Error, NamingInput> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input) =>
      (
        await updateNaming({
          ...requestOptions(),
          body: { values: { ...input.values } },
          path: { owner: input.owner },
        })
      ).data,
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: namingKey }),
  })
}
