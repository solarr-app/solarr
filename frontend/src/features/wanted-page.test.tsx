import { QueryClient } from '@tanstack/react-query'
import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'
import { useState } from 'react'

import type { WantedSearch } from '../routing/state'
import { expectNoAccessibilityViolations } from '../test/axe'
import { mediaKinds, mediaKindsWithoutAudiobookSearch } from '../test/media-kinds'
import { renderApp } from '../test/render'
import { WantedPage } from './wanted-page'

/** Selection review and writes must retain item scope for missing files and upgrades. */
type Handler = (request: Request, url: URL) => Response | Promise<Response>

function stubHost(handlers: Readonly<Record<string, Handler>>): { requests: Request[] } {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      requests.push(request.clone())
      const url = new URL(request.url)
      const handler = handlers[url.pathname]
      if (url.pathname === '/api/v1/search-operations' && handler === undefined)
        return Promise.resolve(Response.json([]))
      if (handler === undefined)
        return Promise.resolve(Response.json({ detail: 'no route' }, { status: 404 }))
      return Promise.resolve(handler(request, url))
    }),
  )
  return { requests }
}

function json(body: unknown, status = 200): Handler {
  return () => Response.json(body, { status })
}

function sent(requests: readonly Request[], method: string, path: string): Request[] {
  return requests.filter(
    (request) => request.method === method && new URL(request.url).pathname === path,
  )
}

const wantedSearch: WantedSearch = {
  cutoffUnmet: false,
  kind: undefined,
  missingOnly: false,
  page: 1,
}

const series = 'tv/series:v1:W1sidHZkYiIsIjcwNzI2Il1d'
const movie = 'movie/movie:v1:W1sidG1kYiIsIjMyOTg2NSJdXQ'

function row(target: string, title: string, item: string, season: number | null) {
  const [owner = '', key = ''] = target.split('/', 2)
  return {
    dated: null,
    group:
      season === null
        ? null
        : {
            key: `season-${season}`,
            kind: 'season',
            label: `Season ${season}`,
            number: season,
            order: season,
          },
    item,
    key,
    kind: owner === 'movie' ? 'movie' : 'series',
    label: season === null ? title : item.toUpperCase(),
    name: null,
    owner,
    present: null,
    profile: 'web',
    reason: 'no file is present',
    target,
    title,
  }
}

type Row = ReturnType<typeof row>

function titled(items: readonly Row[]) {
  const first = items[0]!
  return {
    cutoff_unmet: 0,
    key: first.key,
    kind: first.kind,
    missing: items.length,
    only: items.length === 1 ? first : null,
    owner: first.owner,
    profile: 'web',
    profile_name: 'Web',
    target: first.target,
    title: first.title,
  }
}

function paged<T>(items: readonly T[], page = 1, pages = 1) {
  return { items, page, page_size: 50, pages, total: items.length }
}

/** Two seasons and a film: a series is searched by season, a film on its own. */
const episodes = [
  row(series, 'Babylon 5', 's01e01', 1),
  row(series, 'Babylon 5', 's01e02', 1),
  row(series, 'Babylon 5', 's02e01', 2),
]
const film = row(movie, 'Arrival', 'cut', null)
const titles = paged([titled(episodes), titled([film])])

