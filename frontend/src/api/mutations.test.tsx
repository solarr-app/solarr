import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import {
  useAddRootFolder,
  useRemoveProvider,
  useRemoveQualityProfile,
  useRemoveRootFolder,
  useSaveProvider,
  useSaveQualityProfile,
  useSwitchMediaKind,
  useSwitchRequests,
} from './mutations'
import { sessionKey } from './queries'

afterEach(() => {
  vi.unstubAllGlobals()
})

function wrapper(queryClient: QueryClient) {
  return ({ children }: Readonly<{ children: ReactNode }>) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
}

function createClient() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
  return { invalidate, queryClient }
}

const invalidatedSession = (invalidate: ReturnType<typeof vi.spyOn>) =>
  invalidate.mock.calls.some(([arg]: readonly unknown[]) => {
    const queryKey = (arg as { queryKey?: readonly unknown[] } | undefined)?.queryKey
    return queryKey?.length === 1 && queryKey[0] === sessionKey[0]
  })

test('setup mutations invalidate sessionKey so setupComplete refreshes', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const { pathname } = new URL(request.url)
      if (pathname === '/api/v1/root-folders' && request.method === 'POST') {
        return Promise.resolve(Response.json({ id: 1, name: 'Movies', path: '/movies' }))
      }
      if (pathname.startsWith('/api/v1/root-folders/') && request.method === 'DELETE') {
        return Promise.resolve(new Response(null, { status: 204 }))
      }
      if (pathname.startsWith('/api/v1/quality-profiles')) {
        if (request.method === 'DELETE') return Promise.resolve(new Response(null, { status: 204 }))
        return Promise.resolve(
          Response.json({
            cutoff: null,
            cutoff_format_score: 0,
            domain: 'video',
            format_scores: {},
            groups: [['webdl-1080p']],
            id: 1,
            key: 'hd',
            language: null,
            min_format_score: 0,
            min_upgrade_format_score: 1,
            name: 'HD',
            upgrade_allowed: true,
          }),
        )
      }
      if (pathname.startsWith('/api/v1/indexers')) {
        if (request.method === 'DELETE') return Promise.resolve(new Response(null, { status: 204 }))
        return Promise.resolve(
          Response.json({
            config_schema_version: 1,
            configuration: {},
            enabled: true,
            id: 1,
            key: 'idx',
            name: 'Idx',
            plugin_id: 'torznab',
            secret_fields: [],
            state: 'ok',
            tag_ids: [],
          }),
        )
      }
      if (pathname.startsWith('/api/v1/media-kinds/')) {
        return Promise.resolve(
          Response.json({
            cover_aspect: 'square',
            default_library_views: {
              list: { facts: [] },
              poster: { facts: [], size: 'medium' },
              table: { columns: [] },
            },
            enabled: true,
            id: 'audiobook',
            optional: true,
            presentation_kind: 'audiobook',
            quality_domain: 'audio',
          }),
        )
      }
      return Promise.resolve(Response.json({ detail: 'unexpected' }, { status: 404 }))
    }),
  )

  const cases: readonly { name: string; run: (queryClient: QueryClient) => Promise<void> }[] = [
    {
      name: 'useSaveProvider',
      run: async (qc) => {
        const { result } = renderHook(() => useSaveProvider(), { wrapper: wrapper(qc) })
        await act(() =>
          result.current.mutateAsync({
            configSchemaVersion: 1,
            configuration: {},
            enabled: true,
            key: null,
            kind: 'indexer',
            name: 'Idx',
            pluginId: 'torznab',
            retainSecretFields: [],
          }),
        )
      },
    },
    {
      name: 'useRemoveProvider',
      run: async (qc) => {
        const { result } = renderHook(() => useRemoveProvider(), { wrapper: wrapper(qc) })
        await act(() => result.current.mutateAsync({ key: 'idx', kind: 'indexer' }))
      },
    },
    {
      name: 'useAddRootFolder',
      run: async (qc) => {
        const { result } = renderHook(() => useAddRootFolder(), { wrapper: wrapper(qc) })
        await act(() => result.current.mutateAsync({ name: 'Movies', path: '/movies' }))
      },
    },
    {
      name: 'useRemoveRootFolder',
      run: async (qc) => {
        const { result } = renderHook(() => useRemoveRootFolder(), { wrapper: wrapper(qc) })
        await act(() => result.current.mutateAsync('/movies'))
      },
    },
    {
      name: 'useSaveQualityProfile',
      run: async (qc) => {
        const { result } = renderHook(() => useSaveQualityProfile(), { wrapper: wrapper(qc) })
        await act(() =>
          result.current.mutateAsync({
            cutoff: null,
            cutoffFormatScore: 0,
            domain: 'video',
            existing: false,
            formatScores: {},
            groups: [['webdl-1080p']],
            key: '',
            language: null,
            minFormatScore: 0,
            minUpgradeFormatScore: 1,
            name: 'HD',
            upgradeAllowed: true,
          }),
        )
      },
    },
    {
      name: 'useRemoveQualityProfile',
      run: async (qc) => {
        const { result } = renderHook(() => useRemoveQualityProfile(), { wrapper: wrapper(qc) })
        await act(() => result.current.mutateAsync('hd'))
      },
    },
    {
      name: 'useSwitchMediaKind',
      run: async (qc) => {
        const { result } = renderHook(() => useSwitchMediaKind(), { wrapper: wrapper(qc) })
        await act(() => result.current.mutateAsync({ enabled: true, owner: 'audiobook' }))
      },
    },
  ]

  for (const testCase of cases) {
    const { invalidate, queryClient } = createClient()
    await testCase.run(queryClient)
    expect(invalidatedSession(invalidate), testCase.name).toBe(true)
  }
})

test('useSwitchRequests turning requests off preserves operator request and defaults caches', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => Promise.resolve(Response.json({ enabled: false }))),
  )
  const { invalidate, queryClient } = createClient()
  queryClient.setQueryData(['requests', 'all'], [{ id: 1 }])
  queryClient.setQueryData(['requests', 'mine'], [{ id: 2 }])
  queryClient.setQueryData(['requests', 'defaults'], [{ kind: 'movie' }])

  const { result } = renderHook(() => useSwitchRequests(), { wrapper: wrapper(queryClient) })
  await act(() => result.current.mutateAsync(false))

  expect(queryClient.getQueryData(['requests', 'all'])).toEqual([{ id: 1 }])
  expect(queryClient.getQueryData(['requests', 'mine'])).toEqual([{ id: 2 }])
  expect(queryClient.getQueryData(['requests', 'defaults'])).toEqual([{ kind: 'movie' }])
  expect(queryClient.getQueryData(['requests', 'enabled'])).toBe(false)
  expect(invalidatedSession(invalidate)).toBe(true)
})
