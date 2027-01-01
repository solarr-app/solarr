import { QueryClient } from '@tanstack/react-query'
import { useLocation } from '@tanstack/react-router'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, expect, expectTypeOf, test, vi } from 'vite-plus/test'

import { noPageViews, type ViewFieldId } from '../api/queries'
import { validateLibrarySearch } from '../routing/library-return'
import { resolveLibrary } from '../routing/remembered'
import { hiddenLibraryColumns, type LibrarySearch, type LibraryView } from '../routing/state'
import { expectNoAccessibilityViolations } from '../test/axe'
import { setMedia } from '../test/media'
import { mediaKinds, mediaKindsWithoutAudiobooks } from '../test/media-kinds'
import { renderApp, sessionFor } from '../test/render'
import { narrowDataQuery } from '../ui'
import type { LibraryFieldId } from './library-fields'
import { LibraryPage } from './library-page'
import { TagFilter } from './tag-filter'

/**
 * The library's three layouts and its ordering.
 *
 * The layout, the columns and the order are URL state, so every assertion here
 * is either "the page asked for this state" or "given this state the page draws
 * that" — which together are the round trip a shared link has to survive.
 *
 * Every order is the host's, over the whole library: the page offers a
 * field as a sort only where the host's catalog says it can order by it.
 */

type Bodies = Readonly<
  Record<string, object | ((request: Request) => Response | Promise<Response>)>
>

/** The host's Library catalog, as a running host answers it. */
function field(id: string, format: string, descendingFirst = false, sortable = true) {
  return { descending_first: descendingFirst, filterable: false, format, id, sortable }
}

const catalog = [
  field('title', 'text'),
  field('year', 'year'),
  field('kind', 'kind'),
  field('items', 'count', true),
  field('files', 'count', true),
  field('missing', 'count', true),
  // Not sortable here, so the page must not offer it: the catalog decides.
  field('monitored', 'flag', false, false),
  field('size', 'bytes', true),
  field('profile', 'text'),
  field('status', 'text'),
  field('network', 'text'),
  field('release', 'date'),
  field('aired', 'date', true),
  field('rating', 'rating', true),
  field('path', 'path'),
  field('added', 'instant', true),
  // A field this client has no words for is left out, not drawn bare.
  field('colour', 'text'),
]

function stubHost(bodies: Bodies): { paths: string[] } {
  const paths: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const url = new URL(request.url)
      paths.push(url.pathname + url.search)
      const all: Bodies = {
        '/api/v1/library/fields': catalog,
        '/api/v1/media-kinds': mediaKindsWithoutAudiobooks,
        ...bodies,
      }
      const body = all[url.pathname]
      if (body === undefined)
        return Promise.resolve(Response.json({ detail: 'no' }, { status: 404 }))
      return Promise.resolve(typeof body === 'function' ? body(request) : Response.json(body))
    }),
  )
  return { paths }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

const librarySearch: LibrarySearch = {
  descending: false,
  kind: undefined,
  monitored: undefined,
  query: undefined,
  sort: 'title',
}

/** Years that invert the host's title order, so a page order is visible as one. */
function row(key: string, title: string, year: number, poster: boolean) {
  return {
    details: null,
    file_count: 1,
    item_count: 3,
    key,
    kind: poster ? 'movie' : 'series',
    missing_count: 2,
    monitored: true,
    owner: poster ? 'movie' : 'tv',
    poster,
    target: `${poster ? 'movie' : 'tv'}/${key}`,
    title,
    year,
    size_on_disk: 4_831_838_208,
    quality_profile: 'HD-1080p',
    status: poster ? 'Released' : 'Ended',
    network: poster ? 'Lava Bear Films' : 'PTEN',
    release: poster ? null : '2999-01-01',
    last_aired: poster ? '2016-11-11' : '1998-11-25',
    rating: poster ? 7.9 : null,
  }
}

/** One page of a library with four pages behind it, which is the honest case. */
const library = {
  items: [row('arrival', 'Arrival', 2016, true), row('babylon-5', 'Babylon 5', 1994, false)],
  page: 1,
  page_size: 50,
  pages: 4,
  total: 175,
}

const onePage = { ...library, pages: 1, total: 2 }

test('the library layout is a URL choice, so a link reproduces the view it was sent from', async () => {
  const { paths } = stubHost({ '/api/v1/library': library })
  const onSearch = vi.fn()
  const user = userEvent.setup()
  function StatefulLibrary() {
    const [search, setSearch] = useState<LibrarySearch>({ ...librarySearch, view: 'list' })
    return (
      <LibraryPage
        onSearch={(next) => {
          onSearch(next)
          setSearch((previous) => ({ ...previous, ...next }))
        }}
        search={search}
      />
    )
  }

  const { container } = renderApp(<StatefulLibrary />)

  await screen.findByText('Arrival')
  expect(screen.getByTestId('library-targets')).toBeInTheDocument()
  const reads = paths.filter((path) => path.startsWith('/api/v1/library?')).length

  await user.click(screen.getByRole('radio', { name: 'Posters' }))
  // The layout is not a new question, so the loaded rows are only redrawn.
  expect(onSearch).toHaveBeenCalledWith({ view: 'poster' })
  await screen.findByText('Arrival')
  expect(screen.getByTestId('library-targets-posters')).toBeInTheDocument()
  expect(screen.queryByTestId('library-targets')).toBeNull()

  // A layout redraws the cached host page.
  await user.click(screen.getByRole('radio', { name: 'Table' }))
  await screen.findByRole('columnheader', { name: /Year/ })
  expect(paths.filter((path) => path.startsWith('/api/v1/library?'))).toHaveLength(reads)
  await expectNoAccessibilityViolations(container)
})

test('a link that names no layout opens the library on its posters', async () => {
  // The library is the home, and like Sonarr's and Radarr's indexes it opens
  // on cover art; rows and the table stay one choice away.
  stubHost({ '/api/v1/library': library })

  renderApp(<LibraryPage onSearch={vi.fn()} search={librarySearch} />)

  await screen.findByText('Arrival')
  expect(screen.getByTestId('library-targets-posters')).toBeInTheDocument()
  expect(screen.queryByTestId('library-targets')).toBeNull()
  expect(screen.getByRole('radio', { name: 'Posters' })).toBeChecked()
})

/**
 * A library of two host pages that answers the page it is asked for, and
 * refuses the second while `refuse` holds.
 */
function stubTwoPages(refuse = { current: false }) {
  const pages: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const url = new URL(request.url)
      if (url.pathname === '/api/v1/library/fields') return Response.json(catalog)
      if (url.pathname === '/api/v1/media-kinds') return Response.json(mediaKindsWithoutAudiobooks)
      if (url.pathname !== '/api/v1/library')
        return Response.json({ detail: 'no' }, { status: 404 })
      const page = url.searchParams.get('page') ?? '1'
      pages.push(page)
      if (page === '2' && refuse.current) return Response.json({ detail: 'busy' }, { status: 503 })
      return Response.json(
        page === '1'
          ? { ...library, pages: 2, total: 3 }
          : {
              items: [row('contact', 'Contact', 1997, true)],
              page: 2,
              page_size: 50,
              pages: 2,
              total: 3,
            },
      )
    }),
  )
  return { pages }
}

test('the library scrolls on into the next host page instead of paging', async () => {
  const { pages } = stubTwoPages()
  const user = userEvent.setup()

  renderApp(<LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, view: 'list' }} />)

  await screen.findByText('Arrival')
  // No page control: the end of the list asks for more, keyboard path included.
  expect(screen.queryByRole('navigation', { name: /page/i })).toBeNull()
  expect(screen.queryByText('Contact')).toBeNull()
  await user.click(screen.getByRole('button', { name: 'Show more titles' }))

  await screen.findByText('Contact')
  // The second page is appended under the first, in the host's order.
  const titles = within(screen.getByTestId('library-targets'))
    .getAllByRole('link', { name: /Arrival|Babylon 5|Contact/ })
    .map((link) => link.textContent)
  expect(titles).toEqual(['Arrival', 'Babylon 5', 'Contact'])
  expect(screen.getByText('3 titles')).toBeInTheDocument()
  // The last page leaves nothing more to ask for, says so, and keeps the
  // keyboard reader there rather than dropping focus to the document.
  expect(screen.queryByRole('button', { name: 'Show more titles' })).toBeNull()
  const end = screen.getByText('All 3 titles are shown')
  await waitFor(() => expect(end).toHaveFocus())
  expect(pages).toEqual(['1', '2'])
})

test('reaching the end of the list loads the next page before the reader asks', async () => {
  const { pages } = stubTwoPages()
  const seen: IntersectionObserverCallback[] = []
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      constructor(callback: IntersectionObserverCallback) {
        seen.push(callback)
      }
      observe() {}
      disconnect() {}
    },
  )

  renderApp(<LibraryPage onSearch={vi.fn()} search={librarySearch} />)

  await screen.findByText('Arrival')
  await waitFor(() => expect(seen).toHaveLength(1))
  seen[0]?.([{ isIntersecting: true } as IntersectionObserverEntry], {} as IntersectionObserver)

  await screen.findByText('Contact')
  expect(pages).toEqual(['1', '2'])
})

test('a refetch of the loaded rows is never cut short by the next page', async () => {
  // Asking for the next page cancels a refetch in flight, and the refetch is
  // what carries an edit just made on a title: the end waits for it instead.
  const held: { release: (() => void) | null } = { release: null }
  let reads = 0
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const url = new URL(request.url)
      if (url.pathname === '/api/v1/library/fields') return Response.json(catalog)
      if (url.pathname === '/api/v1/media-kinds') return Response.json(mediaKindsWithoutAudiobooks)
      if (url.pathname !== '/api/v1/library')
        return Response.json({ detail: 'no' }, { status: 404 })
      reads += 1
      if (reads === 2) await new Promise<void>((resolve) => (held.release = resolve))
      return Response.json({ ...library, pages: 2, total: 3 })
    }),
  )
  const watching = new Set<object>()
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      observe() {
        watching.add(this)
      }
      disconnect() {
        watching.delete(this)
      }
    },
  )
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

  renderApp(<LibraryPage onSearch={vi.fn()} search={librarySearch} />, { queryClient })

  await screen.findByText('Arrival')
  await waitFor(() => expect(watching.size).toBe(1))
  void queryClient.invalidateQueries({ queryKey: ['library'] })
  await waitFor(() => expect(held.release).not.toBeNull())
  // While the loaded rows are read again the end is not watched.
  expect(watching.size).toBe(0)

  held.release?.()
  await waitFor(() => expect(watching.size).toBe(1))
})

