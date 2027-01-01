import { RouterProvider } from '@tanstack/react-router'
import { hydrate } from '@tanstack/react-router/ssr/client'
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { Permission, Role } from '../api/queries'
import { wideLayoutQuery } from '../design/use-media-query'
import { getRouter } from '../router'
import { setMedia } from '../test/media'

type Account = {
  id: number
  role: Role
  permissions: readonly Permission[]
  showsRequests?: boolean
  requestsEnabled?: boolean
}

const requester: Account = { id: 4, permissions: ['requests.own'], role: 'requester' }
const viewer: Account = { id: 3, permissions: ['library.read', 'discover.browse'], role: 'viewer' }
const editor: Account = {
  id: 2,
  permissions: ['library.manage', 'library.read', 'discover.browse'],
  role: 'editor',
}
const admin: Account = {
  id: 1,
  permissions: [
    'library.manage',
    'library.read',
    'discover.browse',
    'requests.view',
    'settings.manage',
    'users.manage',
  ],
  role: 'admin',
  showsRequests: true,
}

function sessionBody({
  id,
  permissions,
  requestsEnabled = true,
  role,
  showsRequests = false,
}: Account) {
  return {
    authenticated: true,
    permissions,
    preferences: {
      library: {
        default_layout: null,
        views: {
          list: { facts: null },
          poster: { facts: null, size: null },
          table: { columns: null },
        },
      },
      notices: { muted: [] },
      shell: { start_page: 'queue' },
      version: 2,
    },
    principal: 'user',
    requests_enabled: requestsEnabled,
    setup_complete: true,
    setup_required: false,
    shows_requests: showsRequests,
    user: { id, role, username: `account-${id}` },
  }
}

function sampleTitle(
  kind: string,
  namespace: string,
  value: string,
  title: string,
  year: number | null = 2021,
) {
  return {
    abridged: null,
    authors: [],
    certification: null,
    collection_position: null,
    collection_title: null,
    cover_aspect: 'poster',
    digital_release: null,
    genres: [],
    has_backdrop: false,
    has_poster: false,
    holding: null,
    kind,
    namespace,
    narrators: [],
    network: null,
    original_title: title,
    overview: `${title} overview.`,
    parts: null,
    physical_release: null,
    publisher: null,
    rating: null,
    rating_votes: null,
    requestable: true,
    requests: [],
    runtime_minutes: 120,
    status: null,
    studio: null,
    theatrical_release: null,
    title,
    trailer_id: null,
    value,
    year,
  }
}

function stubHost(account: Account, answer: (url: URL) => Response = () => Response.json([])) {
  const asked: string[] = []
  const state = { account, answer, asked }
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const url = new URL(request.url)
      asked.push(`${url.pathname}${url.search}`)
      if (url.pathname === '/api/v1/session') {
        return Promise.resolve(Response.json(sessionBody(state.account)))
      }
      return Promise.resolve(state.answer(url))
    }),
  )
  return state
}

function open(path: string) {
  window.history.replaceState({}, '', path)
  const router = getRouter()
  render(<RouterProvider router={router} />)
  return router
}

async function openHydrated(path: string) {
  window.history.replaceState({}, '', path)
  const router = getRouter()
  const [root] = router.matchRoutes('/')
  if (root === undefined) throw new Error('no root match')
  Object.assign(window, {
    $_TSR: {
      buffer: [],
      h: () => undefined,
      router: {
        manifest: { routes: {} },
        matches: [{ i: root.id.replaceAll('/', '#'), s: 'success', ssr: true, u: Date.now() }],
      },
    },
  })
  await act(() => hydrate(router))
  render(<RouterProvider router={router} />)
  return router
}

const notFound = () => screen.findByRole('heading', { level: 1, name: 'Not found' })

afterEach(() => {
  vi.unstubAllGlobals()
  window.history.replaceState({}, '', '/')
  delete (window as { $_TSR?: unknown }).$_TSR
})

const listedRows = [
  {
    cover_aspect: 'poster',
    expected: null,
    files: 0,
    has_poster: false,
    id: 10,
    items: 1,
    key: 'dune',
    kind: 'movie',
    namespace: 'tmdb',
    overview: 'Arrakis.',
    owner: 'movie',
    part: null,
    part_label: null,
    requested_at: '2026-12-27T10:00:00Z',
    so_far: false,
    status: 'searching',
    title: 'Dune',
    username: 'mia',
    value: '438631',
    year: 2021,
  },
  {
    cover_aspect: 'poster',
    expected: null,
    files: 1,
    has_poster: false,
    id: 11,
    items: 10,
    key: 'severance',
    kind: 'series',
    namespace: 'tvdb',
    overview: 'Lumon.',
    owner: 'tv',
    part: 'season:1',
    part_label: 'Season 1',
    requested_at: '2026-12-26T10:00:00Z',
    so_far: false,
    status: 'downloading',
    title: 'Severance',
    username: 'sam',
    value: '371980',
    year: 2022,
  },
]

