import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import {
  useAddRootFolder,
  useAddTarget,
  useRemoveProvider,
  useRemoveQualityProfile,
  useRemoveRequest,
  useRemoveRootFolder,
  useRequestTitle,
  useSaveProvider,
  useSaveQualityProfile,
  useStartSearchOperations,
  useSwitchMediaKind,
  useSwitchRequests,
} from './mutations'
import {
  libraryResolveBatchKey,
  libraryResolveBatchQuery,
  libraryResolveKey,
  libraryResolveQuery,
  sessionKey,
} from './queries'
import { refreshAfterRemoval, useStartRemoval } from './removals'
import { trackedRequestsQuery } from './request-jobs'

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

const invalidatedKey = (invalidate: ReturnType<typeof vi.spyOn>, expected: readonly unknown[]) =>
  invalidate.mock.calls.some(([arg]: readonly unknown[]) => {
    const queryKey = (arg as { queryKey?: readonly unknown[] } | undefined)?.queryKey
    return JSON.stringify(queryKey) === JSON.stringify(expected)
  })

test('library resolve queries use canonical keys and disable empty batch lookups', () => {
  expect(libraryResolveKey).toEqual(['library-resolve'])
  expect(libraryResolveBatchKey).toEqual(['library-resolve', 'batch'])
  expect(libraryResolveQuery('movie', 'tmdb', '78').queryKey).toEqual([
    'library-resolve',
    'single',
    'movie',
    'tmdb',
    '78',
  ])
  const first = libraryResolveBatchQuery([
    { kind: 'series', namespace: 'tvdb', value: '81189' },
    { kind: 'movie', namespace: 'tmdb', value: '78' },
  ])
  const reordered = libraryResolveBatchQuery([
    { kind: 'movie', namespace: 'tmdb', value: '78' },
    { kind: 'series', namespace: 'tvdb', value: '81189' },
    { kind: 'movie', namespace: 'tmdb', value: '78' },
  ])
  expect(first.queryKey).toEqual(reordered.queryKey)
  expect(first.enabled).toBe(true)
  expect(libraryResolveBatchQuery([]).enabled).toBe(false)
  expect(trackedRequestsQuery().enabled).toBe(false)
})