test('a next page the host refuses keeps the loaded rows and offers the retry', async () => {
  const refuse = { current: true }
  const { pages } = stubTwoPages(refuse)
  const user = userEvent.setup()

  renderApp(<LibraryPage onSearch={vi.fn()} search={librarySearch} />)

  await screen.findByText('Arrival')
  await user.click(screen.getByRole('button', { name: 'Show more titles' }))
  await screen.findByText('More titles could not be loaded.')
  expect(screen.getByText('Arrival')).toBeInTheDocument()

  refuse.current = false
  await user.click(
    within(screen.getByTestId('library-more')).getByRole('button', { name: 'Try again' }),
  )
  await screen.findByText('Contact')
  expect(screen.queryByText('More titles could not be loaded.')).toBeNull()
  expect(pages.filter((page) => page === '2').length).toBeGreaterThanOrEqual(2)
})

/** A signed-in reader whose account remembers `layout` for the Library (ADR-0068). */
function withDefault(layout: LibraryView | null, role: 'admin' | 'viewer' = 'admin') {
  return { ...sessionFor(role), preferences: { libraryLayout: layout } }
}

/** The library page wired to its own URL state, as the route wires it. */
function RoutedLibrary({ initial }: Readonly<{ initial: LibrarySearch }>) {
  const [search, setSearch] = useState<LibrarySearch>(initial)
  return (
    <LibraryPage
      onSearch={(next) => setSearch((previous) => ({ ...previous, ...next }))}
      search={search}
    />
  )
}

const noViews = {
  list: { facts: null },
  poster: { facts: null, size: null },
  table: { columns: null },
}

afterEach(() => {
  sessionStorage.clear()
})

test('the page draws the layout it is given and saves nothing by itself', async () => {
  const { paths } = stubHost({ '/api/v1/library': library })

  renderApp(<LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, view: 'list' }} />, {
    session: withDefault('table'),
  })

  await screen.findByText('Arrival')
  expect(screen.getByTestId('library-targets')).toBeInTheDocument()
  expect(screen.queryByTestId('library-targets-table')).toBeNull()
  expect(paths.some((path) => path.startsWith('/api/v1/session/preferences'))).toBe(false)
})

test('a session with no preferences to keep still switches layout', async () => {
  // An API-key session has no account to remember a layout in.
  stubHost({ '/api/v1/library': library })
  const user = userEvent.setup()

  renderApp(<RoutedLibrary initial={librarySearch} />, {
    session: { ...sessionFor('admin'), preferences: null, principal: 'api_key', user: null },
  })

  await screen.findByTestId('library-targets-posters')
  await user.click(screen.getByRole('radio', { name: 'Table' }))
  await screen.findByTestId('library-targets-table')
})

const emptyLibrary = { items: [], page: 1, page_size: 50, pages: 1, total: 0 }

test('an empty library with nothing narrowing it invites the first add', async () => {
  stubHost({ '/api/v1/library': emptyLibrary })

  const { container } = renderApp(<LibraryPage onSearch={vi.fn()} search={librarySearch} />)

  expect(await screen.findByText('Nothing in the library yet')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Add a title' })).toHaveAttribute(
    'href',
    expect.stringMatching(/^\/discover(\?|$)/),
  )
  expect(screen.queryByText('No titles match this view.')).toBeNull()
  await expectNoAccessibilityViolations(container)
})

test('a viewer is not invited to add, and selects nothing in a library it cannot edit', async () => {
  stubHost({ '/api/v1/library': emptyLibrary })
  const empty = renderApp(<LibraryPage onSearch={vi.fn()} search={librarySearch} />, {
    session: sessionFor('viewer'),
  })
  expect(await screen.findByText('Nothing in the library yet')).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Add a title' })).toBeNull()
  empty.unmount()

  stubHost({ '/api/v1/library': onePage })
  const { container } = renderApp(
    <LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, view: 'table' }} />,
    { session: sessionFor('viewer') },
  )
  expect(await screen.findByText('Arrival')).toBeInTheDocument()
  // The filters stay; the selection that feeds bulk edits does not.
  expect(screen.getByRole('button', { name: /Any files/ })).toBeVisible()
  expect(screen.queryByRole('checkbox')).toBeNull()
  await expectNoAccessibilityViolations(container)
})

test('an empty filtered view says nothing matched and offers no add', async () => {
  stubHost({ '/api/v1/library': emptyLibrary })

  renderApp(<LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, missingOnly: true }} />)

  expect(await screen.findByText('No titles match this view.')).toBeInTheDocument()
  expect(screen.queryByText('Nothing in the library yet')).toBeNull()
  expect(screen.queryByRole('link', { name: 'Add a title' })).toBeNull()
})

test('a title that is one item says whether it is here, without counting to one', async () => {
  const single = { file_count: 1, item_count: 1, missing_count: 0 }
  stubHost({
    '/api/v1/library': {
      ...onePage,
      items: [
        { ...row('arrival', 'Arrival', 2016, true), ...single },
        { ...row('dune', 'Dune (2021)', 2021, true), ...single, file_count: 0, missing_count: 1 },
      ],
    },
  })
  renderApp(<LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, view: 'poster' }} />, {
    session: withViews({ posterFacts: ['kind', 'files', 'missing'] }),
  })

  const cards = await screen.findByTestId('library-targets-posters')
  const [here, missing] = [...cards.children] as HTMLElement[]
  expect(here).toHaveTextContent('Has a file')
  expect(missing).toHaveTextContent('Missing')
  expect(cards.textContent).not.toMatch(/1 item|of 1|1 missing|No file/)
  // The title that states its year is not given it twice.
  expect(within(missing as HTMLElement).queryByText('2021')).toBeNull()
})

test('a poster card carries the counts the list carries, artwork or no artwork', async () => {
  const [watched, other] = library.items
  stubHost({
    '/api/v1/library': { ...library, items: [{ ...watched, monitored: false }, other] },
  })

  renderApp(<LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, view: 'poster' }} />)

  const cards = await screen.findByTestId('library-targets-posters')
  expect(cards.children).toHaveLength(2)
  const [arrival, babylon] = [...cards.children] as HTMLElement[]

  // The row this host has artwork for draws it, from this host and no other.
  expect(
    within(arrival as HTMLElement)
      .getByAltText('Arrival')
      .getAttribute('src'),
  ).toBe(`${globalThis.location.origin}/api/v1/library/movie/arrival/poster`)
  // The row it has none for is still a named tile, not an anonymous rectangle.
  const titled = babylon as HTMLElement
  expect(within(titled).queryByAltText('Babylon 5')).toBeNull()
  expect(within(titled).getByRole('link', { name: 'Babylon 5' })).toBeInTheDocument()
  // The year leads the facts, never a wrapped line of the title; extra facts
  // stay off by default so poster cards stay scannable.
  expect(titled.querySelector('[data-row-facts]')?.textContent).toBe('1994')
  expect(titled).not.toHaveTextContent('3 items')
  expect(titled).not.toHaveTextContent('1 of 3 with files')
  expect(titled).not.toHaveTextContent('2 missing')
  // Being watched is what a title here is; a word says only when it is not.
  expect(titled).not.toHaveTextContent('onitored')
  expect(arrival).toHaveTextContent('Not monitored')
  // The art fills the card, and selection sits over the art, not beside it.
  const art = titled.querySelector('[data-poster]')
  expect(art).toHaveClass('w-full')
  // The art opens the title too, for the pointer; the written title stays the
  // one link a keyboard or screen reader meets, and the box is not inside it.
  const artLink = art?.closest('a')
  expect(artLink?.getAttribute('href')).toBe(
    within(titled).getByRole('link', { name: 'Babylon 5' }).getAttribute('href'),
  )
  expect(artLink).toHaveAttribute('tabindex', '-1')
  expect(artLink).toHaveAttribute('aria-hidden', 'true')
  const checkbox = within(titled).getByRole('checkbox', { name: /Babylon 5/ })
  expect(artLink).not.toContainElement(checkbox)
  expect(artLink?.parentElement).toContainElement(checkbox)
  // Facts carry no separator elements of their own to dangle at a line end.
  expect(titled.querySelector('[data-row-facts]')?.textContent).not.toContain('·')
})

test('tag filters are host filters, use repeated IDs, and reset paging', async () => {
  const { paths } = stubHost({
    '/api/v1/library': library,
    '/api/v1/tags': [
      { id: 1, label: 'Kids' },
      { id: 7, label: 'Kids' },
    ],
  })
  const onSearch = vi.fn()
  const user = userEvent.setup()
  renderApp(<LibraryPage onSearch={onSearch} search={{ ...librarySearch, tagIds: [1, 7] }} />)

  await user.click(await screen.findByRole('button', { name: 'Tags: 2 selected' }))
  expect(await screen.findByRole('checkbox', { name: 'Kids (#1)' })).toBeChecked()
  expect(screen.getByRole('checkbox', { name: 'Kids (#7)' })).toBeChecked()
  const request = paths.find((path) => path.startsWith('/api/v1/library?')) ?? ''
  expect(request).toContain('tag_id=1')
  expect(request).toContain('tag_id=7')

  await user.click(screen.getByRole('checkbox', { name: 'Kids (#7)' }))
  expect(onSearch).toHaveBeenCalledWith({ tagIds: [1] })
})

test('tags stay behind one button that names the one chosen and finds one by name', async () => {
  const many = Array.from({ length: 12 }, (_, index) => ({
    id: index + 1,
    label: `Tag ${index + 1}`,
  }))
  stubHost({ '/api/v1/library': library, '/api/v1/tags': many })
  const onSearch = vi.fn()
  const user = userEvent.setup()
  renderApp(<LibraryPage onSearch={onSearch} search={{ ...librarySearch, tagIds: [3] }} />)

  const button = await screen.findByRole('button', { name: 'Tags: Tag 3' })
  expect(screen.queryByRole('checkbox', { name: 'Tag 3' })).toBeNull()
  await user.click(button)
  await user.type(await screen.findByRole('searchbox', { name: 'Find a tag' }), 'TAG 12')
  expect(screen.queryByRole('checkbox', { name: 'Tag 3' })).toBeNull()
  await user.click(screen.getByRole('checkbox', { name: 'Tag 12' }))
  expect(onSearch).toHaveBeenCalledWith({ tagIds: [3, 12] })

  await user.type(screen.getByRole('searchbox', { name: 'Find a tag' }), 'x')
  expect(screen.getByRole('status')).toHaveTextContent('No tag has this in its name.')
})

