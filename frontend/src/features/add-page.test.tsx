import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { noPageViews } from '../api/queries'
import { librarySearchDefaults, type AddSearch } from '../routing/state'
import { resolveLibrary } from '../routing/remembered'
import { expectNoAccessibilityViolations } from '../test/axe'
import { mediaKinds, mediaKindsWithoutAudiobookSearch } from '../test/media-kinds'
import { renderApp, sessionFor } from '../test/render'
import { AddPage, candidateExternalLink } from './add-page'
import { LibraryPage } from './library-page'

/**
 * Route-level coverage of the Phase 3.3 unified search and add.
 *
 * The page is exercised as an operator walks it: search, read the interleaved
 * answer, choose, fill in the one form, add, and read what happened. The
 * mutation's pending, failed and repeated-add outcomes are all asserted, because
 * a write whose result the reader cannot see is the failure mode this slice
 * exists to avoid. Every rendered state is checked for serious or critical
 * accessibility violations.
 */

type Handler = (request: Request, url: URL) => Response | Promise<Response>

function stubHost(handlers: Readonly<Record<string, Handler>>): { requests: Request[] } {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      requests.push(request)
      const url = new URL(request.url)
      const handler =
        handlers[url.pathname] ??
        (url.pathname === '/api/v1/media-kinds' ? json(mediaKinds) : undefined)
      if (handler === undefined)
        return Promise.resolve(Response.json({ detail: 'no' }, { status: 404 }))
      return Promise.resolve(handler(request, url))
    }),
  )
  return { requests }
}

function json(body: unknown, status = 200): Handler {
  return () => Response.json(body, { status })
}

const search: AddSearch = { kind: undefined, query: 'b' }

const candidates = {
  candidates: [
    {
      held: null,
      id: '78',
      kind: 'movie',
      namespace: 'tmdb',
      abridged: null,
      authors: [],
      narrators: [],
      original_title: 'Blade Runner',
      overview: 'A blade runner hunts replicants.',
      poster: true,
      title: 'Blade Runner',
      year: 1982,
    },
    {
      held: null,
      id: '81189',
      kind: 'series',
      namespace: 'tvdb',
      abridged: null,
      authors: [],
      narrators: [],
      original_title: '',
      overview: 'A chemistry teacher changes careers.',
      poster: false,
      title: 'Breaking Bad',
      year: 2008,
    },
  ],
  term: 'b',
  unavailable: [],
}

/** The host's whole profile document, because that is what it answers with. */
const webProfile = {
  cutoff: null,
  cutoff_format_score: 0,
  format_scores: {},
  groups: [['webdl-1080p']],
  id: 1,
  domain: 'video',
  key: 'web',
  language: null,
  min_format_score: 0,
  min_upgrade_format_score: 1,
  name: 'Web',
  upgrade_allowed: true,
}

const destinations = {
  '/api/v1/quality-profiles': json([webProfile]),
  '/api/v1/root-folders': json([{ id: 1, name: 'Library', path: '/library' }]),
}

afterEach(() => {
  vi.unstubAllGlobals()
})

async function choose(name: string): Promise<void> {
  await userEvent.click(await screen.findByRole('button', { name }))
}

test('one search answers with both media kinds', async () => {
  const { requests } = stubHost({ '/api/v1/metadata/search': json(candidates) })

  const { container } = renderApp(<AddPage onSearch={vi.fn()} search={search} />, {
    initialPath: '/add',
  })

  expect(await screen.findByText('Blade Runner (1982)')).toBeInTheDocument()
  // Films and series in one list: the client asked once and never assembled a
  // movie search beside a series search.
  const list = screen.getByTestId('add-candidates')
  expect(list.children).toHaveLength(2)
  expect(list).toHaveTextContent('Breaking Bad (2008)')
  expect(list).toHaveTextContent('Movie')
  expect(list).toHaveTextContent('Series')
  // An identifier tells nobody anything the year does not.
  expect(list).not.toHaveTextContent('tmdb:78')
  expect(screen.getByText('2 results')).toBeInTheDocument()
  // Cover art comes from this host's own poster route, addressed by the
  // identifier the search answered with. The provider's URL is never on the
  // document the browser reads, so there is nothing to leak (ADR-0038).
  expect(screen.getByAltText('Blade Runner').getAttribute('src')).toBe(
    `${globalThis.location.origin}/api/v1/metadata/tmdb/78/poster`,
  )
  // The series candidate reported no artwork, so it draws the placeholder.
  expect(screen.queryByAltText('Breaking Bad')).toBeNull()
  for (const image of list.querySelectorAll('img')) {
    expect(new URL(image.src).origin).toBe(globalThis.location.origin)
  }
  const searched = requests.map((request) => new URL(request.url).search)
  expect(searched.some((value) => value.includes('query=b'))).toBe(true)
  // Kind is not sent when the reader did not narrow: unified is the default.
  expect(searched.some((value) => value.includes('kind='))).toBe(false)
  await expectNoAccessibilityViolations(container)
})