function searchOperation(id: string, target: string, items: readonly string[]) {
  const [owner = '', key = ''] = target.split('/', 2)
  return {
    acquisition: null,
    cancel_requested: false,
    category: '',
    created: '2026-09-25T10:00:00Z',
    deadline: '2026-09-25T10:05:00Z',
    ended: null,
    id,
    items,
    key,
    late_acquisition: null,
    message: '',
    outcome: 'pending',
    owner,
    phase: 'queued',
    reused: false,
    started: null,
    state: 'queued',
    target,
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

/** The actions panel, so a control here is never confused with a page filter. */
function panel(): HTMLElement {
  return screen.getByRole('region', { name: 'Act on the selected titles' })
}

/** A host that starts every search it is asked for, unless `refuse` says otherwise. */
function searching(refuse: (items: readonly string[]) => string | null = () => null): Handler {
  let started = 0
  return async (request) => {
    if (request.method === 'GET') return Response.json([])
    const body = (await request.json()) as { items: string[]; target: string }
    const refusal = refuse(body.items)
    if (refusal !== null) return Response.json({ detail: refusal }, { status: 409 })
    started += 1
    return Response.json(searchOperation(`search-${started}`, body.target, body.items), {
      status: 202,
    })
  }
}

async function asked(requests: readonly Request[]): Promise<unknown[]> {
  return Promise.all(
    sent(requests, 'POST', '/api/v1/search-operations').map((request) => request.json()),
  )
}

test('a selection is reviewed, then each series is searched by season and each film alone', async () => {
  const { requests } = stubHost({
    '/api/v1/search-operations': searching(),
    '/api/v1/wanted': json(paged(episodes)),
    '/api/v1/wanted-titles': json(titles),
  })
  const { container } = renderApp(<WantedPage onSearch={() => {}} search={wantedSearch} />)

  // The reserved toolbar exposes no actions until something is selected.
  expect(await screen.findByTestId('wanted-rows')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Search selected' })).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('checkbox', { name: 'Select every title shown' }))
  expect(await screen.findByText('2 titles selected')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)

  await userEvent.click(within(panel()).getByRole('button', { name: 'Search selected' }))
  const review = within(screen.getByRole('dialog', { name: 'Act on the selected titles' }))
  expect(review.getByText('4 wanted items will be searched for')).toBeInTheDocument()
  expect(review.getAllByRole('listitem').map((item) => item.textContent)).toEqual([
    'Babylon 5 — 3',
    'Arrival — 1',
  ])
  // Reviewing sends nothing.
  expect(await asked(requests)).toEqual([])

  await userEvent.click(review.getByRole('button', { name: 'Search 2 titles' }))
  expect(await screen.findByText('3 searches started for 2 titles.')).toBeInTheDocument()
  expect(await asked(requests)).toEqual([
    { items: ['s02e01'], target: series },
    { items: ['s01e01', 's01e02'], target: series },
    { items: ['cut'], target: movie },
  ])
  // Every search started, so nothing is left to choose.
  expect(screen.queryByText('2 titles selected')).not.toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: 'Select Babylon 5' })).not.toBeChecked()
})

test('a refused title is named with the host reason, and the rest are still asked', async () => {
  const { requests } = stubHost({
    '/api/v1/search-operations': searching((items) =>
      items.includes('s02e01') ? 'no indexer is configured for tv' : null,
    ),
    '/api/v1/wanted': json(paged(episodes)),
    '/api/v1/wanted-titles': json(titles),
  })
  const { container } = renderApp(<WantedPage onSearch={() => {}} search={wantedSearch} />)

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Select every title shown' }))
  await userEvent.click(within(panel()).getByRole('button', { name: 'Search selected' }))
  await userEvent.click(screen.getByRole('button', { name: 'Search 2 titles' }))

  expect(await screen.findByText('1 search started for 2 titles.')).toBeInTheDocument()
  expect(screen.getByText('Babylon 5: no indexer is configured for tv')).toBeInTheDocument()
  // Only the refused title is left selected, to be tried again.
  expect(screen.getByText('1 title selected')).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: 'Select Babylon 5' })).toBeChecked()
  // The refusal is the series' own: its other season would be refused alike.
  expect(await asked(requests)).toEqual([
    { items: ['s02e01'], target: series },
    { items: ['cut'], target: movie },
  ])
  await expectNoAccessibilityViolations(container)
})

