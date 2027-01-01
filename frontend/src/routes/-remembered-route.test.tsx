import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
} from '@tanstack/react-router'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { mediaKinds } from '../test/media-kinds'
import { AppearanceProvider } from '../design/appearance-context'
import { I18nProvider } from '../i18n/i18n-context'
import { Route as LibraryRoute } from './library.index'
import { Route as LibraryLazyRoute } from './library.index.lazy'

/**
 * The Library route reopens on what the reader last chose there (ADR-0068):
 * through the real route's search validation and lazy component, from the
 * session's preferences to the host read and the saved patch.
 */

afterEach(() => {
  vi.unstubAllGlobals()
})

function field(id: string, format: string, descendingFirst = false) {
  return { descending_first: descendingFirst, filterable: false, format, id, sortable: true }
}

const remembered = {
  authenticated: true,
  permissions: ['library.read'],
  principal: 'user',
  setup_required: false,
  user: { id: 3, role: 'viewer', username: 'viewer' },
  preferences: {
    library: {
      default_layout: 'table',
      views: {
        list: { facts: null },
        poster: { facts: null, size: null },
        table: { columns: null },
      },
    },
    notices: { muted: [] },
    pages: {
      library: {
        cutoff_unmet: null,
        descending: true,
        kind: 'movie',
        missing_only: null,
        monitored: null,
        sort: 'size',
      },
    },
    version: 1,
  },
}

function stubHost(
  options: {
    admin?: boolean
    itemsByKind?: Readonly<Record<string, readonly unknown[]>>
  } = {},
) {
  const reads: URLSearchParams[] = []
  const saved: unknown[] = []
  const session = options.admin
    ? {
        ...remembered,
        permissions: ['library.read', 'library.manage'],
        user: { id: 1, role: 'admin', username: 'admin' },
      }
    : remembered
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const url = new URL(request.url)
      if (url.pathname === '/api/v1/session') return Response.json(session)
      if (url.pathname === '/api/v1/media-kinds') return Response.json(mediaKinds)
      if (url.pathname === '/api/v1/library/fields') {
        return Response.json([field('title', 'text'), field('size', 'bytes', true)])
      }
      if (url.pathname === '/api/v1/library') {
        reads.push(url.searchParams)
        const kind = url.searchParams.get('kind') ?? ''
        const items = options.itemsByKind?.[kind] ?? []
        return Response.json({ items, page: 1, page_size: 50, pages: 1, total: items.length })
      }
      if (url.pathname === '/api/v1/session/preferences' && request.method === 'PATCH') {
        const body: unknown = await request.json()
        saved.push(body)
        return Response.json({ ...session.preferences, ...(body as object) })
      }
      return Response.json([])
    }),
  )
  return { reads, saved }
}

