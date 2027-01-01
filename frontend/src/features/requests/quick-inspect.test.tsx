import { cleanup, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { RequestCandidate } from '../../api/reads'
import { expectNoAccessibilityViolations } from '../../test/axe'
import { renderApp, sessionFor } from '../../test/render'
import { DiscoveryCard } from './discovery-card'
import { QuickInspect, type QuickInspectProps } from './quick-inspect'
import { TrailerModal } from './trailer-modal'

const TRAILER = 'dQw4w9WgXcQ'

function candidate(overrides: Partial<RequestCandidate> = {}): RequestCandidate {
  return {
    abridged: null,
    authors: [],
    coverAspect: 'poster',
    hasBackdrop: true,
    hasPoster: true,
    holding: null,
    kind: 'movie',
    namespace: 'tmdb',
    narrators: [],
    originalTitle: 'Arrival',
    overview: 'A linguist works with the military.',
    rating: 8.1,
    requestStatus: null,
    title: 'Arrival',
    value: '329865',
    year: 2016,
    ...overrides,
  }
}

function wireTitle(overrides: Readonly<Record<string, unknown>> = {}) {
  return {
    abridged: null,
    authors: [],
    genres: ['Drama'],
    has_backdrop: true,
    has_poster: true,
    holding: null,
    kind: 'movie',
    namespace: 'tmdb',
    narrators: [],
    network: null,
    overview: 'A linguist works with the military.',
    parts: null,
    rating: 8.1,
    requestable: true,
    requests: [],
    runtime_minutes: 116,
    studio: 'Paramount',
    title: 'Arrival',
    trailer_id: TRAILER,
    value: '329865',
    year: 2016,
    ...overrides,
  }
}

function wireRequest(overrides: Readonly<Record<string, unknown>> = {}) {
  return {
    expected: null,
    files: 0,
    id: 10,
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
    ...overrides,
  }
}

function season(number: number, holding: unknown = null) {
  return { holding, key: `season:${number}`, kind: 'season', label: `Season ${number}`, number }
}

const complete = { files: 9, items: 9, so_far: false, status: 'available' }

const severance = candidate({ kind: 'series', title: 'Severance', value: '95396', year: 2022 })

function wireSeries(parts: readonly unknown[], overrides: Readonly<Record<string, unknown>> = {}) {
  return wireTitle({
    kind: 'series',
    network: 'Apple TV+',
    parts,
    studio: null,
    title: 'Severance',
    value: '95396',
    year: 2022,
    ...overrides,
  })
}

/** A host with one title and a weekly limit; a request succeeds unless refused. */
function stubHost(
  title: Readonly<Record<string, unknown>>,
  {
    canRequest = true,
    left = 3,
    refusal,
  }: { canRequest?: boolean; left?: number; refusal?: Response } = {},
) {
  const posted: unknown[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const { pathname } = new URL(request.url)
      if (pathname === '/api/v1/requests/remaining') {
        return Response.json([
          { can_request: canRequest, kind: title['kind'], left, set_up: true, weekly_limit: 5 },
        ])
      }
      if (request.method === 'POST' && pathname === '/api/v1/requests') {
        posted.push(await request.clone().json())
        return refusal ?? Response.json([wireRequest()])
      }
      if (pathname.startsWith('/api/v1/requests/titles/')) {
        return Response.json(
          posted.length > 0 && refusal === undefined && title['parts'] === null
            ? { ...title, requests: [wireRequest()] }
            : title,
        )
      }
      return Response.json([], { status: 404 })
    }),
  )
  return posted
}

