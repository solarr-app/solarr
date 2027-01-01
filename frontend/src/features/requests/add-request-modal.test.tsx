import { useQuery } from '@tanstack/react-query'
import { act, cleanup, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { remainingRequestsQuery } from '../../api/queries'
import type { RequestablePart, RequestableTitle } from '../../api/reads'
import { renderApp, sessionFor } from '../../test/render'
import { AddRequestModal } from './add-request-modal'
import { useTitleRequest } from './title-request'

const movie: RequestableTitle = {
  abridged: null,
  authors: [],
  certification: null,
  collectionPosition: null,
  collectionTitle: null,
  coverAspect: 'poster',
  digitalRelease: null,
  genres: ['Drama'],
  hasBackdrop: false,
  hasPoster: true,
  holding: null,
  kind: 'movie',
  namespace: 'tmdb',
  narrators: [],
  network: null,
  overview: 'A linguist works with the military.',
  parts: null,
  physicalRelease: null,
  publisher: null,
  rating: 8.1,
  ratingVotes: null,
  requestable: true,
  requests: [],
  runtimeMinutes: 116,
  status: null,
  studio: 'Paramount',
  theatricalRelease: null,
  title: 'Arrival',
  trailerId: null,
  value: '329865',
  year: 2016,
}

const season1: RequestablePart = {
  holding: null,
  key: 'season:1',
  kind: 'season',
  label: 'Season 1',
  number: 1,
}

const season2: RequestablePart = {
  holding: null,
  key: 'season:2',
  kind: 'season',
  label: 'Season 2',
  number: 2,
}

const series: RequestableTitle = {
  ...movie,
  kind: 'series',
  namespace: 'tvdb',
  parts: [season1, season2],
  title: 'Severance',
  value: '371980',
  year: 2022,
}

const mediaKinds = [
  {
    acquisition_enabled: true,
    cover_aspect: 'poster',
    default_library_views: { list_facts: [], poster_facts: [], table_columns: [] },
    enabled: true,
    id: 'movie',
    optional: false,
    presentation_kind: 'movie',
    quality_domain: 'video',
  },
  {
    acquisition_enabled: true,
    cover_aspect: 'poster',
    default_library_views: { list_facts: [], poster_facts: [], table_columns: [] },
    enabled: true,
    id: 'tv',
    optional: false,
    presentation_kind: 'series',
    quality_domain: 'video',
  },
  {
    acquisition_enabled: false,
    cover_aspect: 'square',
    default_library_views: { list_facts: [], poster_facts: [], table_columns: [] },
    enabled: true,
    id: 'audiobook',
    optional: true,
    presentation_kind: 'audiobook',
    quality_domain: 'audiobook',
  },
]

const rootFolders = [
  { name: 'Movies', path: '/media/movies' },
  { name: 'Archive', path: '/media/archive' },
  { name: 'Shows', path: '/media/shows' },
]

const qualityProfiles = [
  {
    cutoff: 'bluray-1080p',
    cutoff_format_score: 0,
    domain: 'video',
    format_scores: {},
    groups: [['bluray-1080p']],
    key: 'hd-1080p',
    language: 'english',
    min_format_score: 0,
    min_upgrade_format_score: 1,
    name: 'HD-1080p',
    upgrade_allowed: false,
  },
  {
    cutoff: 'bluray-2160p',
    cutoff_format_score: 0,
    domain: 'video',
    format_scores: {},
    groups: [['bluray-2160p']],
    key: 'uhd-4k',
    language: 'english',
    min_format_score: 0,
    min_upgrade_format_score: 1,
    name: 'Ultra-HD',
    upgrade_allowed: false,
  },
  {
    cutoff: 'flac',
    cutoff_format_score: 0,
    domain: 'audiobook',
    format_scores: {},
    groups: [['flac']],
    key: 'spoken',
    language: 'english',
    min_format_score: 0,
    min_upgrade_format_score: 1,
    name: 'Spoken Word',
    upgrade_allowed: false,
  },
]

const defaultRows = [
  {
    kind: 'movie',
    new_requester: { allowed: true, weekly_limit: 5 },
    profile_key: 'uhd-4k',
    root_folder_key: '/media/movies',
    set_up: true,
    variants: [],
  },
  {
    kind: 'series',
    new_requester: { allowed: true, weekly_limit: 5 },
    profile_key: 'hd-1080p',
    root_folder_key: '/media/shows',
    set_up: true,
    variants: [],
  },
]

function stubModalHost({
  folders = rootFolders,
  profiles = qualityProfiles,
  postResponse,
  resolve,
}: {
  folders?: readonly unknown[]
  profiles?: readonly unknown[]
  postResponse?: Response
  resolve?: (url: URL) => Response | Promise<Response>
} = {}) {
  const calls: { body?: unknown; method: string; path: string }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const url = new URL(request.url)
      let body: unknown
      if (request.method !== 'GET' && request.method !== 'HEAD') {
        try {
          body = await request.clone().json()
        } catch {
          body = undefined
        }
      }
      calls.push({ body, method: request.method, path: url.pathname + url.search })
      if (url.pathname === '/api/v1/requests/remaining') {
        return Response.json([
          { can_request: true, kind: 'movie', left: null, set_up: true, weekly_limit: null },
          { can_request: true, kind: 'series', left: null, set_up: true, weekly_limit: null },
        ])
      }
      if (url.pathname === '/api/v1/library/resolve') {
        if (resolve !== undefined) return resolve(url)
        return Response.json({
          addable: true,
          native: {
            namespace: url.searchParams.get('namespace'),
            value: url.searchParams.get('value'),
          },
          refused_parts: [],
          target: null,
          unavailable_reason: null,
        })
      }
      if (url.pathname === '/api/v1/requests/defaults') return Response.json(defaultRows)
      if (url.pathname === '/api/v1/root-folders') return Response.json(folders)
      if (url.pathname === '/api/v1/quality-profiles') return Response.json(profiles)
      if (url.pathname === '/api/v1/media-kinds') return Response.json(mediaKinds)
      if (url.pathname === '/api/v1/requests' && request.method === 'POST') {
        return (
          postResponse ??
          Response.json([
            {
              expected: null,
              files: 0,
              id: 77,
              items: 1,
              kind: 'movie',
              namespace: 'tmdb',
              part: null,
              part_label: null,
              requested_at: '2026-12-29T10:00:00Z',
              so_far: false,
              status: 'searching',
              title: 'Arrival',
              value: '329865',
              year: 2016,
            },
          ])
        )
      }
      return Response.json([], { status: 404 })
    }),
  )
  return { calls }
}

