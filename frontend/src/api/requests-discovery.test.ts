import { QueryClient } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createElement, useState } from 'react'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { Route } from '../routes/requests.index'
import { expectNoAccessibilityViolations } from '../test/axe'
import { BottomSheet, Button } from '../ui'
import { requestableBackdropUrl } from './artwork'
import { discoverRequestableQuery, requestablePartItemsQuery } from './queries'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function stubHost(body: unknown) {
  const paths: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const url = new URL(request.url)
      paths.push(url.pathname + url.search)
      return Response.json(body)
    }),
  )
  return paths
}

test('a backdrop is addressed on this host, with the identifier escaped', () => {
  const url = new URL(requestableBackdropUrl('movie', 'tmdb', 'a/b'), location.href)

  expect(url.origin).toBe(location.origin)
  expect(url.pathname).toBe('/api/v1/requests/titles/movie/tmdb/a%2Fb/backdrop')
})

test('a discovery page asks for its kind, feed and page, and reads what the host answers', async () => {
  const paths = stubHost({
    has_more: true,
    items: [
      {
        abridged: null,
        authors: [],
        has_backdrop: true,
        has_poster: false,
        holding: null,
        kind: 'series',
        namespace: 'tmdb',
        narrators: [],
        original_title: 'Severance',
        overview: '',
        rating: 8.4,
        request_status: 'searching',
        title: 'Severance',
        value: '95396',
        year: 2022,
      },
    ],
    unavailable_kinds: ['audiobook'],
    unsupported_kinds: ['movie'],
  })
  const options = discoverRequestableQuery('all', 'top_rated', 2)

  const page = await new QueryClient().fetchQuery(options)

  expect(paths).toEqual(['/api/v1/requests/discover?feed=top_rated&kind=all&page=2'])
  expect(page).toMatchObject({
    hasMore: true,
    unavailableKinds: ['audiobook'],
    unsupportedKinds: ['movie'],
  })
  expect(page.items[0]).toMatchObject({
    hasBackdrop: true,
    rating: 8.4,
    requestStatus: 'searching',
  })
  expect(options.refetchInterval).toBeFalsy()
})

test("a part's items are read once when asked for and never polled", async () => {
  const paths = stubHost([
    {
      air_date: '2022-02-18',
      code: 'S01E01',
      number: 1,
      overview: 'Mark leads a team.',
      runtime_minutes: 57,
      title: 'Good News About Hell',
    },
  ])
  const options = requestablePartItemsQuery('series', 'tmdb', '95396', 'season:1')

  const items = await new QueryClient().fetchQuery(options)

  expect(paths).toEqual(['/api/v1/requests/titles/series/tmdb/95396/parts/season%3A1/items'])
  expect(items).toEqual([
    {
      airDate: '2022-02-18',
      code: 'S01E01',
      number: 1,
      overview: 'Mark leads a team.',
      runtimeMinutes: 57,
      title: 'Good News About Hell',
    },
  ])
  expect(options.refetchInterval).toBe(false)
})

test('the requests address keeps canonical list params and legacy discovery params, dropping unknown values', () => {
  const read = Route.options.validateSearch as (search: Record<string, unknown>) => object

  expect(
    read({
      feed: 'upcoming',
      hideAvailable: 'true',
      kind: 'all',
      media: 'movie',
      q: 'arrakis',
      query: 'dune',
      status: 'active',
      tab: 'requests',
    }),
  ).toStrictEqual({
    feed: 'upcoming',
    hideAvailable: true,
    kind: 'all',
    media: 'movie',
    q: 'arrakis',
    query: 'dune',
    status: 'active',
    tab: 'requests',
  })
  expect(
    read({
      feed: 'newest',
      hideAvailable: 'yes',
      kind: '',
      media: '',
      q: 7,
      query: 3,
      status: 'bogus',
      tab: 'unknown',
    }),
  ).toStrictEqual({
    feed: undefined,
    hideAvailable: undefined,
    kind: undefined,
    media: undefined,
    q: undefined,
    query: undefined,
    status: undefined,
    tab: undefined,
  })
})

function SheetHarness() {
  const [isOpen, setOpen] = useState(false)
  return createElement(
    'div',
    null,
    createElement(Button, { onPress: () => setOpen(true) }, 'Inspect'),
    createElement(BottomSheet, {
      children: createElement(Button, null, 'Request'),
      isOpen,
      onOpenChange: setOpen,
      title: 'Arrival',
    }),
  )
}

test('a bottom sheet holds focus, closes on Escape and gives focus back', async () => {
  const user = userEvent.setup()
  render(createElement(SheetHarness))
  const trigger = screen.getByRole('button', { name: 'Inspect' })

  await user.click(trigger)
  const sheet = screen.getByRole('dialog', { name: 'Arrival' })
  await expectNoAccessibilityViolations(document.body)
  await user.tab()
  await user.tab()
  await user.tab()
  expect(sheet.contains(document.activeElement)).toBe(true)

  await user.keyboard('{Escape}')

  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  await waitFor(() => expect(document.activeElement).toBe(trigger))
})