test('finding one of two tags with the same name keeps what tells them apart', async () => {
  const many = Array.from({ length: 12 }, (_, index) => ({
    id: index + 1,
    label: index < 2 ? 'Kids' : `Tag ${index + 1}`,
  }))
  stubHost({ '/api/v1/library': library, '/api/v1/tags': many })
  const user = userEvent.setup()
  renderApp(<LibraryPage onSearch={vi.fn()} search={librarySearch} />)
  await user.click(await screen.findByRole('button', { name: 'Tags' }))
  await user.type(await screen.findByRole('searchbox', { name: 'Find a tag' }), '#2')
  expect(screen.getByRole('checkbox', { name: 'Kids (#2)' })).toBeVisible()
  expect(screen.queryByRole('checkbox', { name: /#1/ })).toBeNull()
})

test('retrying a failed tags read keeps the open list, and clearing a stale tag keeps focus', async () => {
  const user = userEvent.setup()
  function Failing() {
    const [retried, setRetried] = useState(false)
    const refetch = vi.fn(() => setRetried(true))
    const error = retried ? null : new Error('down')
    return (
      <TagFilter
        onChange={vi.fn()}
        selected={[]}
        tags={{ data: undefined, error, isPending: retried, refetch }}
      />
    )
  }
  const { unmount } = renderApp(<Failing />)
  await user.click(await screen.findByRole('button', { name: 'Tags' }))
  await user.click(await screen.findByRole('button', { name: /retry|try again/i }))
  expect(screen.queryByRole('alert')).toBeNull()
  expect(screen.getByRole('dialog')).toBeVisible()
  unmount()

  function Stale() {
    const [selected, setSelected] = useState<readonly number[]>([999])
    return (
      <TagFilter
        onChange={setSelected}
        selected={selected}
        tags={{ data: [], error: null, isPending: false, refetch: vi.fn() }}
      />
    )
  }
  renderApp(<Stale />)
  await user.click(await screen.findByRole('button', { name: 'Tags: 1 selected' }))
  const clear = await screen.findByRole('button', { name: 'Clear tag filter' })
  await user.click(clear)
  expect(clear).toHaveAttribute('aria-disabled', 'true')
  expect(clear).toHaveFocus()
})

test('a short tag list has no find field, and a host without tags has no tag button', async () => {
  const user = userEvent.setup()
  stubHost({ '/api/v1/library': library, '/api/v1/tags': [{ id: 1, label: 'Kids' }] })
  const { unmount } = renderApp(<LibraryPage onSearch={vi.fn()} search={librarySearch} />)
  await user.click(await screen.findByRole('button', { name: 'Tags' }))
  expect(await screen.findByRole('checkbox', { name: 'Kids' })).not.toBeChecked()
  expect(screen.getByRole('dialog', { name: 'Titles with any of these tags' })).toBeVisible()
  expect(screen.queryByRole('searchbox', { name: 'Find a tag' })).toBeNull()
  unmount()

  const { paths } = stubHost({ '/api/v1/library': library, '/api/v1/tags': [] })
  renderApp(<LibraryPage onSearch={vi.fn()} search={librarySearch} />)
  await waitFor(() => expect(paths).toContain('/api/v1/tags'))
  await screen.findByText('Babylon 5')
  expect(screen.queryByRole('button', { name: /^Tags/ })).toBeNull()
})

test('an unknown tag URL reports the host error and still offers a clear recovery', async () => {
  stubHost({
    '/api/v1/library': (request) => {
      const ids = new URL(request.url).searchParams.getAll('tag_id')
      return ids.includes('999')
        ? Response.json({ detail: 'unknown tag ids: 999' }, { status: 422 })
        : Response.json(library)
    },
    '/api/v1/tags': [{ id: 1, label: 'Known' }],
  })
  const onSearch = vi.fn()
  const user = userEvent.setup()
  renderApp(<LibraryPage onSearch={onSearch} search={{ ...librarySearch, tagIds: [999] }} />)

  expect(await screen.findByRole('alert')).toHaveTextContent('unknown tag ids: 999')
  await user.click(screen.getByRole('button', { name: 'Tags: 1 selected' }))
  await user.click(await screen.findByRole('button', { name: 'Clear tag filter' }))
  expect(onSearch).toHaveBeenCalledWith({ tagIds: [] })
})

test('the table orders by title through the host, and says the order is the whole library', async () => {
  const { paths } = stubHost({ '/api/v1/library': library })
  const onSearch = vi.fn()
  const user = userEvent.setup()

  const { container } = renderApp(
    <LibraryPage onSearch={onSearch} search={{ ...librarySearch, view: 'table' }} />,
  )

  await screen.findByText('Arrival')
  const table = screen.getByTestId('library-targets-table')
  const title = within(table).getByRole('columnheader', { name: /Title/ })
  expect(title).toHaveAttribute('aria-sort', 'ascending')
  // Whole-library order is the default and needs no caveat; the one line above
  // the table says what is in force.
  expect(title).not.toHaveTextContent('*')
  expect(screen.getByText('Sorted by title')).toBeInTheDocument()
  expect(screen.getByText('175 titles')).toBeInTheDocument()

  await user.click(within(title).getByRole('button'))
  // A second press reverses the host's order.
  expect(onSearch).toHaveBeenCalledWith({ descending: true, sort: 'title' })
  expect(paths.some((path) => path.includes('sort=title'))).toBe(true)

  await expectNoAccessibilityViolations(container)
})

test('every header and order choice is a whole-library sort the host catalog offers', async () => {
  const { paths } = stubHost({ '/api/v1/library': library })
  const onSearch = vi.fn()
  const user = userEvent.setup()

  const { container } = renderApp(
    <LibraryPage onSearch={onSearch} search={{ ...librarySearch, view: 'table' }} />,
  )

  await screen.findByText('Arrival')
  // No page-only order and no `*` note remain (R06).
  expect(screen.queryByText(/this page only/)).toBeNull()
  const year = screen.getByRole('columnheader', { name: /Year/ })
  expect(year).not.toHaveTextContent('*')
  await user.click(within(year).getByRole('button'))
  // A new column starts ascending, or where the catalog says the field starts.
  expect(onSearch).toHaveBeenLastCalledWith({ descending: false, sort: 'year' })
  await user.click(
    within(screen.getByRole('columnheader', { name: /Missing/ })).getByRole('button'),
  )
  expect(onSearch).toHaveBeenLastCalledWith({ descending: true, sort: 'missing' })
  // The catalog says monitoring cannot order the library, so its header is plain.
  expect(
    within(screen.getByRole('columnheader', { name: /Monitoring/ })).queryByRole('button'),
  ).toBeNull()

  // The order choice lists exactly the catalog's sortable fields for this tab.
  await user.click(screen.getByRole('button', { name: /Order/ }))
  const options = (await screen.findAllByRole('option')).map((one) => one.textContent)
  expect(options).toEqual([
    'Title',
    'Year',
    'Items',
    'Files',
    'Missing',
    'Size on disk',
    'Quality profile',
    'Status',
    'Network or studio',
    'Release or next airing',
    'Last aired or released',
    'Rating',
    'Path',
    'Added',
  ])
  await user.click(screen.getByRole('option', { name: 'Size on disk' }))
  expect(onSearch).toHaveBeenLastCalledWith({ descending: true, sort: 'size' })
  expect(paths.filter((path) => path === '/api/v1/library/fields')).toHaveLength(1)

  await expectNoAccessibilityViolations(container)
})

/** A reader whose account saved these view options (ADR-0062). */
function withViews(
  views: Partial<NonNullable<ReturnType<typeof sessionFor>['preferences']>['libraryViews']>,
) {
  return {
    ...sessionFor('admin'),
    preferences: {
      libraryLayout: null,
      libraryViews: {
        listFacts: null,
        posterFacts: null,
        posterSize: null,
        tableColumns: null,
        ...views,
      },
    },
  }
}

/**
 * A host that keeps the account's document: each PATCH is merged as RFC 7386
 * says and answered whole, so the page redraws from what the host saved.
 */
function stubSavingHost() {
  let document: Record<string, unknown> = {
    library: { default_layout: null, views: structuredClone(noViews), views_by_kind: {} },
    version: 1,
  }
  const merge = (target: unknown, patch: unknown): unknown => {
    if (patch === null || typeof patch !== 'object' || Array.isArray(patch)) return patch
    const result: Record<string, unknown> =
      target !== null && typeof target === 'object' && !Array.isArray(target)
        ? { ...(target as Record<string, unknown>) }
        : {}
    for (const [key, value] of Object.entries(patch)) {
      result[key] = value === null ? null : merge(result[key], value)
    }
    return result
  }
  const saved: unknown[] = []
  stubHost({
    '/api/v1/library': library,
    '/api/v1/session/preferences': async (request: Request) => {
      const patch = (await request.json()) as {
        library?: { views_by_kind?: Record<string, unknown> }
      }
      saved.push(patch)
      const nextViewsByKind = {
        ...((document.library as Record<string, unknown>).views_by_kind as Record<string, unknown>),
      }
      if (patch.library?.views_by_kind !== undefined) {
        for (const [kind, value] of Object.entries(patch.library.views_by_kind)) {
          nextViewsByKind[kind] = merge(nextViewsByKind[kind] ?? structuredClone(noViews), value)
        }
      }
      document = {
        ...(merge(document, patch) as Record<string, unknown>),
        library: {
          ...((merge(document, patch) as Record<string, unknown>).library as Record<
            string,
            unknown
          >),
          views_by_kind: nextViewsByKind,
        },
      }
      return Response.json(document)
    },
  })
  return { saved }
}

function headers(): string[] {
  return (
    screen
      // Hidden too: the open Options popover hides the page from the accessibility tree.
      .getAllByRole('columnheader', { hidden: true })
      .map((header) => (header.textContent ?? '').replace(/[▲▼↕]/gu, ''))
      .filter((text) => text !== 'Selected')
  )
}

test('table Options show, hide and reorder columns by keyboard, saving only the columns', async () => {
  const { saved } = stubSavingHost()
  const user = userEvent.setup()
  const { container } = renderApp(
    <LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, view: 'table' }} />,
  )
  await screen.findByText('Arrival')
  expect(headers()).toEqual(['Title', 'Year', 'Items', 'Files', 'Missing', 'Monitoring'])

  // One Options control, at the toolbar's trailing edge.
  await user.click(screen.getByRole('button', { name: 'Options' }))
  const options = await screen.findByRole('dialog', { name: 'Table options' })
  // The title is always drawn, so it is not a choice.
  expect(within(options).queryByRole('checkbox', { name: 'Title' })).toBeNull()
  await user.click(within(options).getByRole('checkbox', { name: 'Size on disk' }))
  await waitFor(() => expect(headers()).toContain('Size on disk'))
  expect(saved).toEqual([
    {
      library: {
        views_by_kind: {
          movie: {
            table: { columns: ['year', 'items', 'files', 'missing', 'monitored', 'size'] },
          },
        },
      },
    },
  ])
  expect(screen.getAllByRole('cell', { hidden: true, name: '4.5GB' })).toHaveLength(2)

  await user.click(within(options).getByRole('checkbox', { name: 'Year' }))
  await waitFor(() => expect(headers()).not.toContain('Year'))

  // Reordering is a keyboard path: Up moves the field, and focus stays with it.
  const up = within(options).getByRole('button', { name: 'Move Size on disk up' })
  up.focus()
  await user.keyboard('{Enter}')
  await waitFor(() =>
    expect(headers()).toEqual(['Title', 'Items', 'Files', 'Missing', 'Size on disk', 'Monitoring']),
  )
  expect(within(options).getByRole('button', { name: 'Move Size on disk up' })).toHaveFocus()
  await user.keyboard('{Enter}')
  await waitFor(() => expect(headers()[4]).toBe('Missing'))
  expect(within(options).getByText(/Size on disk moved to position 3 of 5/)).toBeInTheDocument()
  expect(saved.at(-1)).toEqual({
    library: {
      views_by_kind: {
        movie: { table: { columns: ['items', 'files', 'size', 'missing', 'monitored'] } },
      },
    },
  })
  // At the top Up is disabled, so focus moves to the field's Down rather than
  // being lost with the disabled button.
  for (const position of [2, 1]) {
    await user.keyboard('{Enter}')
    await waitFor(() => expect(headers()[position]).toBe('Size on disk'))
  }
  expect(within(options).getByRole('button', { name: 'Move Size on disk up' })).toBeDisabled()
  await waitFor(() =>
    expect(within(options).getByRole('button', { name: 'Move Size on disk down' })).toHaveFocus(),
  )
  await expectNoAccessibilityViolations(container)

  await user.click(within(options).getByRole('button', { name: 'Use the built-in options' }))
  expect(saved.at(-1)).toEqual({
    library: { views_by_kind: { movie: { table: { columns: null } } } },
  })
  await waitFor(() =>
    expect(headers()).toEqual(['Title', 'Year', 'Items', 'Files', 'Missing', 'Monitoring']),
  )
})

test('a choice redraws at once and is undone, with the reason, when the host refuses it', async () => {
  let refuse: () => void = () => undefined
  stubHost({
    '/api/v1/library': library,
    '/api/v1/session/preferences': () =>
      new Promise<Response>((resolve) => {
        refuse = () => resolve(Response.json({ detail: 'the host is read-only' }, { status: 503 }))
      }),
  })
  const user = userEvent.setup()
  renderApp(<LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, view: 'table' }} />)
  await screen.findByText('Arrival')

  await user.click(screen.getByRole('button', { name: 'Options' }))
  const options = await screen.findByRole('dialog', { name: 'Table options' })
  await user.click(within(options).getByRole('checkbox', { name: 'Rating' }))
  // Drawn before the host answers.
  await waitFor(() => expect(headers()).toContain('Rating'))

  refuse()
  expect(await within(options).findByRole('alert')).toHaveTextContent(
    'Not saved: the host is read-only',
  )
  await waitFor(() => expect(headers()).not.toContain('Rating'))
})