/** Two cards, the inspector and the trailer, wired as the feed wires them. */
function Feed({
  mode,
  shown = candidate(),
}: Readonly<{ mode: QuickInspectProps['mode']; shown?: RequestCandidate }>) {
  const other = candidate({ title: 'Dune', value: '438631', year: 2021 })
  const [selected, setSelected] = useState<RequestCandidate | null>(null)
  const [trailerId, setTrailerId] = useState<string | null>(null)
  return (
    <main>
      {[shown, other].map((one) => (
        <DiscoveryCard
          candidate={one}
          isSelected={selected?.value === one.value}
          key={one.value}
          onSelect={setSelected}
        />
      ))}
      {selected === null ? null : (
        <QuickInspect
          candidate={selected}
          from={{ feed: 'popular' }}
          mode={mode}
          onClose={() => setSelected(null)}
          onWatchTrailer={setTrailerId}
        />
      )}
      <TrailerModal
        isOpen={trailerId !== null}
        onClose={() => setTrailerId(null)}
        title={selected?.title ?? ''}
        trailerId={trailerId ?? ''}
      />
    </main>
  )
}

const session = sessionFor('requester')

async function openFeed(mode: QuickInspectProps['mode'], shown?: RequestCandidate) {
  const user = userEvent.setup()
  renderApp(<Feed mode={mode} {...(shown === undefined ? {} : { shown })} />, { session })
  const card = await screen.findByRole('button', {
    name: new RegExp((shown ?? candidate()).title),
  })
  await user.click(card)
  const panel = await screen.findByRole('dialog', {
    name: new RegExp((shown ?? candidate()).title),
  })
  return { card, panel, user }
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const held = (status: 'available' | 'partly_available', soFar = false) => ({
  files: 1,
  items: 2,
  soFar,
  status,
})

test.each([
  ['nothing asked for or held', null, null, null],
  ['a complete title', held('available'), 'available', 'Available'],
  ['all that is out so far', held('available', true), null, 'Available so far'],
  ['a complete title still downloading', held('available'), 'downloading', 'Available'],
  ['some of it', held('partly_available'), null, 'Partly available'],
  ['a download over part of it', held('partly_available'), 'downloading', 'Downloading'],
  ['a search over part of it', held('partly_available'), 'searching', 'Searching'],
  ['a hold over part of it', held('partly_available'), 'on_hold', 'On hold'],
  ['one season here, by its request', held('partly_available'), 'available', 'Partly available'],
  ['a season here, title not marked', null, 'available', null],
  ['asked for and not found', null, 'not_found_yet', 'Requested'],
  ['asked for and not out', null, 'not_out_yet', 'Requested'],
] as const)('a card marks %s', async (_case, holding, requestStatus, badge) => {
  renderApp(
    <DiscoveryCard
      candidate={candidate({ holding, requestStatus })}
      isSelected={false}
      onSelect={() => undefined}
    />,
    { session },
  )

  const card = await screen.findByRole('button', { name: /Arrival/ })
  const tone = card.querySelector('[data-tone]')
  expect(tone?.textContent ?? null).toBe(badge)
})

test('a card names the title once, with its facts, and reports its choice', async () => {
  const onSelect = vi.fn()
  const one = candidate()
  renderApp(<DiscoveryCard candidate={one} isSelected onSelect={onSelect} />, { session })

  const card = await screen.findByRole('button', { name: /^Arrival\s*2016.*Movie.*Rated 8\.1$/ })
  expect(card).toHaveAttribute('aria-pressed', 'true')
  await userEvent.click(card)

  expect(onSelect).toHaveBeenCalledWith(one, card)
  await expectNoAccessibilityViolations(document.body)
})

test('a card without year, rating or poster keeps to what is known', async () => {
  renderApp(
    <DiscoveryCard
      candidate={candidate({ hasPoster: false, rating: null, year: null })}
      isSelected={false}
      onSelect={() => undefined}
    />,
    { session },
  )

  const card = await screen.findByRole('button', { name: /Arrival/ })
  expect(card.querySelector('img')).toBeNull()
  expect(card).not.toHaveTextContent('★')
  expect(card).not.toHaveTextContent('·')
})

test.each(['drawer', 'sheet'] as const)(
  'the %s shows the title, requests a film in one press and says so',
  async (mode) => {
    const posted = stubHost(wireTitle())
    const { panel, user } = await openFeed(mode)

    const request = await within(panel).findByRole('button', { name: 'Request movie' })
    expect(panel).toHaveTextContent('A linguist works with the military.')
    expect(panel).toHaveTextContent('Paramount')
    expect(panel).toHaveTextContent('3 of 5 movies left this week')
    await expectNoAccessibilityViolations(document.body)
    await user.click(request)

    expect(posted).toEqual([{ kind: 'movie', namespace: 'tmdb', parts: [], value: '329865' }])
    if (mode === 'sheet') {
      await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    } else {
      expect(await within(panel).findByText('Requested Arrival.')).toBeVisible()
      expect(await within(panel).findByText('Searching')).toBeVisible()
      expect(within(panel).queryByRole('button', { name: 'Request movie' })).toBeNull()
      await waitFor(() => expect(panel).toContainElement(document.activeElement as HTMLElement))
    }
  },
)

test.each(['drawer', 'sheet'] as const)(
  'Escape closes the %s and gives focus back to its card',
  async (mode) => {
    stubHost(wireTitle())
    const { card, panel, user } = await openFeed(mode)
    await waitFor(() => expect(panel).toContainElement(document.activeElement as HTMLElement))

    await user.keyboard('{Escape}')

    await waitFor(() => expect(panel).not.toBeInTheDocument())
    await waitFor(() => expect(card).toHaveFocus())
  },
)

test('clicking outside the desktop popover dismisses it, while clicking another card switches to it', async () => {
  stubHost(wireTitle())
  const { panel, user } = await openFeed('drawer')

  // Clicking another card switches directly to that title without needing to dismiss first.
  const next = screen.getByRole('button', { name: /Dune/ })
  await user.click(next)
  const dunePanel = await screen.findByRole('dialog', { name: 'Dune' })
  expect(panel).not.toBeInTheDocument()

  // Clicking outside the popover and cards closes it.
  await user.click(screen.getByRole('main'))
  await waitFor(() => expect(dunePanel).not.toBeInTheDocument())
})

test.each(['drawer', 'sheet'] as const)(
  'a trailer over the %s loads nothing until played, and Escape closes only it',
  async (mode) => {
    stubHost(wireTitle())
    const { panel, user } = await openFeed(mode)
    const watch = await within(panel).findByRole('button', { name: 'Watch trailer' })
    await user.click(watch)

    const dialog = await screen.findByRole('dialog', { name: 'Trailer: Arrival' })
    if (mode === 'drawer') {
      const popover = panel.closest<HTMLElement>('[data-placement]')
      expect(popover).not.toBeNull()
      // React Aria's useOverlayPosition defaults to inline zIndex: 100000, which would paint above ModalDialog (z-40).
      expect(Number(popover!.style.zIndex)).toBeLessThan(40)
    }
    expect(document.querySelectorAll('iframe')).toHaveLength(0)
    expect(dialog).toHaveTextContent('youtube-nocookie.com')
    expect(within(dialog).getByRole('link', { name: 'Open on YouTube' })).toHaveAttribute(
      'href',
      `https://www.youtube.com/watch?v=${TRAILER}`,
    )
    await user.click(within(dialog).getByRole('button', { name: 'Play trailer' }))

    const frame = within(dialog).getByTitle('Trailer: Arrival')
    expect(frame).toHaveAttribute(
      'src',
      `https://www.youtube-nocookie.com/embed/${TRAILER}?autoplay=1`,
    )
    expect(frame).toHaveAttribute('referrerpolicy', 'strict-origin-when-cross-origin')

    // The button that was pressed is gone; Escape must still reach the dialog.
    await user.keyboard('{Escape}')
    await waitFor(() => expect(dialog).not.toBeInTheDocument())
    expect(document.querySelectorAll('iframe')).toHaveLength(0)
    expect(panel).toBeInTheDocument()
    await waitFor(() => expect(watch).toHaveFocus())

    // Opened again, it asks again.
    await user.click(watch)
    expect(await screen.findByRole('button', { name: 'Play trailer' })).toBeVisible()
    expect(document.querySelectorAll('iframe')).toHaveLength(0)
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Play trailer' })).toBeNull())
    await waitFor(() => expect(watch).toHaveFocus())

    await user.keyboard('{Escape}')
    await waitFor(() => expect(panel).not.toBeInTheDocument())
  },
)

test.each(['drawer', 'sheet'] as const)(
  'the %s says when a title cannot be requested yet, and still leads to its page',
  async (mode) => {
    stubHost(
      wireSeries([], {
        parts: mode === 'drawer' ? null : [],
        requestable: false,
        trailer_id: null,
      }),
    )
    const { panel } = await openFeed(mode, severance)

    expect(await within(panel).findByText("Can't be requested yet")).toBeVisible()
    expect(within(panel).queryByRole('button', { name: /Request|Watch trailer/ })).toBeNull()
    expect(
      within(panel).getByRole('link', {
        name: mode === 'drawer' ? 'Full page & episode guide' : 'Episodes & info',
      }),
    ).toHaveAttribute('href', '/discover/series/tmdb/95396')
  },
)

test('a series without a single season says why there is nothing to request', async () => {
  stubHost(wireSeries([]))
  const { panel } = await openFeed('drawer', severance)

  expect(await within(panel).findByText('No seasons to request yet.')).toBeVisible()
  expect(within(panel).queryByRole('button', { name: /Request/ })).toBeNull()
})

test('a trailer going away shows neither its gate again nor an empty address', async () => {
  const shown = { onClose: () => undefined, title: 'Arrival' }
  try {
    function Closing() {
      const [trailerId, setTrailerId] = useState<string | null>(TRAILER)
      return (
        <TrailerModal
          {...shown}
          isOpen={trailerId !== null}
          onClose={() => setTrailerId(null)}
          trailerId={trailerId ?? ''}
        />
      )
    }
    const user = userEvent.setup()
    renderApp(<Closing />, { session })
    const dialog = await screen.findByRole('dialog', { name: 'Trailer: Arrival' })
    await user.click(within(dialog).getByRole('button', { name: 'Play trailer' }))
    // Its way out takes a while, which jsdom has no animation for.
    vi.stubGlobal('CSSTransition', class {})
    Object.defineProperty(Element.prototype, 'getAnimations', {
      configurable: true,
      value: () => [{ finished: new Promise(() => undefined), playState: 'running' }],
    })
    await user.click(within(dialog).getByRole('button', { name: 'Dismiss' }))

    await waitFor(() => expect(document.querySelectorAll('iframe')).toHaveLength(0))
    expect(dialog).toBeInTheDocument()
    expect(within(dialog).queryByText('Play trailer')).toBeNull()
    expect(within(dialog).getByText('Open on YouTube')).toHaveAttribute(
      'href',
      `https://www.youtube.com/watch?v=${TRAILER}`,
    )
  } finally {
    Reflect.deleteProperty(Element.prototype, 'getAnimations')
  }
})

test('several open seasons are chosen on the full page, never requested from here', async () => {
  const posted = stubHost(wireSeries([season(1), season(2)]))
  const { panel } = await openFeed('drawer', severance)

  expect(await within(panel).findByRole('link', { name: 'Choose seasons' })).toHaveAttribute(
    'href',
    '/discover/series/tmdb/95396',
  )
  expect(within(panel).queryByRole('button', { name: /Request/ })).toBeNull()
  expect(posted).toEqual([])
})

test('the one season still open is requested by name', async () => {
  const posted = stubHost(wireSeries([season(1, complete), season(2)]))
  const { panel, user } = await openFeed('drawer', severance)

  await user.click(await within(panel).findByRole('button', { name: 'Request Season 2' }))

  await waitFor(() =>
    expect(posted).toEqual([
      { kind: 'series', namespace: 'tmdb', parts: ['season:2'], value: '95396' },
    ]),
  )
})

test('with nothing left this week the request is held back and says why', async () => {
  stubHost(wireTitle(), { left: 0 })
  const { panel } = await openFeed('drawer')

  expect(await within(panel).findByText('You have no requests left this week.')).toBeVisible()
  expect(within(panel).getByRole('button', { name: 'Request movie' })).toBeDisabled()
})

test('a refusal is explained in the panel', async () => {
  stubHost(wireTitle(), {
    refusal: Response.json({ detail: { code: 'not_requestable' } }, { status: 409 }),
  })
  const { panel, user } = await openFeed('drawer')
  await user.click(await within(panel).findByRole('button', { name: 'Request movie' }))

  expect(await within(panel).findByRole('alert')).toHaveTextContent(
    'This could not be requested. Ask your admin.',
  )
})

test('a title that did not load keeps what the feed told, and its link', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => Response.json({ detail: 'no' }, { status: 503 })),
  )
  const { panel } = await openFeed('sheet')

  expect(await within(panel).findByRole('alert')).toHaveTextContent(
    'The metadata source is unavailable right now.',
  )
  expect(panel).toHaveTextContent('A linguist works with the military.')
  expect(within(panel).getByRole('link', { name: 'Full details' })).toBeVisible()
})