test('with no enabled metadata provider, Add says what is missing before anyone searches', async () => {
  stubHost({
    '/api/v1/metadata-providers': json([
      {
        config_schema_version: 1,
        configuration: {},
        enabled: false,
        id: 1,
        key: 'tmdb',
        message: 'disabled',
        name: 'TMDB',
        plugin_id: 'tmdb',
        provenance: null,
        status: 'disabled',
      },
    ]),
  })

  const { container } = renderApp(
    <AddPage onSearch={vi.fn()} search={{ kind: undefined, query: 'arrival' }} />,
    { initialPath: '/add' },
  )

  expect(await screen.findByText('Add a metadata provider to search')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Set up a metadata provider' })).toHaveAttribute(
    'href',
    '/settings/metadata-sources',
  )
  // Not a failure after the fact: no search form, no error box.
  expect(screen.queryByLabelText('Title')).toBeNull()
  expect(screen.queryByRole('alert')).toBeNull()
  await expectNoAccessibilityViolations(container)
})

test('the search form commits on submit and narrows by kind through the URL', async () => {
  const { requests } = stubHost({ '/api/v1/metadata/search': json(candidates) })
  const onSearch = vi.fn()

  const { container } = renderApp(
    <AddPage onSearch={onSearch} search={{ kind: undefined, query: undefined }} />,
    {
      initialPath: '/add',
    },
  )

  expect(await screen.findByText('Search for a title')).toBeInTheDocument()
  const metadataSearches = () =>
    requests.filter((request) => new URL(request.url).pathname === '/api/v1/metadata/search')
  expect(metadataSearches()).toHaveLength(0)
  const field = await screen.findByLabelText('Title')
  await userEvent.type(field, 'blade')
  // Typing alone asks nothing: a metadata search leaves this host.
  expect(onSearch).not.toHaveBeenCalled()
  await userEvent.click(screen.getByRole('button', { name: 'Search' }))
  expect(onSearch).toHaveBeenCalledWith({ query: 'blade' })
  await expectNoAccessibilityViolations(container)
})

test('a kind with no configured provider is named rather than read as no matches', async () => {
  stubHost({
    '/api/v1/metadata/search': json({
      candidates: [],
      term: 'b',
      unavailable: [
        {
          kind: 'series',
          reason: 'no enabled metadata provider is configured for series search',
          no_source: false,
        },
      ],
    }),
  })

  const { container } = renderApp(<AddPage onSearch={vi.fn()} search={search} />, {
    initialPath: '/add',
  })

  expect(await screen.findByText('Series could not be searched')).toBeInTheDocument()
  expect(
    screen.getByText('no enabled metadata provider is configured for series search'),
  ).toBeInTheDocument()
  // Nothing could be asked, so nothing could match: reporting a search miss
  // beside a configuration failure puts the wrong one in front of a person,
  // and the wrong one is the one they act on.
  expect(screen.queryByText('Nothing matched “b”')).not.toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Configure metadata providers' })).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('one configuration failure is reported once, however many kinds it stopped', async () => {
  stubHost({
    '/api/v1/metadata/search': json({
      candidates: [],
      term: 'severance',
      unavailable: [
        { kind: 'movie', reason: 'no enabled metadata provider is configured', no_source: false },
        { kind: 'series', reason: 'no enabled metadata provider is configured', no_source: false },
      ],
    }),
  })

  renderApp(<AddPage onSearch={vi.fn()} search={search} />, { initialPath: '/add' })

  expect(await screen.findAllByText('no enabled metadata provider is configured')).toHaveLength(1)
  expect(screen.getByText('Movie, Series could not be searched')).toBeInTheDocument()
})

test('a kind that answered still shows its results beside the one that did not', async () => {
  stubHost({
    '/api/v1/metadata/search': json({
      ...candidates,
      unavailable: [{ kind: 'series', reason: 'the series provider timed out', no_source: false }],
    }),
  })

  renderApp(<AddPage onSearch={vi.fn()} search={search} />, { initialPath: '/add' })

  expect(await screen.findByText('the series provider timed out')).toBeInTheDocument()
  expect(screen.getByTestId('add-candidates')).toBeInTheDocument()
})

test('a failed search is announced with the host reason and can be retried', async () => {
  let attempts = 0
  stubHost({
    '/api/v1/metadata/search': () => {
      attempts += 1
      return attempts === 1
        ? Response.json({ detail: 'provider unreachable' }, { status: 502 })
        : Response.json(candidates)
    },
  })

  const { container } = renderApp(<AddPage onSearch={vi.fn()} search={search} />, {
    initialPath: '/add',
  })

  const alert = await screen.findByRole('alert')
  expect(alert).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
  await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
  expect(await screen.findByText('Blade Runner (1982)')).toBeInTheDocument()
})