test('a refusal with no short reason says so plainly rather than dumping the host answer', async () => {
  stubHost({
    '/api/v1/library': library,
    '/api/v1/session/preferences': () =>
      Response.json(
        {
          detail: [
            { loc: ['body', 'library'], msg: 'Extra inputs are not permitted', type: 'x' },
            { loc: ['body', 'views'], msg: 'Input should be a valid list', type: 'y' },
          ],
        },
        { status: 422 },
      ),
  })
  const user = userEvent.setup()
  renderApp(<LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, view: 'table' }} />)
  await screen.findByText('Arrival')

  await user.click(screen.getByRole('button', { name: 'Options' }))
  const options = await screen.findByRole('dialog', { name: 'Table options' })
  await user.click(within(options).getByRole('checkbox', { name: 'Rating' }))

  expect(await within(options).findByRole('alert')).toHaveTextContent('Not saved. Try again.')
})

/** A preferences endpoint whose answers the test releases one at a time. */
function stubHeldSaves() {
  const held: { body: unknown; answer: (response: Response) => void }[] = []
  stubHost({
    '/api/v1/library': library,
    '/api/v1/session/preferences': async (request: Request) => {
      const body: unknown = await request.json()
      return new Promise<Response>((resolve) => {
        held.push({ answer: resolve, body })
      })
    },
  })
  const document = (columns: readonly string[]) =>
    Response.json({
      library: {
        default_layout: null,
        views: structuredClone(noViews),
        views_by_kind: { movie: { ...structuredClone(noViews), table: { columns } } },
      },
      version: 1,
    })
  return { document, held }
}

test('a later choice survives an earlier save answering first, and saves wait their turn', async () => {
  const { document, held } = stubHeldSaves()
  const user = userEvent.setup()
  renderApp(<LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, view: 'table' }} />)
  await screen.findByText('Arrival')
  await user.click(screen.getByRole('button', { name: 'Options' }))
  const options = await screen.findByRole('dialog', { name: 'Table options' })

  await user.click(within(options).getByRole('checkbox', { name: 'Rating' }))
  await user.click(within(options).getByRole('checkbox', { name: 'Path' }))
  await waitFor(() => expect(headers()).toEqual(expect.arrayContaining(['Rating', 'Path'])))
  // The second save is not sent until the first is answered.
  await waitFor(() => expect(held).toHaveLength(1))

  const columns = ['year', 'items', 'files', 'missing', 'monitored', 'rating']
  held[0]?.answer(document(columns))
  await waitFor(() => expect(held).toHaveLength(2))
  // The first answer did not redraw the page without the second choice.
  expect(headers()).toEqual(expect.arrayContaining(['Rating', 'Path']))
  expect(held[1]?.body).toEqual({
    library: { views_by_kind: { movie: { table: { columns: [...columns, 'path'] } } } },
  })

  held[1]?.answer(document([...columns, 'path']))
  await waitFor(() => expect(within(options).queryByRole('alert')).toBeNull())
  expect(headers()).toEqual(expect.arrayContaining(['Rating', 'Path']))
})

test('an earlier save refused while a later one waits does not undo the later choice', async () => {
  const { document, held } = stubHeldSaves()
  const user = userEvent.setup()
  renderApp(<LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, view: 'table' }} />)
  await screen.findByText('Arrival')
  await user.click(screen.getByRole('button', { name: 'Options' }))
  const options = await screen.findByRole('dialog', { name: 'Table options' })

  await user.click(within(options).getByRole('checkbox', { name: 'Rating' }))
  await user.click(within(options).getByRole('checkbox', { name: 'Path' }))
  await waitFor(() => expect(held).toHaveLength(1))

  held[0]?.answer(Response.json({ detail: 'the host is read-only' }, { status: 503 }))
  await waitFor(() => expect(held).toHaveLength(2))
  expect(headers()).toContain('Path')

  const columns = ['year', 'kind', 'items', 'files', 'missing', 'monitored', 'rating', 'path']
  held[1]?.answer(document(columns))
  await waitFor(() => expect(headers()).toContain('Path'))
})

test('list Options pick the facts under each title and save only the list facts', async () => {
  const { saved } = stubSavingHost()
  const user = userEvent.setup()
  renderApp(<LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, view: 'list' }} />)
  const list = await screen.findByTestId('library-targets')
  const arrival = list.children[0] as HTMLElement
  expect(within(arrival).queryByText('3 items')).toBeNull()
  expect(within(arrival).queryByText('Lava Bear Films')).toBeNull()

  await user.click(screen.getByRole('button', { name: 'Options' }))
  const options = await screen.findByRole('dialog', { name: 'List options' })
  // Year and monitoring are always drawn beside the title, so they are no fact choice.
  expect(within(options).queryByRole('checkbox', { name: 'Year' })).toBeNull()
  await user.click(within(options).getByRole('checkbox', { name: 'Items' }))
  await user.click(within(options).getByRole('checkbox', { name: 'Network or studio' }))
  await user.click(within(options).getByRole('checkbox', { name: 'Rating' }))

  await waitFor(() => expect(within(arrival).getByText('Rating: 7.9')).toBeInTheDocument())
  expect(within(arrival).getByText('Lava Bear Films')).toBeInTheDocument()
  expect(within(arrival).getByText('3 items')).toBeInTheDocument()
  // Babylon 5 has no rating, so it says nothing rather than a blank.
  expect(within(list.children[1] as HTMLElement).queryByText(/Rating/)).toBeNull()
  expect(saved.at(-1)).toEqual({
    library: {
      views_by_kind: {
        movie: { list: { facts: ['files', 'missing', 'items', 'network', 'rating'] } },
      },
    },
  })
  expect(saved.every((body) => JSON.stringify(body).includes('"list"'))).toBe(true)
})

test('poster Options set the poster size and facts, each saving only its own key', async () => {
  const { saved } = stubSavingHost()
  const user = userEvent.setup()
  renderApp(<LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, view: 'poster' }} />)
  const grid = await screen.findByTestId('library-targets-posters')
  expect(grid.className).toContain('var(--spacing-poster-card-md)')

  await user.click(screen.getByRole('button', { name: 'Options' }))
  const options = await screen.findByRole('dialog', { name: 'Poster options' })
  await user.click(within(options).getByRole('radio', { name: 'Large' }))
  await waitFor(() => expect(grid.className).toContain('var(--spacing-poster-card-lg)'))
  expect(grid.className).toContain('grid-cols-1')
  await user.click(within(options).getByRole('radio', { name: 'Small' }))
  await waitFor(() => expect(grid.className).toContain('var(--spacing-poster-card-sm)'))
  await user.click(within(options).getByRole('checkbox', { name: 'Size on disk' }))
  await waitFor(() => expect(within(grid).getAllByText('4.5GB on disk')).toHaveLength(2))

  expect(saved).toEqual([
    { library: { views_by_kind: { movie: { poster: { size: 'large' } } } } },
    { library: { views_by_kind: { movie: { poster: { size: 'small' } } } } },
    { library: { views_by_kind: { movie: { poster: { facts: ['size'] } } } } },
  ])
})