test('missing or failed wide art leaves a plain band', async () => {
  stubHost(wireTitle())
  const { panel } = await openFeed('drawer')
  const art = panel.querySelector('img')
  expect(art).toHaveAttribute('src', expect.stringMatching(/\/movie\/tmdb\/329865\/backdrop$/))

  art?.dispatchEvent(new Event('error'))

  await waitFor(() => expect(panel.querySelector('img')).toBeNull())
})

test('an audiobook uses its cover as the backdrop in quick inspect', async () => {
  const book = {
    abridged: false,
    authors: ['Andy Weir'],
    cover_aspect: 'square' as const,
    has_backdrop: false,
    has_poster: true,
    holding: null,
    kind: 'audiobook',
    namespace: 'audible',
    narrators: ['Ray Porter'],
    original_title: 'Project Hail Mary',
    overview: 'A lone astronaut.',
    rating: 4.9,
    request_status: null,
    title: 'Project Hail Mary',
    value: 'B08G9PRS1K',
    year: 2021,
  }
  stubHost(
    wireTitle({
      ...book,
      genres: [],
      parts: null,
      requests: [],
      runtime_minutes: 970,
      trailer_id: null,
    }),
  )
  const { panel } = await openFeed('drawer', {
    ...book,
    coverAspect: book.cover_aspect,
    hasBackdrop: false,
    hasPoster: true,
    originalTitle: book.original_title,
    requestStatus: null,
  })
  const squareFrame = panel.querySelector('.aspect-square')
  expect(squareFrame).not.toBeNull()
  const art = squareFrame?.querySelector('img')
  expect(art).toHaveAttribute(
    'src',
    expect.stringMatching(/\/audiobook\/audible\/B08G9PRS1K\/poster$/),
  )
  expect(art).toHaveClass('object-contain')
  expect(art).not.toHaveClass('object-cover')
  expect(panel.querySelector('.h-28 img.object-cover')).toBeNull()
})