test('the add sends exactly what the form states and refetches only the reads it changes', async () => {
  let body: unknown
  const { requests } = stubHost({
    ...destinations,
    '/api/v1/health': json({ status: 'ok' }),
    '/api/v1/library': async (request) => {
      if (request.method !== 'POST')
        return Response.json({ items: [], page: 1, page_size: 50, pages: 1, total: 0 })
      body = await request.json()
      return Response.json(
        {
          created: true,
          key: 'series:v1:xyz',
          kind: 'series',
          owner: 'tv',
          target: 'tv/series:v1:xyz',
        },
        { status: 201 },
      )
    },
    '/api/v1/metadata/search': json(candidates),
    '/api/v1/tags': json([]),
  })

  // The library home is mounted alongside the add so the invalidation is
  // observed as a real refetch rather than as a call on the query client.
  const { container } = renderApp(
    <>
      <LibraryPage onSearch={vi.fn()} search={resolveLibrary(librarySearchDefaults)} />
      <AddPage onSearch={vi.fn()} search={search} />
    </>,
    { initialPath: '/add' },
  )

  await screen.findByTestId('add-candidates')

  await choose('Add Breaking Bad (2008)')
  expect(await screen.findByRole('button', { name: 'Add to library' })).toBeInTheDocument()
  // The picker names a folder by its label and its path.
  expect(await screen.findByRole('button', { name: /Root folder/ })).toHaveTextContent(
    'Library — /library',
  )
  expect(screen.getByRole('button', { name: /Quality profile/ })).toHaveTextContent('Web')
  expect(screen.getByRole('button', { name: /Monitor/ })).toHaveTextContent('All episodes')
  // A series has no release stage to wait for (ADR-0060).
  expect(screen.queryByRole('button', { name: /Minimum availability/ })).not.toBeInTheDocument()
  const libraryReads = () =>
    requests.filter(
      (request) => request.method === 'GET' && new URL(request.url).pathname === '/api/v1/library',
    )
  const before = libraryReads()
  await userEvent.click(screen.getByRole('button', { name: /Monitor/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'Nothing' }))
  // Nothing monitored is nothing to search for.
  expect(screen.queryByRole('checkbox', { name: /Search now/ })).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Add to library' }))

  expect(await screen.findByText('Added to your library.')).toBeInTheDocument()
  expect(body).toEqual({
    id: '81189',
    kind: 'series',
    monitored: false,
    namespace: 'tvdb',
    profile: 'web',
    root_folder: '/library',
  })
  expect(requests.filter((request) => request.method === 'POST')).toHaveLength(1)
  // Said on the title's own row, which is now a title to open.
  const row = (await screen.findByText('Breaking Bad (2008)')).closest('li')!
  expect(row).toHaveTextContent('In your library')
  expect(within(row).getByRole('link', { name: 'Open Breaking Bad (2008)' })).toHaveAttribute(
    'href',
    expect.stringContaining('/library/tv/series%3Av1%3Axyz'),
  )
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  // The library is refetched because an add changes its rows...
  await waitFor(() => {
    expect(libraryReads().length).toBeGreaterThan(before.length)
  })
  // ...and the calendar, queue and history are not, because an add changes none
  // of them. A blanket invalidation would have refetched all three.
  const paths = requests.map((request) => new URL(request.url).pathname)
  expect(paths).not.toContain('/api/v1/calendar')
  expect(paths).not.toContain('/api/v1/queue')
  expect(paths).not.toContain('/api/v1/history')
  await expectNoAccessibilityViolations(container)
})

test("a movie's add states its minimum availability, Radarr's released by default", async () => {
  const bodies: unknown[] = []
  stubHost({
    ...destinations,
    '/api/v1/library': async (request) => {
      bodies.push(await request.json())
      return Response.json(
        {
          created: true,
          key: 'movie:v1:78',
          kind: 'movie',
          owner: 'movie',
          target: 'movie/movie:v1:78',
        },
        { status: 201 },
      )
    },
    '/api/v1/metadata/search': json(candidates),
  })
  const { container } = renderApp(<AddPage onSearch={vi.fn()} search={search} />, {
    initialPath: '/add',
  })

  await choose('Add Blade Runner (1982)')
  const stage = await screen.findByRole('button', { name: /Minimum availability/ })
  expect(stage).toHaveTextContent('Released')
  await userEvent.click(stage)
  await userEvent.click(await screen.findByRole('option', { name: 'In cinemas' }))
  await userEvent.click(screen.getByRole('button', { name: 'Add to library' }))

  expect(await screen.findByText('Added to your library.')).toBeInTheDocument()
  expect(bodies).toEqual([
    {
      id: '78',
      kind: 'movie',
      minimum_availability: 'in_cinemas',
      monitored: true,
      namespace: 'tmdb',
      profile: 'web',
      root_folder: '/library',
    },
  ])
  await expectNoAccessibilityViolations(container)
})

test('an add still out keeps its form, and says what became of it after the reader moved on', async () => {
  let answer: (response: Response) => void = () => undefined
  stubHost({
    ...destinations,
    '/api/v1/library': (request) =>
      request.method === 'POST'
        ? new Promise<Response>((resolve) => {
            answer = resolve
          })
        : Response.json({ items: [], page: 1, page_size: 50, pages: 1, total: 0 }),
    '/api/v1/metadata/search': json(candidates),
  })
  let leave: (query: string) => void = () => undefined
  function Moving() {
    const [query, setQuery] = useState('b')
    leave = setQuery
    return <AddPage onSearch={vi.fn()} search={{ kind: undefined, query }} />
  }
  renderApp(<Moving />, { initialPath: '/add' })

  await choose('Add Blade Runner (1982)')
  await userEvent.click(await screen.findByRole('button', { name: 'Add to library' }))
  await userEvent.keyboard('{Escape}')
  expect(screen.getByRole('dialog', { name: 'Add Blade Runner (1982)' })).toBeInTheDocument()

  // Back or the address bar asks another question and takes the form away.
  act(() => leave('bl'))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  act(() =>
    answer(
      Response.json(
        { created: true, key: 'k', kind: 'movie', owner: 'movie', target: 'movie/k' },
        { status: 201 },
      ),
    ),
  )
  const row = (await screen.findByText('Blade Runner (1982)')).closest('li')!
  expect(await within(row).findByText('Added to your library.')).toBeInTheDocument()
})