test('saved columns draw in their order, and a link putting columns away wins without saving', async () => {
  const saved: unknown[] = []
  const { paths } = stubHost({
    '/api/v1/library': library,
    '/api/v1/session/preferences': async (request: Request) => {
      saved.push(await request.json())
      return Response.json({ detail: 'held' }, { status: 503 })
    },
  })
  const onSearch = vi.fn()
  const user = userEvent.setup()
  const session = withViews({ tableColumns: ['size', 'profile', 'year'] })

  const first = renderApp(
    <LibraryPage onSearch={onSearch} search={{ ...librarySearch, view: 'table' }} />,
    { session },
  )
  await screen.findByText('Arrival')
  expect(headers()).toEqual(['Title', 'Size on disk', 'Quality profile', 'Year'])
  first.unmount()

  const { container } = renderApp(
    <LibraryPage
      onSearch={onSearch}
      search={{ ...librarySearch, hidden: 'profile', view: 'table' }}
    />,
    { session },
  )
  await screen.findByText('Arrival')
  expect(headers()).toEqual(['Title', 'Size on disk', 'Year'])
  expect(paths.some((path) => path.startsWith('/api/v1/session/preferences'))).toBe(false)
  // Options edit the saved set, link or no link: the put-away column is
  // still a saved choice there, and choosing keeps it and drops the link's.
  await user.click(screen.getByRole('button', { name: 'Options' }))
  expect(await screen.findByRole('checkbox', { name: 'Quality profile' })).toBeChecked()
  await user.click(await screen.findByRole('checkbox', { name: 'Rating' }))
  expect(onSearch).toHaveBeenCalledWith({ hidden: undefined })
  await waitFor(() => expect(saved).toHaveLength(1))
  expect(saved[0]).toEqual({
    library: {
      views_by_kind: { movie: { table: { columns: ['size', 'profile', 'year', 'rating'] } } },
    },
  })
  await expectNoAccessibilityViolations(container)
})

test('a session with no account to save to offers no Options', async () => {
  stubHost({ '/api/v1/library': library })
  renderApp(<LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, view: 'table' }} />, {
    session: { ...sessionFor('admin'), preferences: null, principal: 'api_key', user: null },
  })
  await screen.findByText('Arrival')
  expect(screen.queryByRole('button', { name: 'Options' })).toBeNull()
  expect(headers()).toContain('Missing')
})

test('a link written before the catalog asking for missing titles alone lists the most missing first', () => {
  const read = (search: Record<string, unknown>) =>
    resolveLibrary(validateLibrarySearch(search), {
      ...noPageViews.library,
      // Even with another direction remembered, an old link reads as it did.
      descending: true,
    })
  expect(read({ sort: 'missing' })).toMatchObject({ descending: true, sort: 'missing' })
  expect(read({ descending: false, sort: 'missing' }).descending).toBe(false)
  // Every other sort without a direction reads ascending, as such links did.
  expect(read({ sort: 'added' }).descending).toBe(false)
  expect(resolveLibrary(validateLibrarySearch({})).descending).toBe(false)
})

test("the fields a view option may name are the host's, less the title", () => {
  expectTypeOf<Exclude<LibraryFieldId, 'title'>>().toEqualTypeOf<ViewFieldId>()
})

test('a link names its put-away columns in one search parameter', () => {
  expect(hiddenLibraryColumns(undefined)).toEqual([])
  expect(hiddenLibraryColumns('none')).toEqual([])
  expect(hiddenLibraryColumns('year,files')).toEqual(['year', 'files'])
})

test('missing-only URL state queries the host and can be cleared', async () => {
  const { paths } = stubHost({ '/api/v1/library': library })
  const user = userEvent.setup()
  const onSearch = vi.fn()
  function FilteredLibrary() {
    const [search, setSearch] = useState<LibrarySearch>({
      ...librarySearch,
      missingOnly: true,
    })
    return (
      <LibraryPage
        search={search}
        onSearch={(next) => {
          onSearch(next)
          setSearch((previous) => ({ ...previous, ...next }))
        }}
      />
    )
  }
  renderApp(<FilteredLibrary />)
  await screen.findByText('Arrival')
  const files = screen.getByRole('button', { name: /Missing files/ })
  expect(
    paths.some(
      (path) => new URL(path, location.origin).searchParams.get('missing_only') === 'true',
    ),
  ).toBe(true)
  await user.click(files)
  await user.click(screen.getByRole('option', { name: 'Any files' }))
  expect(onSearch).toHaveBeenLastCalledWith({ cutoffUnmet: false, missingOnly: false })

  await waitFor(() =>
    expect(
      paths.some(
        (path) => new URL(path, location.origin).searchParams.get('missing_only') === 'false',
      ),
    ).toBe(true),
  )
  expect(files).toHaveAccessibleName(/Any files/)
  await user.click(files)
  await user.click(screen.getByRole('option', { name: 'Missing files' }))
  expect(onSearch).toHaveBeenLastCalledWith({ cutoffUnmet: false, missingOnly: true })
})

test('the series whose numbering to review are asked of the host, and only of series', async () => {
  const { paths } = stubHost({ '/api/v1/library': library })
  const user = userEvent.setup()
  function FilteredLibrary() {
    const [search, setSearch] = useState<LibrarySearch>({ ...librarySearch, kind: 'series' })
    return (
      <LibraryPage
        onSearch={(next) => setSearch((previous) => ({ ...previous, ...next }))}
        search={search}
      />
    )
  }
  renderApp(<FilteredLibrary />)
  await screen.findByText('Arrival')
  const asked = () =>
    new URL(
      paths.findLast((path) => path.includes('/api/v1/library?'))!,
      location.origin,
    ).searchParams
  expect(asked().get('numbering_suggested')).toBe('false')

  const review = screen.getByRole('button', { name: 'Numbering to review' })
  await user.click(review)
  await waitFor(() => expect(asked().get('numbering_suggested')).toBe('true'))
  expect(review).toHaveAttribute('aria-pressed', 'true')
  await user.click(review)
  expect(review).toHaveAttribute('aria-pressed', 'false')

  await user.click(screen.getByRole('tab', { name: 'Movies' }))
  expect(screen.queryByRole('button', { name: 'Numbering to review' })).not.toBeInTheDocument()
})

test('a link asking for missing and below cutoff is named, and either choice replaces it', async () => {
  const { paths } = stubHost({ '/api/v1/library': library })
  const user = userEvent.setup()
  const onSearch = vi.fn()
  function FilteredLibrary() {
    const [search, setSearch] = useState<LibrarySearch>({
      ...librarySearch,
      cutoffUnmet: true,
      missingOnly: true,
    })
    return (
      <LibraryPage
        search={search}
        onSearch={(next) => {
          onSearch(next)
          setSearch((previous) => ({ ...previous, ...next }))
        }}
      />
    )
  }

  renderApp(<FilteredLibrary />)
  await screen.findByText('Arrival')
  const files = screen.getByRole('button', { name: /Missing and below cutoff/ })
  expect(
    paths.some((path) => {
      const query = new URL(path, location.origin).searchParams
      return query.get('cutoff_unmet') === 'true' && query.get('missing_only') === 'true'
    }),
  ).toBe(true)

  await user.click(files)
  await user.click(screen.getByRole('option', { name: 'Below cutoff' }))
  expect(onSearch).toHaveBeenLastCalledWith({ cutoffUnmet: true, missingOnly: false })
  await waitFor(() =>
    expect(
      paths.some((path) => {
        const query = new URL(path, location.origin).searchParams
        return query.get('cutoff_unmet') === 'true' && query.get('missing_only') === 'false'
      }),
    ).toBe(true),
  )
  await user.click(files)
  expect(screen.getAllByRole('option').map((one) => one.textContent)).toEqual([
    'Any files',
    'Missing files',
    'Below cutoff',
  ])
})

test('a phone reaches the titles first, with the folded filters counted on their control', async () => {
  setMedia({ [narrowDataQuery]: true })
  stubHost({ '/api/v1/library': onePage })
  const user = userEvent.setup()

  renderApp(
    <LibraryPage
      onSearch={vi.fn()}
      search={{ ...librarySearch, kind: 'movie', missingOnly: true }}
    />,
  )

  await screen.findByText('Arrival')
  // Search stays in reach; the facets, chips and view controls are folded.
  expect(screen.getByRole('searchbox', { name: 'Search titles' })).toBeVisible()
  expect(screen.queryByRole('button', { name: /Monitoring/ })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Missing files/ })).toBeNull()
  expect(screen.queryByRole('radiogroup', { name: 'Layout' })).toBeNull()
  // One narrowing filter is in force (the active tab is visible above the bar).
  const toggle = screen.getByRole('button', { name: /Filters/ })
  expect(toggle).toHaveAccessibleName('Filters 1 active')
  expect(toggle).toHaveAttribute('aria-expanded', 'false')
  // The toggle names every region it hides, and each named region exists.
  const controlled = (toggle.getAttribute('aria-controls') ?? '')
    .split(' ')
    .map((id) => document.getElementById(id))
  expect(controlled).toHaveLength(2)
  expect(controlled.every((region) => region !== null)).toBe(true)
  expect(controlled[0]).toContainElement(
    screen.getByRole('button', { hidden: true, name: /Monitoring/ }),
  )

  await user.click(toggle)

  expect(toggle).toHaveAttribute('aria-expanded', 'true')
  expect(screen.getByRole('button', { name: /Monitoring/ })).toBeVisible()
  expect(screen.getByRole('button', { name: /Missing files/ })).toBeVisible()
  expect(screen.getByRole('radiogroup', { name: 'Layout' })).toBeInTheDocument()
})

test('desktop shows every filter with no folding control', async () => {
  setMedia({ [narrowDataQuery]: false })
  stubHost({ '/api/v1/library': onePage })

  renderApp(<LibraryPage onSearch={vi.fn()} search={librarySearch} />)

  await screen.findByText('Arrival')
  expect(screen.getByRole('tablist', { name: 'Media type' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: /Monitoring/ })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /^Filters/ })).toBeNull()
})

/**
 * Building a selection by clicking cards.
 *
 * Once anything is selected a click on a card or row toggles it rather than
 * opening the title, so one missed corner box no longer leaves the page and
 * loses the selection. The written title stays a link; clearing the selection
 * gives the cards their navigation back.
 */
function Where() {
  const pathname = useLocation({ select: (location) => location.pathname })
  return <output data-testid="where">{pathname}</output>
}