function Harness({
  initialOpen = true,
  parts = [],
  title = movie,
}: Readonly<{
  initialOpen?: boolean
  parts?: readonly RequestablePart[]
  title?: RequestableTitle
}>) {
  const [isOpen, setIsOpen] = useState(initialOpen)
  const remaining = useQuery(remainingRequestsQuery())
  const request = useTitleRequest(title, remaining.data)
  return (
    <>
      <button onClick={() => setIsOpen(true)} type="button">
        Trigger
      </button>
      <AddRequestModal
        isOpen={isOpen}
        onClose={() => setIsOpen(false)}
        parts={parts}
        request={request}
        title={title}
      />
    </>
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('Admin opens modal pre-filled with host defaults, filters profiles by domain, and submits movie overrides', async () => {
  const { calls } = stubModalHost()
  const user = userEvent.setup()
  renderApp(<Harness />, { session: sessionFor('admin') })

  const dialog = await screen.findByRole('dialog', { name: 'Add Arrival (2016)' })
  expect(await within(dialog).findByRole('button', { name: /Root folder/i })).toHaveTextContent(
    'Movies — /media/movies',
  )
  expect(within(dialog).getByRole('button', { name: /Quality profile/i })).toHaveTextContent(
    'Ultra-HD',
  )
  expect(within(dialog).getByRole('button', { name: /Minimum availability/i })).toHaveTextContent(
    'Released',
  )

  // Audio-only profile is filtered out for video titles.
  await user.click(within(dialog).getByRole('button', { name: /Quality profile/i }))
  expect(screen.getByRole('option', { name: 'HD-1080p' })).toBeInTheDocument()
  expect(screen.queryByRole('option', { name: 'Spoken Word' })).toBeNull()
  await user.click(screen.getByRole('option', { name: 'HD-1080p' }))

  await user.click(within(dialog).getByRole('button', { name: /Root folder/i }))
  await user.click(screen.getByRole('option', { name: 'Archive — /media/archive' }))

  await user.click(within(dialog).getByRole('button', { name: /Minimum availability/i }))
  await user.click(screen.getByRole('option', { name: 'In cinemas' }))

  await user.click(within(dialog).getByRole('button', { name: 'Add movie' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

  const posted = calls.find((call) => call.method === 'POST' && call.path === '/api/v1/requests')
  expect(posted?.body).toEqual({
    kind: 'movie',
    minimum_availability: 'in_cinemas',
    namespace: 'tmdb',
    parts: [],
    profile: 'hd-1080p',
    root_folder: '/media/archive',
    value: '329865',
  })
})

test('Editor opens series modal with selected season pills and submits numbering override', async () => {
  const { calls } = stubModalHost()
  const user = userEvent.setup()
  renderApp(<Harness parts={[season1, season2]} title={series} />, {
    session: sessionFor('editor'),
  })

  const dialog = await screen.findByRole('dialog', { name: 'Add Severance (2022)' })
  expect(await within(dialog).findByText('Season 1')).toBeInTheDocument()
  expect(within(dialog).getByText('Season 2')).toBeInTheDocument()
  expect(within(dialog).getByRole('button', { name: /Root folder/i })).toHaveTextContent(
    'Shows — /media/shows',
  )
  expect(within(dialog).getByRole('button', { name: /Quality profile/i })).toHaveTextContent(
    'HD-1080p',
  )
  expect(within(dialog).queryByRole('button', { name: /Minimum availability/i })).toBeNull()

  await user.click(within(dialog).getByRole('button', { name: /Numbering/i }))
  await user.click(screen.getByRole('option', { name: 'Anime' }))

  await user.click(within(dialog).getByRole('button', { name: 'Add 2 seasons' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

  const posted = calls.find((call) => call.method === 'POST' && call.path === '/api/v1/requests')
  expect(posted?.body).toEqual({
    kind: 'series',
    namespace: 'tvdb',
    numbering: 'anime',
    parts: ['season:1', 'season:2'],
    value: '371980',
  })
})

test('omits unchanged root_folder and profile defaults to preserve backend variant defaults', async () => {
  const { calls } = stubModalHost()
  const user = userEvent.setup()
  const view = renderApp(<Harness parts={[season1]} title={series} />, {
    session: sessionFor('admin'),
  })

  const dialog = await screen.findByRole('dialog', { name: 'Add Severance (2022)' })
  await user.click(await within(dialog).findByRole('button', { name: 'Add Season 1' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

  expect(
    calls.find((call) => call.method === 'POST' && call.path === '/api/v1/requests')?.body,
  ).toEqual({
    kind: 'series',
    namespace: 'tvdb',
    parts: ['season:1'],
    value: '371980',
  })
  view.unmount()

  const movieHost = stubModalHost()
  renderApp(<Harness />, { session: sessionFor('admin') })
  const movieDialog = await screen.findByRole('dialog', { name: 'Add Arrival (2016)' })
  await user.click(await within(movieDialog).findByRole('button', { name: 'Add movie' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

  expect(
    movieHost.calls.find((call) => call.method === 'POST' && call.path === '/api/v1/requests')
      ?.body,
  ).toEqual({
    kind: 'movie',
    minimum_availability: 'released',
    namespace: 'tmdb',
    parts: [],
    value: '329865',
  })
})

test('sends explicit fallback root_folder when default root folder is missing from folder list', async () => {
  const { calls } = stubModalHost({
    folders: [{ name: 'Archive', path: '/media/archive' }],
  })
  const user = userEvent.setup()
  renderApp(<Harness parts={[season1]} title={series} />, {
    session: sessionFor('admin'),
  })

  const dialog = await screen.findByRole('dialog', { name: 'Add Severance (2022)' })
  await user.click(await within(dialog).findByRole('button', { name: 'Add Season 1' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

  expect(
    calls.find((call) => call.method === 'POST' && call.path === '/api/v1/requests')?.body,
  ).toEqual({
    kind: 'series',
    namespace: 'tvdb',
    parts: ['season:1'],
    root_folder: '/media/archive',
    value: '371980',
  })
})

test('keeps modal open and shows refusal when submission fails', async () => {
  stubModalHost({
    postResponse: Response.json(
      { detail: { code: 'not_requestable', message: 'Denied.' } },
      { status: 409 },
    ),
  })
  const user = userEvent.setup()
  renderApp(<Harness />, { session: sessionFor('admin') })

  const dialog = await screen.findByRole('dialog', { name: 'Add Arrival (2016)' })
  await user.click(await within(dialog).findByRole('button', { name: 'Add movie' }))
  expect(await within(dialog).findByText('Not requested')).toBeInTheDocument()
  expect(screen.getByRole('dialog')).toBeInTheDocument()
})

test('does not fetch defaults, folders, profiles, or kinds when closed, or for Requesters and Viewers', async () => {
  const { calls } = stubModalHost()

  const closed = renderApp(<Harness initialOpen={false} />, { session: sessionFor('admin') })
  await waitFor(() =>
    expect(calls.some((call) => call.path === '/api/v1/requests/remaining')).toBe(true),
  )
  expect(
    calls.some((call) =>
      [
        '/api/v1/requests/defaults',
        '/api/v1/root-folders',
        '/api/v1/quality-profiles',
        '/api/v1/media-kinds',
      ].includes(call.path),
    ),
  ).toBe(false)
  closed.unmount()

  calls.length = 0
  const requester = renderApp(<Harness initialOpen />, { session: sessionFor('requester') })
  await waitFor(() =>
    expect(calls.some((call) => call.path === '/api/v1/requests/remaining')).toBe(true),
  )
  expect(
    calls.some((call) =>
      [
        '/api/v1/library/resolve',
        '/api/v1/requests/defaults',
        '/api/v1/root-folders',
        '/api/v1/quality-profiles',
        '/api/v1/media-kinds',
      ].some((prefix) => call.path.startsWith(prefix)),
    ),
  ).toBe(false)
  requester.unmount()

  calls.length = 0
  renderApp(<Harness initialOpen />, { session: sessionFor('viewer') })
  await waitFor(() =>
    expect(calls.some((call) => call.path.startsWith('/api/v1/library/resolve'))).toBe(true),
  )
  expect(
    calls.some((call) =>
      [
        '/api/v1/requests/defaults',
        '/api/v1/root-folders',
        '/api/v1/quality-profiles',
        '/api/v1/media-kinds',
      ].includes(call.path),
    ),
  ).toBe(false)
})

test('shows unconfigured empty state when no root folders exist, with settings link only for Admins', async () => {
  stubModalHost({ folders: [] })
  const adminView = renderApp(<Harness />, { session: sessionFor('admin') })
  const adminDialog = await screen.findByRole('dialog', { name: 'Add Arrival (2016)' })
  expect(await within(adminDialog).findByRole('link', { name: /root folder/i })).toHaveAttribute(
    'href',
    '/settings/media-management',
  )
  adminView.unmount()
  cleanup()

  stubModalHost({ folders: [] })
  renderApp(<Harness />, { session: sessionFor('editor') })
  const editorDialog = await screen.findByRole('dialog', { name: 'Add Arrival (2016)' })
  expect(
    await within(editorDialog).findByText('A root folder to file it in is needed first.'),
  ).toBeInTheDocument()
  expect(within(editorDialog).queryByRole('link', { name: /root folder/i })).toBeNull()
})

test('disables submit and shows status when resolve transitions to 503 error or non-addable while modal is open', async () => {
  const { createQueryClient } = await import('../../api/query-client')
  const queryClient = createQueryClient()
  let mode: 'ok' | 'error' | 'removing' = 'ok'
  const { calls } = stubModalHost({
    resolve: (url) =>
      mode === 'error'
        ? Response.json({ detail: { code: 'source_unavailable' } }, { status: 503 })
        : mode === 'removing'
          ? Response.json({
              addable: false,
              native: {
                namespace: url.searchParams.get('namespace'),
                value: url.searchParams.get('value'),
              },
              refused_parts: [],
              target: 'movie/arrival',
              unavailable_reason: 'removing',
            })
          : Response.json({
              addable: true,
              native: {
                namespace: url.searchParams.get('namespace'),
                value: url.searchParams.get('value'),
              },
              refused_parts: [],
              target: null,
              unavailable_reason: null,
            }),
  })
  const user = userEvent.setup()
  renderApp(<Harness />, { queryClient, session: sessionFor('admin') })

  const dialog = await screen.findByRole('dialog', { name: 'Add Arrival (2016)' })
  const submit = await within(dialog).findByRole('button', { name: 'Add movie' })
  await waitFor(() => expect(submit).toBeEnabled())

  mode = 'error'
  await act(async () => {
    await queryClient.invalidateQueries({ queryKey: ['library-resolve'] })
  })
  expect(
    await within(dialog).findByText(
      'The metadata source is unavailable right now. Try again later.',
    ),
  ).toBeInTheDocument()
  expect(within(dialog).getByRole('button', { name: 'Add movie' })).toBeDisabled()

  mode = 'removing'
  await user.click(within(dialog).getByRole('button', { name: 'Try again' }))
  expect(await within(dialog).findByText('Being removed from your library.')).toBeInTheDocument()
  expect(within(dialog).getByRole('button', { name: 'Add movie' })).toBeDisabled()

  expect(calls.some((call) => call.method === 'POST' && call.path === '/api/v1/requests')).toBe(
    false,
  )
})