test('/requests?media=movie&status=active stays on /requests, survives reload, clears filters, and supports Back', async () => {
  setMedia({ [wideLayoutQuery]: true })
  stubHost(admin, (url) => {
    if (url.pathname === '/api/v1/requests') return Response.json(listedRows)
    return Response.json([])
  })
  const user = userEvent.setup()
  const router = open('/requests?media=movie&status=active')

  const list = await screen.findByTestId('all-requests-list')
  expect(within(list).getAllByRole('listitem')).toHaveLength(1)
  expect(within(list).getByRole('link', { name: 'Dune (2021)' })).toBeInTheDocument()
  expect(router.state.location.pathname).toBe('/requests')
  expect(router.state.location.searchStr).toBe('?media=movie&status=active')

  // Reloading preserves the URL-backed list filter without redirecting to /discover.
  cleanup()
  const reloaded = open('/requests?media=movie&status=active')
  expect(
    within(await screen.findByTestId('all-requests-list')).getByRole('link', {
      name: 'Dune (2021)',
    }),
  ).toBeInTheDocument()
  expect(reloaded.state.location.pathname).toBe('/requests')
  expect(reloaded.state.location.searchStr).toBe('?media=movie&status=active')

  // Status filter updates URL; Back restores the previous filter; Clear filters resets to /requests.
  await user.click(screen.getByRole('radio', { name: 'Available' }))
  await waitFor(() => {
    expect(reloaded.state.location.pathname).toBe('/requests')
    expect(reloaded.state.location.searchStr).toBe('?media=movie&status=available')
  })
  act(() => {
    reloaded.history.back()
  })
  await waitFor(() => {
    expect(reloaded.state.location.pathname).toBe('/requests')
    expect(reloaded.state.location.searchStr).toBe('?media=movie&status=active')
  })
  await user.click(screen.getByRole('radio', { name: 'Available' }))
  await user.click(await screen.findByRole('button', { name: 'Clear filters' }))
  await waitFor(() => {
    expect(reloaded.state.location.pathname).toBe('/requests')
    expect(reloaded.state.location.searchStr).toBe('')
  })
})

test('/requests?tab=requests&kind=movie&query=dune normalizes to /requests with replace', async () => {
  stubHost(admin, (url) =>
    url.pathname === '/api/v1/requests' ? Response.json(listedRows) : Response.json([]),
  )
  const router = open('/requests?tab=requests&kind=movie&query=dune')
  await screen.findByTestId('all-requests-list')
  await waitFor(() => {
    expect(router.state.location.pathname).toBe('/requests')
    expect(router.state.location.searchStr).toBe('')
  })
})

test.each([
  ['/requests?tab=discover&kind=series', '/discover', '?kind=series'],
  [
    '/requests?kind=movie&query=dune&feed=popular&hideAvailable=true',
    '/discover',
    '?feed=popular&hideAvailable=true&kind=movie&query=dune',
  ],
  ['/requests?kind=movie&query=dune', '/discover', '?kind=movie&query=dune'],
])('%s redirects with replace to %s%s for viewers (client & hydrated)', async (from, to, qs) => {
  stubHost(viewer, (url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([
        {
          can_request: false,
          cover_aspect: 'poster',
          kind: 'movie',
          left: null,
          set_up: true,
          weekly_limit: null,
        },
        {
          can_request: false,
          cover_aspect: 'poster',
          kind: 'series',
          left: null,
          set_up: true,
          weekly_limit: null,
        },
      ])
    }
    if (url.pathname === '/api/v1/requests/discover') {
      return Response.json({
        has_more: false,
        items: [],
        unavailable_kinds: [],
        unsupported_kinds: [],
      })
    }
    return Response.json([])
  })

  const firstRouter = open('/')
  await waitFor(() => expect(firstRouter.state.location.pathname).toBe('/queue'))
  await act(() => firstRouter.navigate({ href: from }))
  await waitFor(() => {
    expect(firstRouter.state.location.pathname).toBe(to)
    expect(firstRouter.state.location.searchStr).toBe(qs)
  })

  // Hydrated pasted link redirects identically.
  cleanup()
  const hydratedRouter = await openHydrated(from)
  await waitFor(() => {
    expect(hydratedRouter.state.location.pathname).toBe(to)
    expect(hydratedRouter.state.location.searchStr).toBe(qs)
  })
})