function renderSelectable(
  view: LibraryView,
  body: object = onePage,
  search: Partial<LibrarySearch> = {},
) {
  stubHost({ '/api/v1/library': body })
  return renderApp(
    <>
      <LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, ...search, view }} />
      <Where />
    </>,
  )
}

const where = () => screen.getByTestId('where').textContent

test('while a selection exists a poster click toggles it, and the name still opens the title', async () => {
  const user = userEvent.setup()
  const { container } = renderSelectable('poster')
  const cards = await screen.findByTestId('library-targets-posters')
  const [arrival, babylon] = [...cards.children] as HTMLElement[]
  const babylonBox = within(babylon as HTMLElement).getByRole('checkbox', { name: /Babylon 5/ })

  // No selection yet: the art is the pointer's way into the title.
  const hint = screen.getByText(/Click titles to add or remove them/)
  expect(hint.closest('[aria-hidden="true"]')).not.toBeNull()
  await user.click(within(arrival as HTMLElement).getByRole('checkbox', { name: /Arrival/ }))
  expect(screen.getByText('1 title selected')).toBeInTheDocument()
  // The mode change is said in the selection toolbar and shown by the cursor.
  expect(hint.closest('[aria-hidden="true"]')).toBeNull()
  expect(babylon).toHaveClass('cursor-pointer')

  const art = (babylon as HTMLElement).querySelector('[data-poster]') as HTMLElement
  expect(art.closest('a')).toBeNull()
  await user.click(art)
  expect(babylonBox).toBeChecked()
  expect(screen.getByText('2 titles selected')).toBeInTheDocument()
  expect(where()).toBe('/')
  // Anywhere on the card, not only the art; a second click takes it out.
  await user.click(within(babylon as HTMLElement).getByText('1994'))
  expect(babylonBox).not.toBeChecked()
  expect(where()).toBe('/')

  await user.click(within(babylon as HTMLElement).getByRole('link', { name: 'Babylon 5' }))
  expect(where()).toBe('/library/tv/babylon-5')
  expect(babylonBox).not.toBeChecked()
  await expectNoAccessibilityViolations(container)
})

test('clearing the selection gives the poster art its link back', async () => {
  const user = userEvent.setup()
  renderSelectable('poster')
  const cards = await screen.findByTestId('library-targets-posters')
  const babylon = cards.children[1] as HTMLElement
  await user.click(within(babylon).getByRole('checkbox', { name: /Babylon 5/ }))
  await user.click(screen.getByRole('button', { name: 'Clear the selection' }))
  expect(babylon).not.toHaveClass('cursor-pointer')

  await user.click(babylon.querySelector('[data-poster]') as HTMLElement)
  expect(where()).toBe('/library/tv/babylon-5')
})

test('while a selection exists a list row click toggles it, and the name still opens the title', async () => {
  const user = userEvent.setup()
  renderSelectable('list')
  const list = await screen.findByTestId('library-targets')
  const [arrival, babylon] = [...list.children] as HTMLElement[]
  const babylonBox = within(babylon as HTMLElement).getByRole('checkbox', { name: /Babylon 5/ })
  await user.click(within(arrival as HTMLElement).getByRole('checkbox', { name: /Arrival/ }))

  await user.click((babylon as HTMLElement).querySelector('[data-poster]') as HTMLElement)
  expect(babylonBox).toBeChecked()
  await user.click(within(babylon as HTMLElement).getByText('Monitored'))
  expect(babylonBox).not.toBeChecked()
  expect(where()).toBe('/')

  await user.click(within(babylon as HTMLElement).getByRole('link', { name: 'Babylon 5' }))
  expect(where()).toBe('/library/tv/babylon-5')
})

test('while a selection exists a table row click toggles it, on desktop and as phone cards', async () => {
  const user = userEvent.setup()
  setMedia({ [narrowDataQuery]: false })
  renderSelectable('table')
  const table = await screen.findByTestId('library-targets-table')
  const babylonRow = within(table).getByRole('link', { name: 'Babylon 5' }).closest('tr')!
  // No selection: a row click is inert.
  await user.click(within(babylonRow).getByText('1994'))
  expect(screen.getByRole('checkbox', { name: 'Select Babylon 5' })).not.toBeChecked()

  await user.click(screen.getByRole('checkbox', { name: 'Select Arrival' }))
  await user.click(within(babylonRow).getByText('1994'))
  expect(screen.getByRole('checkbox', { name: 'Select Babylon 5' })).toBeChecked()
  expect(where()).toBe('/')

  setMedia({ [narrowDataQuery]: true })
  await waitFor(() => expect(screen.getByTestId('library-targets-table').tagName).toBe('UL'))
  const ledger = screen.getByTestId('library-targets-table')
  const babylonCard = within(ledger).getByRole('link', { name: 'Babylon 5' }).closest('li')!
  await user.click(within(babylonCard).getByText('Monitored'))
  expect(screen.getByRole('checkbox', { name: 'Select Babylon 5' })).not.toBeChecked()
  await user.click(within(babylonCard).getByRole('link', { name: 'Babylon 5' }))
  expect(where()).toBe('/library/tv/babylon-5')
})

const fourTitles = {
  items: [
    row('arrival', 'Arrival', 2016, true),
    row('babylon-5', 'Babylon 5', 1994, false),
    row('carnivale', 'Carnivale', 2003, false),
    row('dune', 'Dune', 2021, true),
  ],
  page: 1,
  page_size: 50,
  pages: 1,
  total: 4,
}

test('Shift-click selects the range from the last toggled title, in the order on screen', async () => {
  const user = userEvent.setup()
  renderSelectable('list', fourTitles)
  const list = await screen.findByTestId('library-targets')
  const rows = [...list.children] as HTMLElement[]
  const checked = () =>
    rows.map((one) => (within(one).getByRole('checkbox') as HTMLInputElement).checked)

  await user.click(within(rows[0] as HTMLElement).getByRole('checkbox'))
  await user.keyboard('{Shift>}')
  await user.click(within(rows[3] as HTMLElement).getByText('Monitored'))
  await user.keyboard('{/Shift}')
  expect(checked()).toEqual([true, true, true, true])
  expect(screen.getByText('4 titles selected')).toBeInTheDocument()

  // The range takes the clicked title's new state, from the new anchor (Dune);
  // a Shift-click on a box ranges too rather than toggling one.
  await user.keyboard('{Shift>}')
  await user.click(within(rows[1] as HTMLElement).getByRole('checkbox'))
  await user.keyboard('{/Shift}')
  expect(checked()).toEqual([true, false, false, false])
  expect(where()).toBe('/')
})

test('on a title box Space toggles and Enter opens the title', async () => {
  const user = userEvent.setup()
  renderSelectable('poster')
  const box = await screen.findByRole('checkbox', { name: 'Select Babylon 5' })
  // The keys are told to the box's reader, not only in the toolbar's hint.
  expect(box).toHaveAccessibleDescription('Space selects the title; Enter opens it.')
  box.focus()
  await user.keyboard(' ')
  expect(box).toBeChecked()
  expect(where()).toBe('/')
  // A modified Enter is not the open.
  await user.keyboard('{Shift>}{Enter}{/Shift}')
  expect(where()).toBe('/')
  await user.keyboard('{Enter}')
  expect(where()).toBe('/library/tv/babylon-5')
})

test('selecting every shown title leaves no title to range from', async () => {
  const user = userEvent.setup()
  renderSelectable('list', fourTitles)
  const list = await screen.findByTestId('library-targets')
  const rows = [...list.children] as HTMLElement[]
  const checked = () =>
    rows.map((one) => (within(one).getByRole('checkbox') as HTMLInputElement).checked)

  await user.click(within(rows[0] as HTMLElement).getByRole('checkbox'))
  await user.click(screen.getByRole('checkbox', { name: 'Select every title shown' }))
  await user.keyboard('{Shift>}')
  await user.click(within(rows[3] as HTMLElement).getByText('Monitored'))
  await user.keyboard('{/Shift}')
  // A single toggle, not a range back to the box ticked before the page was.
  expect(checked()).toEqual([true, true, true, false])
})

test('a click that ends a text selection reads rather than toggles', async () => {
  const user = userEvent.setup()
  renderSelectable('list')
  const list = await screen.findByTestId('library-targets')
  const babylon = list.children[1] as HTMLElement
  await user.click(screen.getByRole('checkbox', { name: 'Select Arrival' }))

  const facts = within(babylon).getByText('1 of 3 with files')
  const range = document.createRange()
  range.selectNodeContents(facts)
  globalThis.getSelection()?.removeAllRanges()
  globalThis.getSelection()?.addRange(range)
  fireEvent.click(facts)
  expect(screen.getByRole('checkbox', { name: 'Select Babylon 5' })).not.toBeChecked()
  globalThis.getSelection()?.removeAllRanges()
})

const catalogWithKinds = [
  ...catalog.map((entry) => ({
    ...entry,
    media_kinds: entry.id === 'network' || entry.id === 'aired' ? ['movie', 'series'] : null,
  })),
  { ...field('author', 'text'), media_kinds: ['audiobook'] },
  { ...field('narrator', 'text'), media_kinds: ['audiobook'] },
  { ...field('runtime', 'duration', true), media_kinds: null },
]

function audiobookRow(key: string, title: string) {
  return {
    added: '2026-01-01T00:00:00Z',
    author: 'Frank Herbert',
    details: null,
    file_count: 1,
    item_count: 1,
    key,
    kind: 'audiobook',
    last_aired: null,
    missing_count: 0,
    monitored: true,
    narrator: 'Scott Brick',
    network: null,
    owner: 'audiobook',
    poster: true,
    quality_profile: 'Audio-HQ',
    rating: 4.8,
    release: null,
    runtime_minutes: 970,
    size_on_disk: 524_288_000,
    status: 'Released',
    tag_ids: [],
    target: `audiobook/${key}`,
    title,
    year: 1965,
  }
}

test('renders underline media-kind tabs in host order and omits KindFilter dropdown', async () => {
  stubHost({
    '/api/v1/library': onePage,
    '/api/v1/library/fields': catalogWithKinds,
    '/api/v1/media-kinds': [mediaKinds[1], mediaKinds[2], mediaKinds[0]],
  })
  const { container, unmount } = renderApp(
    <LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, kind: 'series' }} />,
  )

  const tablist = await screen.findByRole('tablist', { name: 'Media type' })
  const tabs = within(tablist).getAllByRole('tab')
  expect(tabs.map((tab) => tab.textContent)).toEqual(['TV', 'Audiobooks', 'Movies'])
  expect(tabs[0]).toHaveAttribute('aria-selected', 'true')
  expect(screen.queryByRole('button', { name: /Media type/ })).toBeNull()
  await expectNoAccessibilityViolations(container)
  unmount()

  stubHost({
    '/api/v1/library': onePage,
    '/api/v1/library/fields': catalogWithKinds,
    '/api/v1/media-kinds': [mediaKinds[0]],
  })
  renderApp(<LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, kind: undefined }} />)
  await screen.findByText('Arrival')
  expect(screen.queryByRole('tablist', { name: 'Media type' })).toBeNull()
  expect(screen.queryByRole('button', { name: /Media type/ })).toBeNull()
})

