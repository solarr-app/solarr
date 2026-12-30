import { act, fireEvent, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { CalendarSearch } from '../../routing/state'
import { setMedia } from '../../test/media'
import { renderApp, sessionFor } from '../../test/render'
import { calendarGridQuery } from '../calendar-page'
import { RequestCalendar } from './request-calendar'

function stubHost(entries: readonly Record<string, unknown>[]) {
  const paths: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const url = new URL(request.url)
      paths.push(url.pathname + url.search)
      if (url.pathname === '/api/v1/requests/calendar') {
        return Promise.resolve(Response.json(entries))
      }
      return Promise.resolve(Response.json({ detail: 'unexpected' }, { status: 404 }))
    }),
  )
  return { paths }
}

function search(overrides: Partial<CalendarSearch> = {}): CalendarSearch {
  return {
    anchor: '2026-12-20',
    days: 14,
    kind: undefined,
    monitored: undefined,
    view: 'agenda',
    ...overrides,
  }
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  Object.defineProperty(document, 'visibilityState', {
    configurable: true,
    value: 'visible',
  })
  fireEvent(document, new Event('visibilitychange'))
})

test('renders requester dates including audiobooks, with availability and without search buttons or library calls', async () => {
  const host = stubHost([
    {
      available: true,
      date: '2026-12-21',
      kind: 'movie',
      label: null,
      namespace: 'tmdb',
      part: null,
      part_label: null,
      title: 'Dune: Part Two',
      value: '693134',
      year: 2024,
    },
    {
      available: false,
      date: '2026-12-24',
      kind: 'audiobook',
      label: null,
      namespace: 'audible',
      part: null,
      part_label: null,
      title: 'Project Hail Mary',
      value: 'us:B08G9PRS1K',
      year: 2021,
    },
    {
      available: false,
      date: '2026-12-25',
      kind: 'series',
      label: 'S02E01',
      namespace: 'tvdb',
      part: 'season:2',
      part_label: 'Season 2',
      title: 'Severance',
      value: '371980',
      year: 2022,
    },
  ])

  renderApp(<RequestCalendar firstDay={1} onSearch={vi.fn()} search={search()} />, {
    session: sessionFor('requester'),
  })

  expect(await screen.findByRole('link', { name: 'Dune: Part Two' })).toHaveAttribute(
    'href',
    '/requests/movie/tmdb/693134',
  )
  expect(screen.getByRole('link', { name: 'Project Hail Mary' })).toHaveAttribute(
    'href',
    '/requests/audiobook/audible/us%3AB08G9PRS1K',
  )
  expect(screen.getByRole('link', { name: 'Severance' })).toHaveAttribute(
    'href',
    '/requests/series/tvdb/371980',
  )
  const table = screen.getByTestId('calendar-entries')
  expect(within(table).getByText('S02E01')).toBeInTheDocument()
  expect(within(table).getByText('Available')).toBeInTheDocument()
  expect(within(table).getByText('Audiobook')).toBeInTheDocument()

  // No search buttons, no library calendar calls.
  expect(screen.queryByRole('button', { name: /search/i })).not.toBeInTheDocument()
  expect(host.paths.every((p) => p.startsWith('/api/v1/requests/calendar'))).toBe(true)
})

test('renders month grid using shared calendar grid without search buttons', async () => {
  setMedia({ [calendarGridQuery]: true })
  stubHost([
    {
      available: true,
      date: '2026-12-21',
      kind: 'movie',
      label: null,
      namespace: 'tmdb',
      part: null,
      part_label: null,
      title: 'Dune: Part Two',
      value: '693134',
      year: 2024,
    },
  ])

  renderApp(
    <RequestCalendar firstDay={1} onSearch={vi.fn()} search={search({ view: 'month' })} />,
    {
      session: sessionFor('requester'),
    },
  )

  expect(await screen.findByTestId('calendar-grid')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Dune: Part Two' })).toHaveAttribute(
    'href',
    '/requests/movie/tmdb/693134',
  )
  expect(screen.queryByRole('button', { name: /search/i })).not.toBeInTheDocument()
})

test('calendar polls every 15 seconds while visible and stops in a hidden tab', async () => {
  vi.useFakeTimers()
  const host = stubHost([])

  renderApp(<RequestCalendar firstDay={1} onSearch={vi.fn()} search={search()} />, {
    session: sessionFor('requester'),
  })
  await act(async () => {
    await vi.advanceTimersByTimeAsync(100)
  })
  expect(host.paths.length).toBe(1)

  await act(async () => {
    await vi.advanceTimersByTimeAsync(15_000)
  })
  expect(host.paths.length).toBe(2)

  Object.defineProperty(document, 'visibilityState', {
    configurable: true,
    value: 'hidden',
  })
  fireEvent(document, new Event('visibilitychange'))

  await act(async () => {
    await vi.advanceTimersByTimeAsync(45_000)
  })
  expect(host.paths.length).toBe(2)
})