test('one press searches one title, for only what the list is narrowed to', async () => {
  const { requests } = stubHost({
    '/api/v1/search-operations': searching((items) =>
      items.includes('cut') ? 'no indexer is configured for movies' : null,
    ),
    '/api/v1/wanted': json(paged(episodes.slice(0, 2))),
    '/api/v1/wanted-titles': json(titles),
  })
  renderApp(<WantedPage onSearch={() => {}} search={{ ...wantedSearch, missingOnly: true }} />)

  await userEvent.click(
    await screen.findByRole('button', { name: 'Search for what Babylon 5 wants' }),
  )
  await waitFor(async () =>
    expect(await asked(requests)).toEqual([{ items: ['s01e01', 's01e02'], target: series }]),
  )
  const read = new URL(sent(requests, 'GET', '/api/v1/wanted')[0]!.url).searchParams
  expect([read.get('target'), read.get('missing_only')]).toEqual([series, 'true'])

  await userEvent.click(screen.getByRole('button', { name: 'Search for what Arrival wants' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('no indexer is configured for movies')
})

test('a title being searched for says so and is not asked again', async () => {
  const { requests } = stubHost({
    '/api/v1/search-operations': json([searchOperation('search-active', series, ['s01e01'])]),
    '/api/v1/wanted-titles': json(titles),
  })
  renderApp(<WantedPage onSearch={() => {}} search={wantedSearch} />)

  expect(
    await screen.findByRole('button', { name: 'Babylon 5 is being searched for' }),
  ).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Search for what Arrival wants' })).toBeEnabled()
  const statusRead = sent(requests, 'GET', '/api/v1/search-operations')[0]
  const status = new URL(statusRead?.url ?? '').searchParams
  expect(status.getAll('target').sort()).toEqual([movie, series])
  // Terminal outcomes still travel with each poll, so work that finishes
  // while this page is open can report how it ended.
  expect(Number(status.get('limit'))).toBeGreaterThan(1)
})

test('a selected search leaves out the seasons something is already searching', async () => {
  const { requests } = stubHost({
    '/api/v1/search-operations': async (request) =>
      request.method === 'GET'
        ? Response.json([searchOperation('search-active', series, ['s01e01'])])
        : Response.json(searchOperation('search-new', series, ['s02e01']), { status: 202 }),
    '/api/v1/wanted': json(paged(episodes)),
    '/api/v1/wanted-titles': json(titles),
  })
  renderApp(<WantedPage onSearch={() => {}} search={wantedSearch} />)

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Select Babylon 5' }))
  await userEvent.click(within(panel()).getByRole('button', { name: 'Search selected' }))
  await userEvent.click(screen.getByRole('button', { name: 'Search 1 title' }))
  expect(await screen.findByText('1 search started for 1 title.')).toBeInTheDocument()
  expect(await asked(requests)).toEqual([{ items: ['s02e01'], target: series }])
})

test('a title opens on its wanted items by season, each searchable, however many pages they take', async () => {
  const below = {
    ...episodes[1]!,
    present: {
      path: '/shows/b5/s01e02.mkv',
      quality: 'HDTV-720p',
      release_title: 'Babylon.5.S01E02',
      size: 1024,
      parts: [
        { path: '/shows/b5/s01e02.mkv', role: 'primary', size: 1024, position: 0, missing: false },
      ],
    },
    reason: 'the present HDTV-720p file is below the cutoff',
  }
  const { requests } = stubHost({
    '/api/v1/search-operations': searching(),
    '/api/v1/wanted': (_request, url) =>
      Response.json(
        url.searchParams.get('page') === '2'
          ? paged([episodes[2]], 2, 2)
          : paged([episodes[0], below], 1, 2),
      ),
    '/api/v1/wanted-titles': json(titles),
  })
  const { container } = renderApp(<WantedPage onSearch={() => {}} search={wantedSearch} />)

  // Nothing is read for a title nobody opened.
  const open = await screen.findByRole('button', { name: 'What Babylon 5 wants' })
  expect(sent(requests, 'GET', '/api/v1/wanted')).toHaveLength(0)
  await userEvent.click(open)
  // Newest first, as the title's own page lists them.
  const seasons = await screen.findAllByRole('heading', { name: /^Season/ })
  expect(seasons.map((heading) => heading.textContent)).toEqual([
    expect.stringContaining('Season 2'),
    expect.stringContaining('Season 1'),
  ])
  expect(seasons[1]).toHaveTextContent('1 missing · 1 below the cutoff')
  await userEvent.click(within(seasons[1]!).getByRole('button'))
  expect(await screen.findByText('S01E01')).toBeInTheDocument()
  expect(screen.getByText(/HDTV-720p file is below the cutoff/)).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)

  const statusReads = () =>
    sent(requests, 'GET', '/api/v1/search-operations').map((request) =>
      new URL(request.url).searchParams.getAll('target'),
    )
  const before = statusReads().length
  await userEvent.click(screen.getByRole('button', { name: /^Search .*Babylon 5 — Season 1/ }))
  await waitFor(async () =>
    expect(await asked(requests)).toEqual([{ items: ['s01e01', 's01e02'], target: series }]),
  )
  // The list's own status read spans every title on it, and is asked again at
  // once rather than at the next poll.
  await waitFor(() =>
    expect(statusReads().slice(before)).toContainEqual(expect.arrayContaining([movie, series])),
  )
})

test('a selection keeps titles on other pages and drops only ones a fresh read of their page no longer lists', async () => {
  const other = titled([row('tv/crusade', 'Crusade', 's01e01', 1)])
  let imported = false
  stubHost({
    '/api/v1/search-operations': searching(),
    '/api/v1/wanted': json(paged(episodes)),
    '/api/v1/wanted-titles': (_request, url) => {
      if (url.searchParams.get('page') === '2') return Response.json(paged([other], 2, 2))
      // Then the film was imported, and two episodes are left.
      const items = imported
        ? [{ ...titles.items[0]!, missing: 2 }]
        : [titles.items[0]!, titles.items[1]!]
      return Response.json(paged(items, 1, 2))
    },
  })
  function Harness() {
    const [search, setSearch] = useState(wantedSearch)
    return (
      <WantedPage
        onSearch={(next) => setSearch((current) => ({ ...current, ...next }))}
        search={search}
      />
    )
  }
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  renderApp(<Harness />, { queryClient })

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Select Babylon 5' }))
  await userEvent.click(screen.getByRole('checkbox', { name: 'Select Arrival' }))
  await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
  await userEvent.click(await screen.findByRole('checkbox', { name: 'Select Crusade' }))
  // A read of page two is no evidence about page one's rows.
  expect(screen.getByText('3 titles selected')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Previous page' }))
  await screen.findByRole('checkbox', { name: 'Select Babylon 5' })
  expect(screen.getByText('3 titles selected')).toBeInTheDocument()

  imported = true
  await act(() => queryClient.invalidateQueries({ queryKey: ['wanted'] }))

  // The refetched page one no longer lists the film, so only it leaves.
  await waitFor(() =>
    expect(screen.queryByRole('checkbox', { name: 'Select Arrival' })).not.toBeInTheDocument(),
  )
  expect(await screen.findByText('2 titles selected')).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: 'Select Babylon 5' })).toBeChecked()
  // What the review counts is what the host says now.
  await userEvent.click(within(panel()).getByRole('button', { name: 'Search selected' }))
  expect(await screen.findByText('Babylon 5 — 2')).toBeInTheDocument()
})