test('intake, search, request, and removal mutations invalidate libraryResolveKey', async () => {
  const sentBodies: { method: string; pathname: string; body: unknown }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const { pathname } = new URL(request.url)
      const text =
        request.method === 'GET' || request.method === 'DELETE' ? '' : await request.text()
      sentBodies.push({
        body: text.length === 0 ? null : JSON.parse(text),
        method: request.method,
        pathname,
      })
      if (pathname === '/api/v1/library' && request.method === 'POST') {
        return Response.json({
          created: true,
          key: 'blade-runner',
          kind: 'movie',
          owner: 'movie',
          target: 'movie/blade-runner',
        })
      }
      if (pathname === '/api/v1/search-operations' && request.method === 'POST') {
        return Response.json({
          acquisition: null,
          cancel_requested: false,
          category: '',
          created: '2027-01-01T00:00:00Z',
          deadline: '2027-01-01T00:05:00Z',
          ended: null,
          id: 'op-1',
          item_summary: '',
          items: ['default'],
          key: 'blade-runner',
          late_acquisition: null,
          message: '',
          outcome: null,
          owner: 'movie',
          phase: 'queued',
          reused: false,
          started: null,
          state: 'queued',
          target: 'movie/blade-runner',
          title: 'Blade Runner',
        })
      }
      if (pathname === '/api/v1/requests' && request.method === 'POST') {
        return Response.json([
          {
            cover_aspect: 'poster',
            expected: null,
            files: 0,
            has_poster: true,
            id: 42,
            items: 1,
            kind: 'movie',
            namespace: 'tmdb',
            overview: '',
            part: null,
            part_label: null,
            progress: null,
            requested_at: '2027-01-01T00:00:00Z',
            so_far: false,
            status: 'searching',
            title: 'Blade Runner',
            value: '78',
            year: 1982,
          },
        ])
      }
      if (pathname === '/api/v1/requests/42' && request.method === 'DELETE') {
        return new Response(null, { status: 204 })
      }
      if (pathname === '/api/v1/library-removals' && request.method === 'POST') {
        return Response.json(
          {
            created: '2027-01-01T00:00:00Z',
            failed: 0,
            id: 'rem-1',
            removed: 0,
            state: 'running',
            titles: [
              {
                error: null,
                failed_files: [],
                files_done: 0,
                files_total: 0,
                key: 'blade-runner',
                owner: 'movie',
                state: 'pending',
                target: 'movie/blade-runner',
                title: 'Blade Runner',
              },
            ],
            total: 1,
          },
          { status: 202 },
        )
      }
      return Response.json({ detail: 'unexpected' }, { status: 404 })
    }),
  )

  const cases: readonly { name: string; run: (qc: QueryClient) => Promise<void> }[] = [
    {
      name: 'useAddTarget',
      run: async (qc) => {
        const { result } = renderHook(() => useAddTarget(), { wrapper: wrapper(qc) })
        await act(() =>
          result.current.mutateAsync({
            candidate: {
              abridged: null,
              authors: [],
              held: null,
              id: '78',
              kind: 'movie',
              namespace: 'tmdb',
              narrators: [],
              originalTitle: 'Blade Runner',
              overview: '',
              poster: true,
              title: 'Blade Runner',
              year: 1982,
            },
            monitored: true,
            profile: 'hd',
            rootFolder: '/movies',
          }),
        )
      },
    },
    {
      name: 'useStartSearchOperations',
      run: async (qc) => {
        const { result } = renderHook(() => useStartSearchOperations(), { wrapper: wrapper(qc) })
        await act(() =>
          result.current.mutateAsync({
            key: 'blade-runner',
            owner: 'movie',
            parts: [['default']],
          }),
        )
      },
    },
    {
      name: 'useRequestTitle',
      run: async (qc) => {
        const { result } = renderHook(() => useRequestTitle(), { wrapper: wrapper(qc) })
        await act(() =>
          result.current.mutateAsync({
            kind: 'movie',
            minimumAvailability: 'released',
            namespace: 'tmdb',
            numbering: 'standard',
            parts: [],
            profile: 'uhd',
            rootFolder: '/movies-4k',
            value: '78',
          }),
        )
        const requestPost = sentBodies.find(
          (entry) => entry.method === 'POST' && entry.pathname === '/api/v1/requests',
        )
        expect(requestPost?.body).toEqual({
          kind: 'movie',
          minimum_availability: 'released',
          namespace: 'tmdb',
          numbering: 'standard',
          parts: [],
          profile: 'uhd',
          root_folder: '/movies-4k',
          value: '78',
        })
      },
    },
    {
      name: 'useRemoveRequest',
      run: async (qc) => {
        const { result } = renderHook(() => useRemoveRequest(), { wrapper: wrapper(qc) })
        await act(() => result.current.mutateAsync(42))
      },
    },
    {
      name: 'useStartRemoval',
      run: async (qc) => {
        const { result } = renderHook(() => useStartRemoval(), { wrapper: wrapper(qc) })
        await act(() =>
          result.current.mutateAsync({ deleteFiles: false, targets: ['movie/blade-runner'] }),
        )
      },
    },
    {
      name: 'refreshAfterRemoval',
      run: (qc) => {
        refreshAfterRemoval(qc, {
          created: '2027-01-01T00:00:00Z',
          failed: 0,
          id: 'rem-1',
          removed: 1,
          running: false,
          titles: [
            {
              error: null,
              failedFiles: [],
              filesDone: 0,
              filesTotal: 0,
              key: 'blade-runner',
              owner: 'movie',
              state: 'removed',
              target: 'movie/blade-runner',
              title: 'Blade Runner',
            },
          ],
        })
        return Promise.resolve()
      },
    },
  ]

  for (const testCase of cases) {
    const { invalidate, queryClient } = createClient()
    await testCase.run(queryClient)
    expect(invalidatedKey(invalidate, libraryResolveKey), testCase.name).toBe(true)
  }
})