test('resolves unqualified ?query=dune and disabled ?kind=audiobook bookmarks to a single enabled kind while preserving query', async () => {
  const { paths } = stubHost({
    '/api/v1/library': onePage,
    '/api/v1/library/fields': catalogWithKinds,
    '/api/v1/media-kinds': mediaKindsWithoutAudiobooks,
  })
  const { unmount } = renderApp(
    <LibraryPage
      onSearch={vi.fn()}
      search={{ ...librarySearch, kind: undefined, query: 'dune' }}
    />,
  )
  await screen.findByText('Arrival')
  const unqualified = new URL(
    paths.findLast((path) => path.startsWith('/api/v1/library?'))!,
    location.origin,
  ).searchParams
  expect(unqualified.get('kind')).toBe('movie')
  expect(unqualified.get('query')).toBe('dune')
  unmount()

  paths.length = 0
  renderApp(
    <LibraryPage
      onSearch={vi.fn()}
      search={{ ...librarySearch, kind: 'audiobook', query: 'dune' }}
    />,
    {
      session: {
        ...sessionFor('admin'),
        preferences: {
          libraryLayout: null,
          pages: {
            ...noPageViews,
            library: { ...noPageViews.library, kind: 'series' },
          },
        },
      },
    },
  )
  await screen.findByText('Arrival')
  const disabled = new URL(
    paths.findLast((path) => path.startsWith('/api/v1/library?'))!,
    location.origin,
  ).searchParams
  expect(disabled.get('kind')).toBe('series')
  expect(disabled.get('query')).toBe('dune')
  expect(paths.some((path) => path.includes('kind=audiobook'))).toBe(false)
})

test('clears bulk selection when switching media-kind tabs or navigating back to another tab', async () => {
  stubHost({
    '/api/v1/library': onePage,
    '/api/v1/library/fields': catalogWithKinds,
    '/api/v1/media-kinds': mediaKinds,
  })
  const user = userEvent.setup()
  function NavigableLibrary() {
    const [history, setHistory] = useState<LibrarySearch[]>([
      { ...librarySearch, kind: 'movie', view: 'list' },
    ])
    const current = history.at(-1)!
    return (
      <>
        <button
          onClick={() => setHistory((prev) => (prev.length > 1 ? prev.slice(0, -1) : prev))}
          type="button"
        >
          Back
        </button>
        <LibraryPage
          onSearch={(next) => setHistory((prev) => [...prev, { ...current, ...next }])}
          search={current}
        />
      </>
    )
  }

  renderApp(<NavigableLibrary />)
  await user.click(await screen.findByRole('checkbox', { name: /Select Arrival/ }))
  expect(screen.getByText('1 title selected')).toBeInTheDocument()

  await user.click(screen.getByRole('tab', { name: 'TV' }))
  await waitFor(() => expect(screen.queryByText('1 title selected')).toBeNull())
  expect(screen.getByRole('checkbox', { name: /Select Arrival/ })).not.toBeChecked()

  await user.click(screen.getByRole('checkbox', { name: /Select Babylon 5/ }))
  expect(screen.getByText('1 title selected')).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Back' }))
  await waitFor(() => expect(screen.queryByText('1 title selected')).toBeNull())
  expect(screen.getByRole('checkbox', { name: /Select Babylon 5/ })).not.toBeChecked()
})

test('renders audiobooks with 1:1 square covers and Author · Narrator · Duration facts by default', async () => {
  stubHost({
    '/api/v1/library': {
      items: [audiobookRow('dune', 'Dune')],
      page: 1,
      page_size: 50,
      pages: 1,
      total: 1,
    },
    '/api/v1/library/fields': catalogWithKinds,
    '/api/v1/media-kinds': mediaKinds,
  })
  renderApp(
    <LibraryPage
      onSearch={vi.fn()}
      search={{ ...librarySearch, kind: 'audiobook', view: 'poster' }}
    />,
  )

  const cards = await screen.findByTestId('library-targets-posters')
  const card = cards.children[0] as HTMLElement
  expect(card.querySelector('[data-poster]')).toHaveClass('aspect-square')
  expect(within(card).getByText('Frank Herbert')).toBeInTheDocument()
  expect(within(card).getByText('Scott Brick')).toBeInTheDocument()
  expect(within(card).getByText('16h 10m')).toBeInTheDocument()
})

test('falls back to audiobook defaults when legacy global poster.facts=["network"] filters to zero applicable fields, but preserves explicit legacy []', async () => {
  stubHost({
    '/api/v1/library': {
      items: [audiobookRow('dune', 'Dune')],
      page: 1,
      page_size: 50,
      pages: 1,
      total: 1,
    },
    '/api/v1/library/fields': catalogWithKinds,
    '/api/v1/media-kinds': mediaKinds,
  })

  const legacyNetwork = renderApp(
    <LibraryPage
      onSearch={vi.fn()}
      search={{ ...librarySearch, kind: 'audiobook', view: 'poster' }}
    />,
    { session: withViews({ posterFacts: ['network'] }) },
  )
  const fallbackCards = await screen.findByTestId('library-targets-posters')
  expect(
    within(fallbackCards.children[0] as HTMLElement).getByText('Frank Herbert'),
  ).toBeInTheDocument()
  expect(
    within(fallbackCards.children[0] as HTMLElement).getByText('Scott Brick'),
  ).toBeInTheDocument()
  expect(within(fallbackCards.children[0] as HTMLElement).getByText('16h 10m')).toBeInTheDocument()
  legacyNetwork.unmount()

  renderApp(
    <LibraryPage
      onSearch={vi.fn()}
      search={{ ...librarySearch, kind: 'audiobook', view: 'poster' }}
    />,
    { session: withViews({ posterFacts: [] }) },
  )
  const emptyCards = await screen.findByTestId('library-targets-posters')
  expect(within(emptyCards.children[0] as HTMLElement).queryByText('Frank Herbert')).toBeNull()
  expect(within(emptyCards.children[0] as HTMLElement).queryByText('Scott Brick')).toBeNull()
  expect(within(emptyCards.children[0] as HTMLElement).queryByText('16h 10m')).toBeNull()
})

test('saves LibraryOptions changes under library.views_by_kind[kind] without clobbering other kinds and hides inapplicable fields', async () => {
  let document: Record<string, unknown> = {
    library: {
      default_layout: null,
      views: structuredClone(noViews),
      views_by_kind: {
        movie: {
          list: { facts: null },
          poster: { facts: ['rating'], size: 'large' },
          table: { columns: null },
        },
      },
    },
    version: 1,
  }
  const saved: unknown[] = []
  stubHost({
    '/api/v1/library': {
      items: [audiobookRow('dune', 'Dune')],
      page: 1,
      page_size: 50,
      pages: 1,
      total: 1,
    },
    '/api/v1/library/fields': catalogWithKinds,
    '/api/v1/media-kinds': mediaKinds,
    '/api/v1/session/preferences': async (request: Request) => {
      const patch = (await request.json()) as Record<string, unknown>
      saved.push(patch)
      const merge = (target: unknown, incoming: unknown): unknown => {
        if (incoming === null || typeof incoming !== 'object' || Array.isArray(incoming)) {
          return incoming
        }
        const out: Record<string, unknown> =
          target !== null && typeof target === 'object' && !Array.isArray(target)
            ? { ...(target as Record<string, unknown>) }
            : {}
        for (const [k, v] of Object.entries(incoming)) {
          out[k] = v === null ? null : merge(out[k], v)
        }
        return out
      }
      const prevByKind = {
        ...((document.library as Record<string, unknown>).views_by_kind as Record<string, unknown>),
      }
      const patchByKind = (patch.library as { views_by_kind?: Record<string, unknown> } | undefined)
        ?.views_by_kind
      if (patchByKind !== undefined) {
        for (const [k, v] of Object.entries(patchByKind)) {
          prevByKind[k] = merge(prevByKind[k] ?? structuredClone(noViews), v)
        }
      }
      const mergedDoc = merge(document, patch) as Record<string, unknown>
      document = {
        ...mergedDoc,
        library: {
          ...(mergedDoc.library as Record<string, unknown>),
          views_by_kind: prevByKind,
        },
      }
      return Response.json(document)
    },
  })
  const user = userEvent.setup()
  renderApp(
    <LibraryPage
      onSearch={vi.fn()}
      search={{ ...librarySearch, kind: 'audiobook', view: 'poster' }}
    />,
    {
      session: {
        ...sessionFor('admin'),
        preferences: {
          libraryLayout: null,
          libraryViews: {
            listFacts: null,
            posterFacts: null,
            posterSize: null,
            tableColumns: null,
          },
          libraryViewsByKind: {
            movie: {
              listFacts: null,
              posterFacts: ['rating'],
              posterSize: 'large',
              tableColumns: null,
            },
          },
        },
      },
    },
  )
  await screen.findByText('Dune')
  await user.click(screen.getByRole('button', { name: 'Options' }))
  const options = await screen.findByRole('dialog', { name: 'Poster options' })
  expect(within(options).queryByRole('checkbox', { name: 'Media type' })).toBeNull()
  expect(within(options).queryByRole('checkbox', { name: 'Network or studio' })).toBeNull()
  expect(within(options).queryByRole('checkbox', { name: 'Last aired or released' })).toBeNull()
  expect(within(options).getByRole('checkbox', { name: 'Author' })).toBeChecked()
  expect(within(options).getByRole('checkbox', { name: 'Narrator' })).toBeChecked()
  expect(within(options).getByRole('checkbox', { name: 'Duration' })).toBeChecked()

  await user.click(within(options).getByRole('checkbox', { name: 'Narrator' }))
  await waitFor(() => expect(saved).toHaveLength(1))
  expect(saved[0]).toEqual({
    library: {
      views_by_kind: {
        audiobook: { poster: { facts: ['author', 'runtime'] } },
      },
    },
  })
  expect(
    ((document.library as Record<string, unknown>).views_by_kind as Record<string, unknown>).movie,
  ).toEqual({
    list: { facts: null },
    poster: { facts: ['rating'], size: 'large' },
    table: { columns: null },
  })
})