test('each row shows its poster thumbnail, single-episode subtitle, and wanted status pills', async () => {
  const dune = row('movie/dune', 'Dune', 'cut', null)
  const belowFilm = {
    ...dune,
    present: {
      path: '/movies/dune.mkv',
      quality: 'HDTV-720p',
      release_title: 'Dune.720p',
      size: 2048,
      parts: [
        { path: '/movies/dune.mkv', role: 'primary', size: 2048, position: 0, missing: false },
      ],
    },
    reason: 'the present HDTV-720p file is below the cutoff',
  }
  const singleEpisode = row('tv/crusade', 'Crusade', 's01e01', 1)
  stubHost({
    '/api/v1/search-operations': searching(),
    '/api/v1/wanted-titles': json(
      paged([
        { ...titled(episodes), cutoff_unmet: 1, missing: 2 },
        titled([film]),
        { ...titled([dune]), cutoff_unmet: 1, missing: 0, only: belowFilm },
        titled([singleEpisode]),
      ]),
    ),
  })
  const { container } = renderApp(<WantedPage onSearch={() => {}} search={wantedSearch} />)

  await screen.findByRole('link', { name: 'Babylon 5' })
  expect(screen.getByRole('img', { name: 'Babylon 5' })).toHaveAttribute(
    'src',
    expect.stringContaining('/api/v1/library/tv/'),
  )
  expect(screen.getByRole('img', { name: 'Arrival' })).toHaveAttribute(
    'src',
    expect.stringContaining('/api/v1/library/movie/'),
  )
  expect(screen.getByText('2 missing').closest('[data-tone]')).toHaveAttribute(
    'data-tone',
    'critical',
  )
  const noFilePills = screen.getAllByText('No file')
  expect(noFilePills).toHaveLength(2)
  for (const pill of noFilePills) {
    expect(pill.closest('[data-tone]')).toHaveAttribute('data-tone', 'critical')
  }
  const belowPills = screen.getAllByText('1 below the cutoff')
  expect(belowPills).toHaveLength(2)
  for (const pill of belowPills) {
    expect(pill.closest('[data-tone]')).toHaveAttribute('data-tone', 'attention')
  }
  // Single-episode series shows its episode label beneath the title.
  expect(screen.getByText('S01E01')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('a title the host never searches for offers no search and no place in a selection', async () => {
  const book = row('audiobook/audiobook:v1:W1siYXVkaWJsZSIsIkIwIl1d', 'Dune', 'default', null)
  const { requests } = stubHost({
    '/api/v1/media-kinds': json(mediaKindsWithoutAudiobookSearch),
    '/api/v1/search-operations': searching(),
    '/api/v1/wanted-titles': json(
      paged([titled([{ ...book, kind: 'audiobook' }]), titled([film])]),
    ),
  })
  renderApp(<WantedPage onSearch={() => {}} search={wantedSearch} />)

  expect(await screen.findByRole('link', { name: 'Dune' })).toBeInTheDocument()
  await waitFor(() =>
    expect(screen.queryByRole('button', { name: 'Search Dune' })).not.toBeInTheDocument(),
  )
  expect(screen.queryByRole('checkbox', { name: 'Select Dune' })).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: /^Search.*Arrival/ })).toBeInTheDocument()

  await userEvent.click(screen.getByRole('checkbox', { name: 'Select every title shown' }))
  expect(await screen.findByText('1 title selected')).toBeInTheDocument()
  await userEvent.click(within(panel()).getByRole('button', { name: 'Search selected' }))
  await userEvent.click(screen.getByRole('button', { name: /^Search 1 titles?$/ }))
  await waitFor(async () =>
    expect(await asked(requests)).toEqual([{ items: ['cut'], target: movie }]),
  )
})

