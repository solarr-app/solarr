/**
 * Extra file import (ADR-0069). Off, an import places only the video; on, it
 * also places the release's subtitle files with the saved extensions beside
 * it. Matching and naming live in the host; the browser only sets the values.
 */

import {
  queryOptions,
  useMutation,
  useQueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { getExtraFiles, updateExtraFiles } from './generated/sdk.gen'
import type { ExtraFilesResponse } from './generated/types.gen'
import { installHostErrors } from './host-error'

export type ExtraFiles = {
  extensions: string
  importExtraFiles: boolean
}

const extraFilesKey = ['settings', 'extra-files'] as const

function options() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

function toExtraFiles(settings: ExtraFilesResponse): ExtraFiles {
  return { extensions: settings.extensions, importExtraFiles: settings.import_extra_files }
}

export const extraFilesQuery = () =>
  queryOptions({
    queryKey: extraFilesKey,
    queryFn: async (): Promise<ExtraFiles> => toExtraFiles((await getExtraFiles(options())).data),
  })

/** Save both values; the host answers with what it now holds, normalized. */
export function useUpdateExtraFiles(): UseMutationResult<ExtraFiles, Error, ExtraFiles> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (settings: ExtraFiles): Promise<ExtraFiles> =>
      toExtraFiles(
        (
          await updateExtraFiles({
            ...options(),
            body: {
              extensions: settings.extensions,
              import_extra_files: settings.importExtraFiles,
            },
          })
        ).data,
      ),
    onSuccess: (settings) => {
      queryClient.setQueryData(extraFilesKey, settings)
    },
    retry: false,
  })
}