test.each([
  '/requests',
  '/requests?tab=requests',
  '/requests?status=active',
  '/requests?media=movie',
])('viewer receives 404 on %s', async (path) => {
  const state = stubHost(viewer)
  open(path)
  await notFound()
  expect(state.asked.filter((p) => p.startsWith('/api/v1/requests'))).toEqual([])
})

test('editor can open /discover and /requests even when requestsEnabled is false', async () => {
  stubHost({ ...editor, requestsEnabled: false }, (url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return Response.json([
        {
          can_request: true,
          cover_aspect: 'poster',
          kind: 'movie',
          left: null,
          set_up: true,
          weekly_limit: null,
        },
      ])
    }
    if (url.pathname === '/api/v1/requests/discover') {
      return Response.json({
        has_more: false,
        items: [],
        unavailable_kinds: [],
        unsupported_kinds: [],
      })
    }
    return Response.json([])
  })
  const router = open('/discover')
  expect(await screen.findByRole('heading', { level: 1, name: 'Discover' })).toBeInTheDocument()

  await act(() => router.navigate({ to: '/requests' }))
  expect(await screen.findByText('You have not requested anything yet.')).toBeInTheDocument()
})

test.each([
  ['requester', requester],
  ['admin', admin],
  ['editor', editor],
  ['viewer', viewer],
  ['viewer (requests off)', { ...viewer, requestsEnabled: false }],
])('%s redirects legacy title and person URLs to /discover/*', async (_label, account) => {
  stubHost(account, (url) => {
    if (url.pathname === '/api/v1/requests/titles/movie/tmdb/123') {
      return Response.json(sampleTitle('movie', 'tmdb', '123', 'Title A'))
    }
    if (url.pathname === '/api/v1/requests/titles/movie/tmdb/123/explore') {
      return Response.json({
        budget: null,
        cast: [],
        collection: null,
        crew: [],
        external_links: [],
        original_country: '',
        original_language: '',
        original_title: '',
        recommendations: [],
        revenue: null,
        similar: [],
        tagline: '',
      })
    }
    if (url.pathname === '/api/v1/requests/people/tmdb/456') {
      return Response.json({
        biography: '',
        birthday: null,
        credits: [],
        deathday: null,
        external_links: [],
        has_image: false,
        known_for: 'Directing',
        name: 'Person P',
        namespace: 'tmdb',
        place_of_birth: '',
        value: '456',
      })
    }
    return Response.json([])
  })

  const router = open('/requests/movie/tmdb/123')
  expect(
    await screen.findByRole('heading', { level: 1, name: 'Title A (2021)' }),
  ).toBeInTheDocument()
  expect(router.state.location.pathname).toBe('/discover/movie/tmdb/123')

  await act(() => router.navigate({ href: '/requests/people/tmdb/456' }))
  expect(await screen.findByRole('heading', { level: 1, name: 'Person P' })).toBeInTheDocument()
  expect(router.state.location.pathname).toBe('/discover/people/tmdb/456')
})