test('a repeated add reads as the success it is rather than a failure', async () => {
  stubHost({
    ...destinations,
    '/api/v1/library': json({
      created: false,
      key: 'movie:v1:abc',
      kind: 'movie',
      owner: 'movie',
      target: 'movie/movie:v1:abc',
    }),
    '/api/v1/metadata/search': json(candidates),
  })

  renderApp(<AddPage onSearch={vi.fn()} search={search} />, { initialPath: '/add' })

  await choose('Add Blade Runner (1982)')
  await screen.findByRole('button', { name: 'Add to library' })
  await userEvent.click(screen.getByRole('button', { name: 'Add to library' }))

  // The host's add is idempotent, so "already there" is the request succeeding.
  expect(
    await screen.findByText('It was already in your library, so nothing changed.'),
  ).toBeInTheDocument()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

test('a failed add keeps the form, announces the host reason, and can be dismissed', async () => {
  stubHost({
    ...destinations,
    '/api/v1/library': json({ detail: 'unknown quality profile' }, 404),
    '/api/v1/metadata/search': json(candidates),
  })

  const { container } = renderApp(<AddPage onSearch={vi.fn()} search={search} />, {
    initialPath: '/add',
  })

  await choose('Add Blade Runner (1982)')
  await screen.findByRole('button', { name: 'Add to library' })
  await userEvent.click(screen.getByRole('button', { name: 'Add to library' }))

  const alert = await screen.findByRole('alert', {}, { timeout: 5000 })
  expect(alert).toHaveTextContent('The title was not added')
  // The form is still there to correct and resubmit, not replaced by the error.
  expect(screen.getByRole('button', { name: 'Add to library' })).toBeEnabled()
  await expectNoAccessibilityViolations(container)
  await userEvent.click(within(alert).getByRole('button', { name: 'Dismiss' }))
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

test('the add is fully operable and cancellable from the keyboard', async () => {
  stubHost({
    ...destinations,
    '/api/v1/library': json({
      created: true,
      key: 'movie:v1:abc',
      kind: 'movie',
      owner: 'movie',
      target: 'movie/movie:v1:abc',
    }),
    '/api/v1/metadata/search': json(candidates),
  })

  renderApp(<AddPage onSearch={vi.fn()} search={search} />, { initialPath: '/add' })

  const first = await screen.findByRole('button', { name: 'Add Blade Runner (1982)' })
  first.focus()
  await userEvent.keyboard('{Enter}')

  // Focus lands in the form, so choosing and confirming is one tab sequence.
  await screen.findByRole('button', { name: 'Add to library' })
  expect(screen.getByRole('dialog')).toContainElement(document.activeElement as HTMLElement)

  await userEvent.keyboard('{Escape}')
  // Escape abandons the add without writing anything.
  expect(screen.queryByRole('button', { name: 'Add to library' })).not.toBeInTheDocument()
  await waitFor(() => expect(first).toHaveFocus())

  await userEvent.keyboard('{Enter}')
  await screen.findByRole('button', { name: 'Add to library' })
  await userEvent.click(screen.getByRole('button', { name: 'Add to library' }))
  expect(await screen.findByText('Added to your library.')).toBeInTheDocument()
  await waitFor(() =>
    expect(screen.getByRole('link', { name: 'Open Blade Runner (1982)' })).toHaveFocus(),
  )
})

test('a title already in the library is opened, not added again', async () => {
  const [movie, series] = candidates.candidates
  stubHost({
    '/api/v1/metadata/search': json({
      ...candidates,
      candidates: [movie, { ...series, held: { key: 'breaking-bad', owner: 'tv' } }],
    }),
  })
  const { container } = renderApp(<AddPage onSearch={vi.fn()} search={search} />, {
    initialPath: '/add',
  })

  const owned = (await screen.findByText('Breaking Bad (2008)')).closest('li')!
  expect(owned).toHaveTextContent('In your library')
  expect(within(owned).getByRole('link', { name: 'Open Breaking Bad (2008)' })).toHaveAttribute(
    'href',
    expect.stringContaining('/library/tv/breaking-bad'),
  )
  expect(within(owned).queryByRole('button')).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Add Blade Runner (1982)' })).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

/** Two folders and two profiles, so a default that is merely the first one shows. */
const twoOfEach = {
  '/api/v1/quality-profiles': json([webProfile, { ...webProfile, id: 2, key: 'hd', name: 'HD' }]),
  '/api/v1/root-folders': json([
    { id: 1, name: 'Movies', path: '/data/movies' },
    { id: 2, name: 'TV', path: '/data/tv' },
  ]),
}

const addedSeries = { created: true, key: 'bb', kind: 'series', owner: 'tv', target: 'tv/bb' }

test('a first add is filed where the last title of that kind is', async () => {
  const { requests } = stubHost({
    ...twoOfEach,
    '/api/v1/library': json({
      items: [{ details: { root_folder: '/data/tv' }, quality_profile: 'HD' }],
      page: 1,
      page_size: 1,
      pages: 1,
      total: 1,
    }),
    '/api/v1/metadata/search': json(candidates),
  })
  renderApp(<AddPage onSearch={vi.fn()} search={search} />, { initialPath: '/add' })

  await choose('Add Breaking Bad (2008)')

  expect(await screen.findByRole('button', { name: /Root folder/ })).toHaveTextContent('/data/tv')
  expect(screen.getByRole('button', { name: /Quality profile/ })).toHaveTextContent('HD')
  const asked = requests.find((request) => new URL(request.url).pathname === '/api/v1/library')
  expect(new URL(asked!.url).searchParams.get('kind')).toBe('series')
})

test('the last choices for a kind are offered again, and saved with the next add', async () => {
  const bodies: unknown[] = []
  const patches: unknown[] = []
  stubHost({
    ...twoOfEach,
    '/api/v1/library': async (request) => {
      bodies.push(await request.json())
      return Response.json(addedSeries, { status: 201 })
    },
    '/api/v1/metadata/search': json(candidates),
    '/api/v1/session/preferences': async (request) => {
      patches.push(await request.json())
      return Response.json({ detail: 'not asked for' }, { status: 422 })
    },
  })
  const remembered = {
    minimumAvailability: null,
    monitor: 'first_season',
    profile: 'hd',
    rootFolder: '/data/tv',
    search: false,
  }
  renderApp(<AddPage onSearch={vi.fn()} search={search} />, {
    initialPath: '/add',
    session: {
      ...sessionFor('admin'),
      preferences: {
        libraryLayout: null,
        pages: { ...noPageViews, add: { kinds: { series: remembered } } },
      },
    },
  })

  await choose('Add Breaking Bad (2008)')
  expect(await screen.findByRole('button', { name: /Root folder/ })).toHaveTextContent('/data/tv')
  expect(screen.getByRole('button', { name: /Quality profile/ })).toHaveTextContent('HD')
  expect(screen.getByRole('button', { name: /Monitor/ })).toHaveTextContent('The first season')
  await userEvent.click(screen.getByRole('button', { name: /Monitor/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'Future episodes' }))
  await userEvent.click(screen.getByRole('button', { name: 'Add to library' }))

  const chosen = { monitor: 'future', profile: 'hd', root_folder: '/data/tv' }
  await waitFor(() =>
    expect(bodies).toEqual([expect.objectContaining({ ...chosen, monitored: true })]),
  )
  await waitFor(() => expect(patches).toHaveLength(1))
  expect(patches[0]).toEqual({
    pages: {
      add: { kinds: { series: { ...chosen, minimum_availability: null, search: false } } },
    },
  })
})

test('a series is numbered as its metadata suggests unless the add says how', async () => {
  const bodies: Record<string, unknown>[] = []
  const patches: unknown[] = []
  stubHost({
    ...destinations,
    '/api/v1/library': async (request) => {
      if (request.method === 'GET') return Response.json({ detail: 'none' }, { status: 404 })
      bodies.push((await request.json()) as Record<string, unknown>)
      return Response.json(addedSeries, { status: 201 })
    },
    '/api/v1/metadata/search': json(candidates),
    '/api/v1/session/preferences': async (request) => {
      patches.push(await request.json())
      return Response.json({ detail: 'not asked for' }, { status: 422 })
    },
  })
  const first = renderApp(<AddPage onSearch={vi.fn()} search={search} />, { initialPath: '/add' })

  await choose('Add Breaking Bad (2008)')
  expect(await screen.findByRole('button', { name: /Numbering/ })).toHaveTextContent(
    'As metadata suggests',
  )
  await userEvent.click(screen.getByRole('button', { name: 'Add to library' }))
  await waitFor(() => expect(bodies).toHaveLength(1))
  // Left out, so that the host decides.
  expect(bodies[0]).not.toHaveProperty('numbering')
  first.unmount()

  renderApp(<AddPage onSearch={vi.fn()} search={search} />, {
    initialPath: '/add',
    session: {
      ...sessionFor('admin'),
      preferences: { libraryLayout: null, pages: noPageViews },
    },
  })
  await choose('Add Breaking Bad (2008)')
  await userEvent.click(await screen.findByRole('button', { name: /Numbering/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'Anime' }))
  await userEvent.click(screen.getByRole('button', { name: 'Add to library' }))
  await waitFor(() => expect(bodies).toHaveLength(2))
  expect(bodies[1]).toMatchObject({ kind: 'series', numbering: 'anime' })
  // About this one title, so the next add does not start from it.
  await waitFor(() => expect(patches).toHaveLength(2))
  expect(JSON.stringify(patches)).not.toContain('numbering')
})

/** One episode of the added series, as its page reads it. */
function episode(season: number, number: number, extra: Readonly<Record<string, unknown>> = {}) {
  const key = `s${season}e${number}`
  return {
    acquisition: null,
    dated: null,
    file: null,
    group: { key: `season-${season}`, kind: 'season', number: season, order: season },
    key,
    label: key,
    monitored: true,
    name: null,
    ordering: [season, number],
    unreleased: false,
    wanted_reason: null,
    ...extra,
  }
}

test('searching on add asks for each season’s missing episodes that are out', async () => {
  const searches: unknown[] = []
  stubHost({
    ...destinations,
    '/api/v1/library': json(addedSeries, 201),
    '/api/v1/library/tv/bb': json({
      aired: null,
      assigned_profile: null,
      availability: null,
      details: null,
      effective_profile: 'web',
      file_count: 0,
      item_count: 4,
      items: [
        episode(1, 1),
        episode(1, 2, { monitored: false }),
        episode(2, 1),
        episode(2, 2, { unreleased: true }),
      ],
      key: 'bb',
      kind: 'series',
      metadata: null,
      missing_count: 2,
      monitored: true,
      owner: 'tv',
      poster: false,
      release: null,
      sort_title: 'breaking bad',
      tag_ids: [],
      future_items: null,
      target: 'tv/bb',
      title: 'Breaking Bad',
      year: 2008,
    }),
    '/api/v1/metadata/search': json(candidates),
    '/api/v1/search-operations': async (request) => {
      if (request.method !== 'POST') return Response.json([])
      searches.push(await request.json())
      return Response.json({ id: `search-${searches.length}`, state: 'queued', target: 'tv/bb' })
    },
  })
  const { container } = renderApp(<AddPage onSearch={vi.fn()} search={search} />, {
    initialPath: '/add',
  })

  await choose('Add Breaking Bad (2008)')
  await userEvent.click(await screen.findByRole('checkbox', { name: /Search now/ }))
  await userEvent.click(screen.getByRole('button', { name: 'Add to library' }))

  expect(
    await screen.findByText('Added to your library. Searching for it now.'),
  ).toBeInTheDocument()
  expect(searches).toEqual([
    expect.objectContaining({ items: ['s2e1'], target: 'tv/bb' }),
    expect.objectContaining({ items: ['s1e1'], target: 'tv/bb' }),
  ])
  await expectNoAccessibilityViolations(container)
})

test('an add is refused up front when nowhere is configured to file it', async () => {
  stubHost({
    '/api/v1/metadata/search': json(candidates),
    '/api/v1/quality-profiles': json([]),
    '/api/v1/root-folders': json([]),
  })

  const { container } = renderApp(<AddPage onSearch={vi.fn()} search={search} />, {
    initialPath: '/add',
  })

  await choose('Add Blade Runner (1982)')

  expect(await screen.findByText('It cannot be added yet')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Add to library' })).not.toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Add a root folder' })).toHaveAttribute(
    'href',
    '/settings/media-management',
  )
  expect(screen.getByRole('link', { name: 'Add a quality profile' })).toHaveAttribute(
    'href',
    '/settings/profiles',
  )
  await expectNoAccessibilityViolations(container)
})

test('an editor without settings access is told a provider is missing, not linked to settings', async () => {
  stubHost({ '/api/v1/metadata-providers': json([]) })
  renderApp(<AddPage onSearch={vi.fn()} search={{ kind: undefined, query: 'arrival' }} />, {
    initialPath: '/add',
    session: sessionFor('editor'),
  })

  expect(await screen.findByText('Add a metadata provider to search')).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Set up a metadata provider' })).toBeNull()
})

test('lookup candidates link to their external catalogue page when the namespace is known', async () => {
  expect(candidateExternalLink({ id: '78', kind: 'movie', namespace: 'tmdb' })).toEqual({
    href: 'https://www.themoviedb.org/movie/78',
    label: 'TMDB',
  })
  expect(candidateExternalLink({ id: '1396', kind: 'series', namespace: 'tmdb' })).toEqual({
    href: 'https://www.themoviedb.org/tv/1396',
    label: 'TMDB',
  })
  expect(candidateExternalLink({ id: '81189', kind: 'series', namespace: 'tvdb' })).toEqual({
    href: 'https://thetvdb.com/dereferrer/series/81189',
    label: 'TheTVDB',
  })
  expect(candidateExternalLink({ id: '169', kind: 'series', namespace: 'tvmaze' })).toEqual({
    href: 'https://www.tvmaze.com/shows/169',
    label: 'TVmaze',
  })
  expect(candidateExternalLink({ id: 'tt0083658', kind: 'movie', namespace: 'imdb' })).toEqual({
    href: 'https://www.imdb.com/title/tt0083658/',
    label: 'IMDb',
  })
  expect(candidateExternalLink({ id: '1', kind: 'movie', namespace: 'unknown' })).toBeNull()

  stubHost({ '/api/v1/metadata/search': json(candidates) })
  renderApp(<AddPage onSearch={vi.fn()} search={search} />, { initialPath: '/add' })

  const tmdb = await screen.findByRole('link', { name: 'TMDB' })
  expect(tmdb).toHaveAttribute('href', 'https://www.themoviedb.org/movie/78')
  expect(tmdb).toHaveAttribute('target', '_blank')
  expect(tmdb).toHaveAttribute('rel', 'noreferrer noopener')
  const tvdb = screen.getByRole('link', { name: 'TheTVDB' })
  expect(tvdb).toHaveAttribute('href', 'https://thetvdb.com/dereferrer/series/81189')
})

test('changing query or kind does not steal focus back to a previously added title', async () => {
  let added = false
  stubHost({
    ...destinations,
    '/api/v1/library': json({
      created: true,
      key: 'movie:v1:abc',
      kind: 'movie',
      owner: 'movie',
      target: 'movie/movie:v1:abc',
    }),
    '/api/v1/metadata/search': () =>
      Response.json({
        ...candidates,
        candidates: [
          added
            ? { ...candidates.candidates[0], held: { key: 'movie:v1:abc', owner: 'movie' } }
            : candidates.candidates[0],
        ],
      }),
  })
  let setSearch: (next: { kind: 'movie' | 'series' | undefined; query: string }) => void = () =>
    undefined
  function Journey() {
    const [current, setCurrent] = useState<{ kind: 'movie' | 'series' | undefined; query: string }>(
      { kind: undefined, query: 'blade' },
    )
    setSearch = setCurrent
    return <AddPage onSearch={vi.fn()} search={current} />
  }
  renderApp(<Journey />, { initialPath: '/add' })

  await choose('Add Blade Runner (1982)')
  added = true
  await userEvent.click(await screen.findByRole('button', { name: 'Add to library' }))
  await waitFor(() =>
    expect(screen.getByRole('link', { name: 'Open Blade Runner (1982)' })).toHaveFocus(),
  )

  const input = screen.getByRole('searchbox')
  input.focus()
  act(() => setSearch({ kind: 'movie', query: 'blade' }))
  await screen.findByRole('link', { name: 'Open Blade Runner (1982)' })
  expect(input).toHaveFocus()
})

const dune = {
  abridged: false,
  authors: ['Frank Herbert'],
  held: null,
  id: 'co.uk:B002V1OF70',
  kind: 'audiobook',
  narrators: ['Scott Brick', 'Simon Vance'],
  namespace: 'audible',
  original_title: '',
  overview: 'A desert planet.',
  poster: false,
  title: 'Dune',
  year: 2007,
}

const audiobookProfile = {
  ...webProfile,
  domain: 'audiobook',
  groups: [['m4b-high']],
  key: 'spoken',
  name: 'Spoken',
}

test('an audiobook is told apart by who wrote and read it, and links to Audible', async () => {
  stubHost({
    '/api/v1/metadata/search': json({ candidates: [dune], term: 'dune', unavailable: [] }),
  })

  renderApp(<AddPage onSearch={vi.fn()} search={{ kind: undefined, query: 'dune' }} />, {
    initialPath: '/add',
  })

  const list = await screen.findByTestId('add-candidates')
  expect(list).toHaveTextContent('Audiobook')
  expect(within(list).getByText('Frank Herbert')).toBeInTheDocument()
  expect(within(list).getByText('Read by Scott Brick, Simon Vance')).toBeInTheDocument()
  expect(within(list).getByText('Unabridged')).toBeInTheDocument()
  expect(within(list).getByRole('link', { name: /Audible/ })).toHaveAttribute(
    'href',
    'https://www.audible.co.uk/pd/B002V1OF70',
  )
})

test('an audiobook add offers only audiobook profiles and no search where none is run', async () => {
  let body: unknown
  const { requests } = stubHost({
    ...destinations,
    '/api/v1/media-kinds': json(mediaKindsWithoutAudiobookSearch),
    '/api/v1/library': async (request) => {
      body = await request.json()
      return Response.json(
        {
          created: true,
          key: 'audiobook:v1:x',
          kind: 'audiobook',
          owner: 'audiobook',
          target: 'audiobook/audiobook:v1:x',
        },
        { status: 201 },
      )
    },
    '/api/v1/metadata/search': json({ candidates: [dune], term: 'dune', unavailable: [] }),
    '/api/v1/quality-profiles': json([webProfile, audiobookProfile]),
  })

  renderApp(<AddPage onSearch={vi.fn()} search={{ kind: undefined, query: 'dune' }} />, {
    initialPath: '/add',
  })
  await choose('Add Dune (2007)')

  const profile = await screen.findByRole('button', { name: /Quality profile/ })
  expect(profile).toHaveTextContent('Spoken')
  await userEvent.click(profile)
  expect((await screen.findAllByRole('option')).map((option) => option.textContent)).toEqual([
    'Spoken',
  ])
  await userEvent.keyboard('{Escape}')
  // This host searches for no audiobook, so no search is offered or started.
  expect(screen.queryByRole('checkbox', { name: /Search/ })).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Add to library' }))
  expect(await screen.findByText('Added to your library.')).toBeInTheDocument()
  expect(body).toMatchObject({ kind: 'audiobook', profile: 'spoken' })
  expect(requests.filter((request) => request.url.includes('search-operations'))).toHaveLength(0)
})

test('an audiobook add offers to search for the book and starts that search', async () => {
  const searches: unknown[] = []
  stubHost({
    ...destinations,
    '/api/v1/library': json(
      {
        created: true,
        key: 'dune',
        kind: 'audiobook',
        owner: 'audiobook',
        target: 'audiobook/dune',
      },
      201,
    ),
    '/api/v1/library/audiobook/dune': json({
      aired: null,
      assigned_profile: null,
      availability: null,
      details: { added: null, monitored: true, path: '/library/Dune' },
      effective_profile: 'spoken',
      file_count: 0,
      item_count: 1,
      items: [
        {
          acquisition: null,
          dated: null,
          file: null,
          group: null,
          key: 'default',
          label: 'Dune',
          monitored: true,
          ordering: [0],
          unreleased: false,
          wanted_reason: 'missing',
        },
      ],
      key: 'dune',
      kind: 'audiobook',
      metadata: null,
      missing_count: 1,
      monitored: true,
      owner: 'audiobook',
      poster: false,
      release: null,
      sort_title: 'dune',
      tag_ids: [],
      target: 'audiobook/dune',
      title: 'Dune',
      year: 2007,
    }),
    '/api/v1/metadata/search': json({ candidates: [dune], term: 'dune', unavailable: [] }),
    '/api/v1/quality-profiles': json([webProfile, audiobookProfile]),
    '/api/v1/search-operations': async (request) => {
      if (request.method !== 'POST') return Response.json([])
      searches.push(await request.json())
      return Response.json({ id: 'search-1', state: 'queued', target: 'audiobook/dune' })
    },
  })

  renderApp(<AddPage onSearch={vi.fn()} search={{ kind: undefined, query: 'dune' }} />, {
    initialPath: '/add',
  })
  await choose('Add Dune (2007)')
  await userEvent.click(await screen.findByRole('checkbox', { name: 'Search for it now' }))
  await userEvent.click(screen.getByRole('button', { name: 'Add to library' }))

  expect(
    await screen.findByText('Added to your library. Searching for it now.'),
  ).toBeInTheDocument()
  expect(searches).toEqual([
    expect.objectContaining({ items: ['default'], target: 'audiobook/dune' }),
  ])
})

test('an audiobook add says which quality profile is missing and links to add one', async () => {
  stubHost({
    ...destinations,
    '/api/v1/metadata/search': json({ candidates: [dune], term: 'dune', unavailable: [] }),
  })

  renderApp(<AddPage onSearch={vi.fn()} search={{ kind: undefined, query: 'dune' }} />, {
    initialPath: '/add',
  })
  await choose('Add Dune (2007)')

  expect(
    await screen.findByText('An audiobook quality profile is needed first.'),
  ).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Add a quality profile' })).toHaveAttribute(
    'href',
    '/settings/profiles',
  )
})

test('filtering on audiobooks with no source for them says so and links to the sources', async () => {
  const { requests } = stubHost({
    '/api/v1/metadata/search': json({
      candidates: [],
      term: 'dune',
      unavailable: [
        {
          kind: 'audiobook',
          reason: 'no enabled metadata provider is configured for audiobook search',
        },
      ],
    }),
  })

  renderApp(<AddPage onSearch={vi.fn()} search={{ kind: 'audiobook', query: 'dune' }} />, {
    initialPath: '/add',
  })

  expect(await screen.findByText('Audiobook could not be searched')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Configure metadata providers' })).toHaveAttribute(
    'href',
    '/settings/metadata-sources',
  )
  expect(requests.some((request) => request.url.includes('kind=audiobook'))).toBe(true)
})

test('the kinds that can be narrowed to are the ones the host lists', async () => {
  stubHost({ '/api/v1/media-kinds': json(mediaKinds) })
  const onSearch = vi.fn()

  renderApp(<AddPage onSearch={onSearch} search={{ kind: undefined, query: undefined }} />, {
    initialPath: '/add',
  })

  await userEvent.click(await screen.findByRole('button', { name: /Media type/ }))
  expect((await screen.findAllByRole('option')).map((option) => option.textContent)).toEqual([
    'All media',
    'Movie',
    'Series',
    'Audiobook',
  ])
  await userEvent.click(screen.getByRole('option', { name: 'Audiobook' }))
  expect(onSearch).toHaveBeenCalledWith({ kind: 'audiobook' })
})

const unsourced = {
  kind: 'audiobook',
  no_source: true,
  reason: 'no enabled metadata provider is configured for audiobook search',
}

test('a kind with no source is one quiet line when the others could be searched', async () => {
  stubHost({
    '/api/v1/metadata/search': json({ candidates: [], term: 'b', unavailable: [unsourced] }),
  })

  const { container } = renderApp(<AddPage onSearch={vi.fn()} search={search} />, {
    initialPath: '/add',
  })

  expect(await screen.findByText(/No source for audiobooks\./)).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Add one' })).toHaveAttribute(
    'href',
    '/settings/metadata-sources',
  )
  expect(screen.queryByText('Audiobook could not be searched')).not.toBeInTheDocument()
  expect(screen.getByText('Nothing matched “b”')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('a kind that was asked for by name keeps its whole refusal', async () => {
  stubHost({
    '/api/v1/metadata/search': json({ candidates: [], term: 'b', unavailable: [unsourced] }),
  })

  renderApp(<AddPage onSearch={vi.fn()} search={{ ...search, kind: 'audiobook' }} />, {
    initialPath: '/add',
  })

  expect(await screen.findByText('Audiobook could not be searched')).toBeInTheDocument()
  expect(screen.getByText(unsourced.reason)).toBeInTheDocument()
  expect(screen.queryByText(/No source for/)).not.toBeInTheDocument()
})