test('shows numberingSuggested chip only on series tab and shows kind-specific empty state when another kind has titles', async () => {
  stubHost({
    '/api/v1/library': (request) => {
      const url = new URL(request.url)
      const kind = url.searchParams.get('kind')
      if (kind === 'audiobook') return Response.json(emptyLibrary)
      return Response.json(onePage)
    },
    '/api/v1/library/fields': catalogWithKinds,
    '/api/v1/media-kinds': mediaKinds,
  })
  const user = userEvent.setup()
  const { unmount } = renderApp(<RoutedLibrary initial={{ ...librarySearch, kind: 'movie' }} />)
  await screen.findByText('Arrival')
  expect(screen.queryByRole('button', { name: 'Numbering to review' })).toBeNull()

  await user.click(screen.getByRole('tab', { name: 'TV' }))
  expect(await screen.findByRole('button', { name: 'Numbering to review' })).toBeInTheDocument()

  await user.click(screen.getByRole('tab', { name: 'Audiobooks' }))
  expect(await screen.findByText('No audiobooks in your library yet')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Add a title' })).toHaveAttribute(
    'href',
    '/discover?kind=audiobook',
  )
  expect(screen.queryByText('Nothing in the library yet')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Numbering to review' })).toBeNull()
  unmount()

  renderApp(
    <LibraryPage
      onSearch={vi.fn()}
      search={{ ...librarySearch, kind: 'movie', numberingSuggested: true }}
    />,
  )
  expect(await screen.findByRole('button', { name: 'Numbering to review' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
})

test('resets kind-incompatible sort when switching tabs and guards direct URLs', async () => {
  const { paths } = stubHost({
    '/api/v1/library': onePage,
    '/api/v1/library/fields': catalogWithKinds,
    '/api/v1/media-kinds': mediaKinds,
  })
  const onSearch = vi.fn()
  const user = userEvent.setup()
  const { unmount } = renderApp(
    <LibraryPage
      onSearch={onSearch}
      search={{ ...librarySearch, descending: true, kind: 'audiobook', sort: 'author' }}
    />,
  )

  await screen.findByText('Arrival')
  await user.click(screen.getByRole('tab', { name: 'Movies' }))
  expect(onSearch).toHaveBeenCalledWith({
    descending: false,
    kind: 'movie',
    numberingSuggested: undefined,
    sort: 'title',
  })
  unmount()

  paths.length = 0
  renderApp(
    <LibraryPage
      onSearch={vi.fn()}
      search={{ ...librarySearch, descending: true, kind: 'movie', sort: 'author' }}
    />,
  )

  await screen.findByText('Arrival')
  expect(paths.some((path) => path.includes('sort=author'))).toBe(false)
  const libraryCalls = paths.filter((path) => path.startsWith('/api/v1/library?'))
  expect(libraryCalls.length).toBeGreaterThan(0)
  expect(
    libraryCalls.every(
      (path) => new URL(path, location.origin).searchParams.get('sort') === 'title',
    ),
  ).toBe(true)
  expect(screen.getByRole('button', { name: /Order/ })).toHaveTextContent('Title')
  expect(screen.getByRole('button', { name: /Order/ })).not.toHaveTextContent('Author')
  expect(screen.getByRole('button', { name: 'Descending' })).toHaveAttribute(
    'aria-pressed',
    'false',
  )
})

test('surfaces mediaKindsQuery failure with retry and guards anyLibrary error on empty tabs', async () => {
  let failKinds = true
  stubHost({
    '/api/v1/library': (request) => {
      const url = new URL(request.url)
      if (url.searchParams.get('kind') === 'audiobook') return Response.json(emptyLibrary)
      return Response.json({ detail: 'boom' }, { status: 500 })
    },
    '/api/v1/library/fields': catalogWithKinds,
    '/api/v1/media-kinds': () =>
      failKinds
        ? Response.json({ detail: 'kinds unavailable' }, { status: 500 })
        : Response.json(mediaKinds),
  })
  const user = userEvent.setup()

  renderApp(
    <LibraryPage
      onSearch={vi.fn()}
      search={{ ...librarySearch, kind: 'audiobook', view: 'list' }}
    />,
  )

  expect(await screen.findByRole('alert')).toBeInTheDocument()
  expect(screen.queryByRole('tab', { name: 'Movies' })).toBeNull()

  failKinds = false
  await user.click(screen.getByRole('button', { name: 'Try again' }))

  expect(await screen.findByRole('tab', { name: 'Audiobooks' })).toHaveAttribute(
    'aria-selected',
    'true',
  )
  expect(await screen.findByText('No audiobooks in your library yet')).toBeInTheDocument()
  expect(screen.queryByText('Nothing in the library yet')).toBeNull()
})

test('restores built-in kind defaults on reset even when legacy library.views is set', async () => {
  let document: Record<string, unknown> = {
    library: {
      default_layout: null,
      views: {
        list: { facts: null },
        poster: { facts: ['rating'], size: null },
        table: { columns: null },
      },
      views_by_kind: {},
    },
    version: 1,
  }
  const saved: unknown[] = []
  stubHost({
    '/api/v1/library': {
      items: [audiobookRow('dune', 'Dune')],
      page: 1,
      page_size: 50,
      pages: 1,
      total: 1,
    },
    '/api/v1/library/fields': catalogWithKinds,
    '/api/v1/media-kinds': mediaKinds,
    '/api/v1/session/preferences': async (request: Request) => {
      const patch = (await request.json()) as Record<string, unknown>
      saved.push(patch)
      const merge = (target: unknown, incoming: unknown): unknown => {
        if (incoming === null || typeof incoming !== 'object' || Array.isArray(incoming)) {
          return incoming
        }
        const out: Record<string, unknown> =
          target !== null && typeof target === 'object' && !Array.isArray(target)
            ? { ...(target as Record<string, unknown>) }
            : {}
        for (const [k, v] of Object.entries(incoming)) {
          out[k] = v === null ? null : merge(out[k], v)
        }
        return out
      }
      const prevByKind = {
        ...((document.library as Record<string, unknown>).views_by_kind as Record<string, unknown>),
      }
      const patchByKind = (patch.library as { views_by_kind?: Record<string, unknown> } | undefined)
        ?.views_by_kind
      if (patchByKind !== undefined) {
        for (const [k, v] of Object.entries(patchByKind)) {
          prevByKind[k] = merge(prevByKind[k] ?? structuredClone(noViews), v)
        }
      }
      const mergedDoc = merge(document, patch) as Record<string, unknown>
      document = {
        ...mergedDoc,
        library: {
          ...(mergedDoc.library as Record<string, unknown>),
          views_by_kind: prevByKind,
        },
      }
      return Response.json(document)
    },
  })
  const user = userEvent.setup()

  renderApp(
    <LibraryPage
      onSearch={vi.fn()}
      search={{ ...librarySearch, kind: 'audiobook', view: 'poster' }}
    />,
    {
      session: {
        ...sessionFor('admin'),
        preferences: {
          libraryLayout: null,
          libraryViews: {
            listFacts: null,
            posterFacts: ['rating'],
            posterSize: null,
            tableColumns: null,
          },
          libraryViewsByKind: {},
        },
      },
    },
  )

  const cards = await screen.findByTestId('library-targets-posters')
  expect(within(cards.children[0] as HTMLElement).queryByText('Frank Herbert')).toBeNull()

  await user.click(screen.getByRole('button', { name: 'Options' }))
  const options = await screen.findByRole('dialog', { name: 'Poster options' })
  await user.click(within(options).getByRole('button', { name: 'Use the built-in options' }))

  await waitFor(() => expect(saved).toHaveLength(1))
  expect(saved[0]).toEqual({
    library: {
      views_by_kind: {
        audiobook: { poster: { facts: ['author', 'narrator', 'runtime'], size: null } },
      },
    },
  })
  expect(
    ((document.library as Record<string, unknown>).views as { poster: { facts: string[] } }).poster
      .facts,
  ).toEqual(['rating'])
  await waitFor(() => {
    expect(within(cards.children[0] as HTMLElement).getByText('Frank Herbert')).toBeInTheDocument()
    expect(within(cards.children[0] as HTMLElement).getByText('Scott Brick')).toBeInTheDocument()
    expect(within(cards.children[0] as HTMLElement).getByText('16h 10m')).toBeInTheDocument()
  })
})

test('toggling Descending with an incompatible sort replaces it with title instead of snapping back', async () => {
  stubHost({
    '/api/v1/library': onePage,
    '/api/v1/library/fields': catalogWithKinds,
    '/api/v1/media-kinds': mediaKinds,
  })
  const onSearch = vi.fn()
  const user = userEvent.setup()

  renderApp(
    <LibraryPage
      onSearch={onSearch}
      search={{ ...librarySearch, descending: false, kind: 'movie', sort: 'author' }}
    />,
  )

  await screen.findByText('Arrival')
  await user.click(screen.getByRole('button', { name: 'Descending' }))
  expect(onSearch).toHaveBeenCalledWith({ descending: true, sort: 'title' })

  // Switching to a tab where author IS compatible preserves sort=author.
  await user.click(screen.getByRole('tab', { name: 'Audiobooks' }))
  expect(onSearch).toHaveBeenLastCalledWith({ kind: 'audiobook' })
})

test('legacy sort=kind falls back to title, never requests sort=kind, and shows Title in SortFilter', async () => {
  const { paths } = stubHost({
    '/api/v1/library': onePage,
    '/api/v1/library/fields': catalogWithKinds,
    '/api/v1/media-kinds': mediaKinds,
  })
  const onSearch = vi.fn()
  const user = userEvent.setup()

  renderApp(
    <LibraryPage
      onSearch={onSearch}
      search={{ ...librarySearch, descending: true, kind: 'movie', sort: 'kind' }}
    />,
  )

  await screen.findByText('Arrival')
  expect(paths.some((path) => path.includes('sort=kind'))).toBe(false)
  const order = screen.getByRole('button', { name: /Order/ })
  expect(order).toHaveTextContent('Title')
  expect(order).not.toHaveTextContent('Media type')
  expect(screen.getByRole('button', { name: 'Descending' })).toHaveAttribute(
    'aria-pressed',
    'false',
  )

  await user.click(screen.getByRole('button', { name: 'Descending' }))
  expect(onSearch).toHaveBeenCalledWith({ descending: true, sort: 'title' })
})