test('an audiobook discovery card renders a square cover without calling media-kinds', async () => {
  const fetchSpy = vi.fn(async (_input: RequestInfo | URL) => Response.json([], { status: 404 }))
  vi.stubGlobal('fetch', fetchSpy)
  renderApp(
    <DiscoveryCard
      candidate={candidate({
        coverAspect: 'square',
        kind: 'audiobook',
        namespace: 'audible',
        title: 'Project Hail Mary',
        value: 'B08G9PRS1K',
        year: 2021,
      })}
      isSelected={false}
      onSelect={() => undefined}
    />,
    { session },
  )

  const card = await screen.findByRole('button', { name: /Project Hail Mary/ })
  const poster = card.querySelector('[data-poster]')
  expect(poster?.className).toContain('aspect-square')
  expect(
    fetchSpy.mock.calls.some(([input]) =>
      String(input instanceof Request ? input.url : input).includes('/api/v1/media-kinds'),
    ),
  ).toBe(false)
})

test('a TV show side drawer expands a season to show its episode overviews', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const url = new URL(request.url)
      if (
        url.pathname.endsWith('/parts/season%3A1/items') ||
        url.pathname.endsWith('/parts/season:1/items')
      ) {
        return Response.json([
          {
            air_date: '2022-02-18',
            code: 'S01E01',
            number: 1,
            overview: 'Mark leads a team of office workers.',
            runtime_minutes: 57,
            title: 'Good News About Hell',
          },
        ])
      }
      if (url.pathname === '/api/v1/requests/remaining') {
        return Response.json([{ kind: 'series', left: 3, set_up: true, weekly_limit: 5 }])
      }
      return Response.json(
        wireSeries([
          { holding: null, key: 'season:1', kind: 'season', label: 'Season 1', number: 1 },
        ]),
      )
    }),
  )
  const { panel, user } = await openFeed('drawer', severance)
  const seasonButton = await within(panel).findByRole('button', { name: 'Season 1' })
  await user.click(seasonButton)

  expect(await within(panel).findByText('Good News About Hell')).toBeInTheDocument()
  expect(within(panel).getByText('Mark leads a team of office workers.')).toBeInTheDocument()
})

