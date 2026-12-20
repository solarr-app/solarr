/**
 * The host's API key (ADR-0066): what Prowlarr, Seerr and other apps use to
 * reach this host. Only an administrator reads it, and the browser never
 * signs in with it.
 */

import {
  queryOptions,
  useMutation,
  useQueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { getApiKey, regenerateApiKey } from './generated/sdk.gen'
import type { ApiKeyResponse } from './generated/types.gen'
import { installHostErrors } from './host-error'

export type ApiKey = {
  value: string
  /** `environment` when `SOLARR_API_KEY` sets it: it changes only where the host starts. */
  source: ApiKeyResponse['source']
}

const apiKeyKey = ['settings', 'api-key'] as const

function options() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

function toApiKey(body: ApiKeyResponse): ApiKey {
  return { source: body.source, value: body.api_key }
}

export const apiKeyQuery = () =>
  queryOptions({
    queryKey: apiKeyKey,
    queryFn: async (): Promise<ApiKey> => toApiKey((await getApiKey(options())).data),
    // A credential: kept no longer than the page that shows it.
    gcTime: 0,
    staleTime: 0,
  })

/** Replace the key; the host answers with the new one, already in force. */
export function useRegenerateApiKey(): UseMutationResult<ApiKey, Error, void> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (): Promise<ApiKey> => toApiKey((await regenerateApiKey(options())).data),
    onSuccess: (key) => {
      queryClient.setQueryData(apiKeyKey, key)
    },
    retry: false,
  })
}