test('multi-hop Title A -> Person P -> Title B walks Back cleanly to /requests?status=active&media=movie', async () => {
  setMedia({ [wideLayoutQuery]: true })
  stubHost(admin, (url) => {
    if (url.pathname === '/api/v1/requests') return Response.json(listedRows)
    if (url.pathname === '/api/v1/requests/titles/movie/tmdb/438631') {
      return Response.json(sampleTitle('movie', 'tmdb', '438631', 'Dune', 2021))
    }
    if (url.pathname === '/api/v1/requests/titles/movie/tmdb/438631/explore') {
      return Response.json({
        budget: null,
        cast: [
          {
            character: 'Paul',
            has_image: false,
            name: 'Person P',
            namespace: 'tmdb',
            value: '456',
          },
        ],
        collection: null,
        crew: [],
        external_links: [],
        original_country: '',
        original_language: '',
        original_title: '',
        recommendations: [],
        revenue: null,
        similar: [],
        tagline: '',
      })
    }
    if (url.pathname === '/api/v1/requests/people/tmdb/456') {
      return Response.json({
        biography: '',
        birthday: null,
        credits: [
          {
            department: 'cast',
            popularity: 100,
            role: 'Lead',
            title: {
              abridged: null,
              authors: [],
              cover_aspect: 'poster',
              has_backdrop: false,
              has_poster: false,
              holding: null,
              kind: 'movie',
              namespace: 'tmdb',
              narrators: [],
              original_title: 'Title B',
              overview: '',
              rating: null,
              request_status: null,
              title: 'Title B',
              value: '789',
              year: 2024,
            },
          },
        ],
        deathday: null,
        external_links: [],
        has_image: false,
        known_for: 'Acting',
        name: 'Person P',
        namespace: 'tmdb',
        place_of_birth: '',
        value: '456',
      })
    }
    if (url.pathname === '/api/v1/requests/titles/movie/tmdb/789') {
      return Response.json(sampleTitle('movie', 'tmdb', '789', 'Title B', 2024))
    }
    if (url.pathname === '/api/v1/requests/titles/movie/tmdb/789/explore') {
      return Response.json({
        budget: null,
        cast: [],
        collection: null,
        crew: [],
        external_links: [],
        original_country: '',
        original_language: '',
        original_title: '',
        recommendations: [],
        revenue: null,
        similar: [],
        tagline: '',
      })
    }
    return Response.json([])
  })
  const user = userEvent.setup()
  const router = open('/requests?status=active&media=movie')

  const list = await screen.findByTestId('all-requests-list')
  const row = within(list).getByRole('listitem')
  expect(within(row).getByRole('link', { name: 'Library: Dune (2021)' })).toHaveAttribute(
    'href',
    '/library/movie/dune',
  )
  await user.click(within(row).getByRole('link', { name: 'Dune (2021)' }))

  // Title A opens on /discover/*
  expect(await screen.findByRole('heading', { level: 1, name: 'Dune (2021)' })).toBeInTheDocument()
  expect(router.state.location.pathname).toBe('/discover/movie/tmdb/438631')
  expect(screen.getByRole('link', { name: 'Back to Requests' })).toHaveAttribute(
    'href',
    '/requests?media=movie&status=active',
  )

  // Title A -> Person P
  await user.click(await screen.findByRole('link', { name: /Person P/ }))
  expect(await screen.findByRole('heading', { level: 1, name: 'Person P' })).toBeInTheDocument()
  expect(router.state.location.pathname).toBe('/discover/people/tmdb/456')

  // Person P -> Title B
  await user.click(await screen.findByRole('link', { name: /Title B/ }))
  expect(
    await screen.findByRole('heading', { level: 1, name: 'Title B (2024)' }),
  ).toBeInTheDocument()
  expect(router.state.location.pathname).toBe('/discover/movie/tmdb/789')

  // Back -> Person P -> Dune -> /requests?status=active&media=movie
  await user.click(screen.getByRole('link', { name: 'Back to Person P' }))
  expect(await screen.findByRole('heading', { level: 1, name: 'Person P' })).toBeInTheDocument()
  await user.click(screen.getByRole('link', { name: 'Back to Dune' }))
  expect(await screen.findByRole('heading', { level: 1, name: 'Dune (2021)' })).toBeInTheDocument()
  await user.click(screen.getByRole('link', { name: 'Back to Requests' }))
  await waitFor(() => {
    expect(router.state.location.pathname).toBe('/requests')
    expect(router.state.location.searchStr).toBe('?media=movie&status=active')
  })
})

test('editor opening a title from /requests sees Back to My requests', async () => {
  setMedia({ [wideLayoutQuery]: true })
  stubHost(editor, (url) => {
    if (url.pathname === '/api/v1/requests/mine') {
      return Response.json([
        {
          cover_aspect: 'poster',
          expected: null,
          files: 0,
          has_poster: false,
          id: 20,
          items: 1,
          kind: 'movie',
          namespace: 'tmdb',
          overview: 'Arrakis.',
          part: null,
          part_label: null,
          requested_at: '2026-12-27T10:00:00Z',
          so_far: false,
          status: 'searching',
          title: 'Dune',
          value: '438631',
          year: 2021,
        },
      ])
    }
    if (url.pathname === '/api/v1/requests/titles/movie/tmdb/438631') {
      return Response.json(sampleTitle('movie', 'tmdb', '438631', 'Dune', 2021))
    }
    if (url.pathname === '/api/v1/requests/titles/movie/tmdb/438631/explore') {
      return Response.json({
        budget: null,
        cast: [],
        collection: null,
        crew: [],
        external_links: [],
        original_country: '',
        original_language: '',
        original_title: '',
        recommendations: [],
        revenue: null,
        similar: [],
        tagline: '',
      })
    }
    return Response.json([])
  })
  const user = userEvent.setup()
  const router = open('/requests?status=active')

  const list = await screen.findByTestId('my-requests-list')
  await user.click(within(list).getByRole('link', { name: 'Dune (2021)' }))

  expect(await screen.findByRole('heading', { level: 1, name: 'Dune (2021)' })).toBeInTheDocument()
  expect(router.state.location.pathname).toBe('/discover/movie/tmdb/438631')
  expect(screen.getByRole('link', { name: 'Back to My requests' })).toHaveAttribute(
    'href',
    '/requests?status=active',
  )
})