function renderLibrary(entry: string) {
  const Page = LibraryLazyRoute.options.component
  if (Page === undefined) throw new Error('the library route draws nothing')
  const root = createRootRoute({
    component: () => (
      <I18nProvider locale="en">
        <AppearanceProvider>
          <Outlet />
        </AppearanceProvider>
      </I18nProvider>
    ),
  })
  const section = createRoute({ getParentRoute: () => root, path: 'library' })
  const index = createRoute({
    component: Page,
    getParentRoute: () => section,
    path: '/',
    validateSearch: LibraryRoute.options.validateSearch,
  })
  const others = ['/discover', '/settings/media-management'].map((path) =>
    createRoute({ component: () => null, getParentRoute: () => root, path }),
  )
  const router = createRouter({
    history: createMemoryHistory({ initialEntries: [entry] }),
    routeTree: root.addChildren([section.addChildren([index]), ...others]),
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

/** The shell keeps its splash up until the session is read; this harness waits instead. */
async function sessionRead() {
  const table = await screen.findByRole('radio', { name: 'Table' })
  await waitFor(() => expect(table).toBeChecked())
}

test('a bare visit opens on the remembered layout, order and filter and saves nothing', async () => {
  const { reads, saved } = stubHost()

  const router = renderLibrary('/library/')

  await sessionRead()
  await waitFor(() =>
    expect(reads.some((read) => read.get('sort') === 'size' && read.get('kind') === 'movie')).toBe(
      true,
    ),
  )
  const read = reads.find((one) => one.get('sort') === 'size')
  expect(read?.get('descending')).toBe('true')
  // Arriving changes nothing remembered, and the address stays the bare one.
  expect(saved).toEqual([])
  expect(router.state.location.search).toEqual({ tagIds: [] })
})

test('a change on the page puts the whole view in the URL and saves only what changed', async () => {
  const { saved } = stubHost()
  const user = userEvent.setup()
  const router = renderLibrary('/library/')
  await sessionRead()

  await user.click(screen.getByRole('radio', { name: 'List' }))

  // The order and filter filled from memory stay drawn and become the URL's.
  await waitFor(() =>
    expect(router.state.location.search).toMatchObject({
      descending: true,
      kind: 'movie',
      sort: 'size',
      view: 'list',
    }),
  )
  await waitFor(() => expect(saved).toEqual([{ library: { default_layout: 'list' } }]))
})

test('a link asking its own question is not narrowed by the remembered filter', async () => {
  const { reads, saved } = stubHost()

  renderLibrary('/library/?missingOnly=true')
  await sessionRead()

  await waitFor(() => expect(reads.some((read) => read.get('sort') === 'size')).toBe(true))
  const read = reads.find((one) => one.get('sort') === 'size')
  // Library always browses one active tab, so the remembered kind stays active
  // while the link's own question is sent directly.
  expect(read?.get('kind')).toBe('movie')
  expect(read?.get('missing_only')).toBe('true')
  expect(saved).toEqual([])
})

test('searching after a link saves nothing, and a filter chosen saves only itself', async () => {
  const { saved } = stubHost()
  const user = userEvent.setup()
  const router = renderLibrary('/library/?missingOnly=true')
  await sessionRead()

  // The search text is a question of the moment, not a remembered choice.
  await user.type(screen.getByRole('searchbox', { name: 'Search titles' }), 'dune{Enter}')
  await waitFor(() => expect(router.state.location.search).toMatchObject({ query: 'dune' }))
  expect(saved).toEqual([])

  // Choosing a kind tab saves that kind alone, not the link's missing-only.
  await user.click(screen.getByRole('tab', { name: 'TV' }))
  await waitFor(() => expect(saved).toEqual([{ pages: { library: { kind: 'series' } } }]))
})

test('browser Back from another tab returns to the initial effective kind on bare /library and clears selection', async () => {
  const book = {
    details: null,
    file_count: 1,
    item_count: 1,
    key: 'dune',
    kind: 'audiobook',
    missing_count: 0,
    monitored: true,
    owner: 'audiobook',
    poster: false,
    target: 'audiobook/dune',
    title: 'Dune',
    year: 1965,
  }
  stubHost({ admin: true, itemsByKind: { audiobook: [book] } })
  const user = userEvent.setup()
  const router = renderLibrary('/library/')
  await sessionRead()
  expect(await screen.findByRole('tab', { name: 'Movies' })).toHaveAttribute(
    'aria-selected',
    'true',
  )

  await user.click(screen.getByRole('tab', { name: 'Audiobooks' }))
  await waitFor(() => expect(router.state.location.search).toMatchObject({ kind: 'audiobook' }))
  await user.click(await screen.findByRole('checkbox', { name: 'Select Dune' }))
  expect(screen.getByText('1 title selected')).toBeInTheDocument()

  router.history.back()

  await waitFor(() => expect(router.state.location.search).toMatchObject({ kind: 'movie' }))
  expect(await screen.findByRole('tab', { name: 'Movies' })).toHaveAttribute(
    'aria-selected',
    'true',
  )
  await waitFor(() => expect(screen.queryByText('1 title selected')).toBeNull())
})

test('browser Back from another tab returns to the initial effective kind and preserves query on /library?query=dune', async () => {
  const { reads } = stubHost()
  const user = userEvent.setup()
  const router = renderLibrary('/library/?query=dune')
  await sessionRead()
  expect(await screen.findByRole('tab', { name: 'Movies' })).toHaveAttribute(
    'aria-selected',
    'true',
  )

  await user.click(screen.getByRole('tab', { name: 'Audiobooks' }))
  await waitFor(() =>
    expect(router.state.location.search).toMatchObject({ kind: 'audiobook', query: 'dune' }),
  )

  router.history.back()

  await waitFor(() =>
    expect(router.state.location.search).toMatchObject({ kind: 'movie', query: 'dune' }),
  )
  expect(await screen.findByRole('tab', { name: 'Movies' })).toHaveAttribute(
    'aria-selected',
    'true',
  )
  expect(reads.some((read) => read.get('kind') === 'movie' && read.get('query') === 'dune')).toBe(
    true,
  )
})