test('mobile sheet closes automatically when a request succeeds, and stays open on refusal', async () => {
  stubHost(wireTitle())
  const { user } = await openFeed('sheet')
  const sheet = screen.getByRole('dialog')
  await user.click(await within(sheet).findByRole('button', { name: 'Request movie' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

  cleanup()
  stubHost(wireTitle(), {
    refusal: Response.json(
      { detail: { code: 'limit_reached', left: 0, message: 'This is over your weekly limit.' } },
      { status: 409 },
    ),
  })
  const second = await openFeed('sheet')
  const secondSheet = screen.getByRole('dialog')
  await second.user.click(await within(secondSheet).findByRole('button', { name: 'Request movie' }))
  expect(await within(secondSheet).findByText(/This is over your weekly limit/)).toBeInTheDocument()
  expect(screen.getByRole('dialog')).toBeInTheDocument()
})

test('Viewer sees QuickInspect read-only with zero Request or Choose seasons actions', async () => {
  stubHost(wireTitle(), { canRequest: false })
  const user = userEvent.setup()
  const movieView = renderApp(<Feed mode="drawer" />, { session: sessionFor('viewer') })
  await user.click(await screen.findByRole('button', { name: /Arrival/ }))
  const moviePanel = await screen.findByRole('dialog', { name: 'Arrival' })
  expect(await within(moviePanel).findByText('Paramount')).toBeInTheDocument()
  expect(within(moviePanel).queryByRole('button', { name: /^Request\b/i })).toBeNull()
  expect(within(moviePanel).queryByText(/left this week|weekly limit/i)).toBeNull()
  expect(
    within(moviePanel).getByRole('link', { name: 'Full page & release dates' }),
  ).toBeInTheDocument()
  movieView.unmount()

  stubHost(wireSeries([season(1), season(2)]), { canRequest: false })
  renderApp(<Feed mode="drawer" shown={severance} />, { session: sessionFor('viewer') })
  await user.click(await screen.findByRole('button', { name: /Severance/ }))
  const seriesPanel = await screen.findByRole('dialog', { name: 'Severance' })
  expect(await within(seriesPanel).findByRole('button', { name: 'Season 1' })).toBeInTheDocument()
  expect(within(seriesPanel).queryByRole('link', { name: 'Choose seasons' })).toBeNull()
  expect(within(seriesPanel).queryByRole('button', { name: /^Request\b/i })).toBeNull()
  expect(within(seriesPanel).queryByText(/left this week|weekly limit/i)).toBeNull()
})