test('direct deep link to a title page falls back to /discover', async () => {
  stubHost(viewer, (url) => {
    if (url.pathname === '/api/v1/requests/titles/movie/tmdb/789') {
      return Response.json(sampleTitle('movie', 'tmdb', '789', 'Title B', 2024))
    }
    return Response.json([])
  })
  open('/discover/movie/tmdb/789')
  expect(
    await screen.findByRole('heading', { level: 1, name: 'Title B (2024)' }),
  ).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Back to discovery' })).toHaveAttribute(
    'href',
    '/discover',
  )
})

test('empty or failed remaining read on /discover never triggers /mine or /all', async () => {
  let fail = false
  const state = stubHost(viewer, (url) => {
    if (url.pathname === '/api/v1/requests/remaining') {
      return fail ? Response.json({ detail: 'boom' }, { status: 500 }) : Response.json([])
    }
    return Response.json([])
  })

  const first = open('/discover')
  expect(
    await screen.findByText('Your admin has not switched on any requests for you.'),
  ).toBeInTheDocument()
  expect(
    state.asked.filter((p) => p === '/api/v1/requests' || p === '/api/v1/requests/mine'),
  ).toEqual([])

  fail = true
  await act(() =>
    first.options.context.queryClient.invalidateQueries({ queryKey: ['requests', 'remaining'] }),
  )
  expect(await screen.findByRole('alert')).toBeInTheDocument()
  expect(
    state.asked.filter((p) => p === '/api/v1/requests' || p === '/api/v1/requests/mine'),
  ).toEqual([])
})

test.each([
  ['admin', admin],
  ['editor', editor],
  ['viewer', viewer],
])(
  '%s redirects legacy /add URLs with replace to /discover preserving kind and query',
  async (_label, account) => {
    stubHost(account, (url) => {
      if (url.pathname === '/api/v1/requests/remaining') {
        return Response.json([
          {
            can_request: account.role !== 'viewer',
            cover_aspect: 'poster',
            kind: 'movie',
            left: null,
            set_up: true,
            weekly_limit: null,
          },
          {
            can_request: account.role !== 'viewer',
            cover_aspect: 'poster',
            kind: 'series',
            left: null,
            set_up: true,
            weekly_limit: null,
          },
        ])
      }
      if (
        url.pathname === '/api/v1/requests/discover' ||
        url.pathname === '/api/v1/requests/search'
      ) {
        return Response.json({
          has_more: false,
          items: [],
          unavailable_kinds: [],
          unsupported_kinds: [],
        })
      }
      return Response.json([])
    })

    const cases: readonly [string, string][] = [
      ['/add?kind=series&query=severance', '?kind=series&query=severance'],
      ['/add?query=dune', '?query=dune'],
      ['/add', ''],
    ]

    const router = open('/queue')
    await waitFor(() => expect(router.state.location.pathname).toBe('/queue'))
    for (const [from, expectedSearch] of cases) {
      await act(() => router.navigate({ href: from }))
      await waitFor(() => {
        expect(router.state.location.pathname).toBe('/discover')
        expect(router.state.location.searchStr).toBe(expectedSearch)
      })
      act(() => {
        router.history.back()
      })
      await waitFor(() => expect(router.state.location.pathname).toBe('/queue'))
    }

    cleanup()
    const hydrated = await openHydrated('/add?kind=series&query=severance')
    await waitFor(() => {
      expect(hydrated.state.location.pathname).toBe('/discover')
      expect(hydrated.state.location.searchStr).toBe('?kind=series&query=severance')
    })
  },
)

test.each(['/add', '/add?query=dune', '/add?kind=series&query=severance'])(
  'requester receives 404 on %s',
  async (path) => {
    const state = stubHost(requester)
    open(path)
    await notFound()
    expect(state.asked.filter((p) => p !== '/api/v1/session')).toEqual([])
  },
)