test('movies and series stay filterable when the host’s kinds cannot be read', async () => {
  stubHost({
    '/api/v1/media-kinds': json({ detail: 'broken' }, 500),
    '/api/v1/wanted-titles': json(titles),
  })
  renderApp(<WantedPage onSearch={() => {}} search={wantedSearch} />)

  await userEvent.click(await screen.findByRole('button', { name: /Media type/ }))

  expect((await screen.findAllByRole('option')).map((option) => option.textContent)).toEqual([
    'All media',
    'Movie',
    'Series',
  ])
})

test('the kinds are offered in the host’s order', async () => {
  stubHost({
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/wanted-titles': json(titles),
  })
  renderApp(<WantedPage onSearch={() => {}} search={wantedSearch} />)

  await userEvent.click(await screen.findByRole('button', { name: /Media type/ }))
  await screen.findByRole('option', { name: 'Audiobook' })

  expect(screen.getAllByRole('option').map((option) => option.textContent)).toEqual([
    'All media',
    'Movie',
    'Series',
    'Audiobook',
  ])
})

test('a title ticked before the kinds were known is left out if nothing searches for it', async () => {
  const book = row('audiobook/audiobook:v1:W1siYXVkaWJsZSIsIkIwIl1d', 'Dune', 'default', null)
  let answerKinds: (response: Response) => void = () => {}
  const { requests } = stubHost({
    '/api/v1/media-kinds': () =>
      new Promise<Response>((resolve) => {
        answerKinds = resolve
      }),
    '/api/v1/search-operations': searching(),
    '/api/v1/wanted-titles': json(
      paged([titled([{ ...book, kind: 'audiobook' }]), titled([film])]),
    ),
  })
  renderApp(<WantedPage onSearch={() => {}} search={wantedSearch} />)

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Select every title shown' }))
  expect(await screen.findByText('2 titles selected')).toBeInTheDocument()
  answerKinds(Response.json(mediaKindsWithoutAudiobookSearch))

  expect(await screen.findByText('1 title selected')).toBeInTheDocument()
  await userEvent.click(within(panel()).getByRole('button', { name: 'Search selected' }))
  await userEvent.click(screen.getByRole('button', { name: /^Search 1 titles?$/ }))
  await waitFor(async () =>
    expect(await asked(requests)).toEqual([{ items: ['cut'], target: movie }]),
  )
})
