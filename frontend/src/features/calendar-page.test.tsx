import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vite-plus/test'

import {
  calendarAnchorOf,
  calendarWindowOf,
  localIsoDate,
  shiftCalendarAnchor,
  shiftIsoDate,
} from '../routing/search'
import type { CalendarSearch } from '../routing/state'
import { expectNoAccessibilityViolations } from '../test/axe'
import { setMedia } from '../test/media'
import { mediaKinds } from '../test/media-kinds'
import { renderApp } from '../test/render'
import { CalendarPage, calendarGridQuery } from './calendar-page'

/**
 * The calendar as a grid.
 *
 * The window is not a fixture here: whether a dated thing is expected, due or
 * missing is a fact about today, so the rows are written relative to the day
 * the suite runs. The grid's own geometry is checked against a fixed month,
 * because the weeks a month occupies do not move.
 */

type Bodies = Readonly<Record<string, unknown>>

function stubHost(bodies: Bodies): { paths: string[] } {
  const paths: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const url = new URL(request.url)
      // Every host answers which media kinds it runs; what a test counts is its own reads.
      if (url.pathname === '/api/v1/media-kinds') return Promise.resolve(Response.json(mediaKinds))
      paths.push(url.pathname + url.search)
      const body = bodies[url.pathname]
      if (body === undefined)
        return Promise.resolve(Response.json({ detail: 'no' }, { status: 404 }))
      return Promise.resolve(Response.json(body))
    }),
  )
  return { paths }
}

function entry(overrides: Readonly<Record<string, unknown>>) {
  return {
    date: '1994-01-05',
    has_file: false,
    item: 'item:v1:W1sidHZkYiIsIjcwNzI2Il0sWyJlcGlzb2RlIiwiMXgxIl1d',
    key: 'babylon-5',
    kind: 'series',
    label: 'S01E01',
    monitored: true,
    owner: 'tv',
    // What the host answers for a monitored, fileless row dated before its today.
    state: 'missing',
    target: 'tv/babylon-5',
    title: 'Babylon 5',
    ...overrides,
  }
}

function search(overrides: Partial<CalendarSearch> = {}): CalendarSearch {
  return {
    anchor: '1994-01-01',
    days: 14,
    kind: undefined,
    monitored: undefined,
    view: 'agenda',
    ...overrides,
  }
}

const today = localIsoDate(new Date())

// January 1994 opened on a Saturday, so an `en` month grid (weeks opening on
// Sunday) runs from 26 December to 5 February: six whole weeks.
const januaryWindow = { end: '1994-02-05', start: '1993-12-26' }
const sundays = { agendaDays: 14, firstDay: 7 }

test('a month view asks the host for the whole weeks the month occupies', async () => {
  setMedia({ [calendarGridQuery]: true })
  const host = stubHost({ '/api/v1/calendar': { ...januaryWindow, entries: [] } })

  renderApp(<CalendarPage firstDay={7} onSearch={vi.fn()} search={search({ view: 'month' })} />)

  await screen.findByTestId('calendar-grid')
  expect(host.paths[0]).toContain(`start=${januaryWindow.start}`)
  expect(host.paths[0]).toContain(`end=${januaryWindow.end}`)
})

test('the month grid is a table of weeks with a weekday header and dated cells', async () => {
  setMedia({ [calendarGridQuery]: true })
  stubHost({
    '/api/v1/calendar': {
      ...januaryWindow,
      entries: [
        entry({ date: '1994-01-05' }),
        entry({
          date: '1994-01-26',
          has_file: true,
          item: null,
          key: 'arrival',
          kind: 'movie',
          label: 'theatrical',
          owner: 'movie',
          state: 'present',
          target: 'movie/arrival',
          title: 'Arrival',
        }),
      ],
    },
  })

  const { container } = renderApp(
    <CalendarPage firstDay={7} onSearch={vi.fn()} search={search({ view: 'month' })} />,
  )

  const grid = await screen.findByTestId('calendar-grid')
  // Seven columns named by the locale's own weekdays, in the locale's order.
  expect(
    within(grid)
      .getAllByRole('columnheader')
      .map((cell) => cell.textContent),
  ).toEqual(['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'])
  // Six weeks of a real table body, not a wall of divs.
  expect(within(grid).getAllByRole('row')).toHaveLength(7)
  expect(grid).toHaveTextContent('Babylon 5')
  // Both media types are dated by the same read; a movie contributes a release.
  expect(grid).toHaveTextContent('theatrical')
  expect(within(grid).getByRole('link', { name: 'Arrival' })).toBeInTheDocument()

  await expectNoAccessibilityViolations(container)
})

test('every state is a word in the cell, not only a colour, and the legend says so', async () => {
  stubHost({
    '/api/v1/calendar': {
      end: shiftIsoDate(today, 13),
      entries: [
        entry({ date: shiftIsoDate(today, 1), label: 'S01E05', state: 'upcoming' }),
        entry({ date: today, label: 'S01E04', state: 'awaiting' }),
        entry({ date: shiftIsoDate(today, -1), label: 'S01E03', state: 'missing' }),
        entry({ date: shiftIsoDate(today, -2), has_file: true, label: 'S01E02', state: 'present' }),
        // Monitoring wins over the file: an unwatched title is nobody's work.
        entry({
          date: shiftIsoDate(today, -3),
          has_file: true,
          label: 'S01E01',
          monitored: false,
          state: 'not_monitored',
        }),
        entry({
          date: shiftIsoDate(today, -4),
          label: 'S01E00',
          monitored: false,
          state: 'not_monitored',
        }),
      ],
      start: today,
    },
  })

  const { container } = renderApp(
    <CalendarPage firstDay={7} onSearch={vi.fn()} search={search({ anchor: today })} />,
  )

  await screen.findByTestId('calendar-entries')
  for (const [label, state] of [
    ['S01E05', 'Expected'],
    ['S01E04', 'Due today'],
    ['S01E03', 'Missing'],
    ['S01E02', 'Have it'],
    ['S01E01', 'Not monitored'],
    ['S01E00', 'Not monitored'],
  ] as const) {
    expect(
      within(screen.getByText(label).closest('tr') as HTMLElement).getByText(state),
    ).toBeInTheDocument()
  }

  // The legend is with the grid rather than below the fold, and it explains
  // every word the grid can print.
  const legend = screen.getByRole('group', { name: 'What each colour says' })
  expect(within(legend).getByText('The date has passed and no file arrived.')).toBeInTheDocument()
  expect(within(legend).getByText('Dated today, nothing imported yet.')).toBeInTheDocument()
  expect(within(legend).getByText('Dated later than today.')).toBeInTheDocument()
  expect(within(legend).getByText('The file is on disk.')).toBeInTheDocument()
  expect(within(legend).getByText('Solarr is not watching this one.')).toBeInTheDocument()

  await expectNoAccessibilityViolations(container)
})

test("the state is the host's, not one derived from the browser's date", async () => {
  // Near midnight the host's date can trail the browser's: the sweep has not
  // searched yesterday's (to the browser) episode yet, so it is not missing.
  stubHost({
    '/api/v1/calendar': {
      end: shiftIsoDate(today, 13),
      entries: [entry({ date: shiftIsoDate(today, -1), label: 'S02E01', state: 'awaiting' })],
      start: shiftIsoDate(today, -1),
    },
  })

  renderApp(<CalendarPage firstDay={7} onSearch={vi.fn()} search={search({ anchor: today })} />)

  await screen.findByTestId('calendar-entries')
  const row = screen.getByText('S02E01').closest('tr') as HTMLElement
  expect(within(row).getByText('Due today')).toBeInTheDocument()
  expect(within(row).queryByText('Missing')).not.toBeInTheDocument()
})

test('a day with more events than the cell budget collapses the rest to a count', async () => {
  setMedia({ [calendarGridQuery]: true })
  stubHost({
    '/api/v1/calendar': {
      ...januaryWindow,
      entries: Array.from({ length: 5 }, (_, index) =>
        entry({ item: `s01e0${index + 1}`, label: `S01E0${index + 1}` }),
      ),
    },
  })

  const { container } = renderApp(
    <CalendarPage firstDay={7} onSearch={vi.fn()} search={search({ view: 'month' })} />,
  )

  const grid = await screen.findByTestId('calendar-grid')
  expect(grid).toHaveTextContent('S01E03')
  // The overflow is absent from the document, not merely hidden by layout.
  expect(within(grid).queryByText('S01E04')).not.toBeInTheDocument()
  expect(within(grid).queryByText('S01E05')).not.toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: '2 more that day' }))
  expect(within(grid).getByText('S01E04')).toBeInTheDocument()
  expect(within(grid).getByText('S01E05')).toBeInTheDocument()

  await expectNoAccessibilityViolations(container)
})

test('the arrangement and the anchor day are the URL, so a link reproduces the view', async () => {
  setMedia({ [calendarGridQuery]: true })
  stubHost({ '/api/v1/calendar': { ...januaryWindow, entries: [] } })
  const onSearch = vi.fn()

  renderApp(<CalendarPage firstDay={7} onSearch={onSearch} search={search({ view: 'month' })} />)
  await screen.findByTestId('calendar-grid')

  await userEvent.click(screen.getByRole('radio', { name: 'Week' }))
  expect(onSearch).toHaveBeenCalledWith({ view: 'week' })

  // Moving is a step of the current arrangement: a month at a time in a month.
  await userEvent.click(screen.getByRole('button', { name: 'Later' }))
  expect(onSearch).toHaveBeenCalledWith({ anchor: '1994-02-01' })
  await userEvent.click(screen.getByRole('button', { name: 'Earlier' }))
  expect(onSearch).toHaveBeenCalledWith({ anchor: '1993-12-01' })
  await userEvent.click(screen.getByRole('button', { name: 'Today' }))
  expect(onSearch).toHaveBeenCalledWith({ anchor: today })
})

test('an anchor is normalised so two links to the same window are the same link', () => {
  // Any day of a month anchors that month; any day of a week anchors its start.
  expect(calendarAnchorOf('month', '1994-01-17', 7)).toBe('1994-01-01')
  expect(calendarAnchorOf('week', '1994-01-05', 7)).toBe('1994-01-02')
  expect(calendarAnchorOf('agenda', '1994-01-05', 7)).toBe('1994-01-05')

  expect(calendarWindowOf('month', '1994-01-01', sundays)).toEqual(januaryWindow)
  expect(calendarWindowOf('week', '1994-01-02', sundays)).toEqual({
    end: '1994-01-08',
    start: '1994-01-02',
  })
  expect(calendarWindowOf('agenda', '1994-01-05', sundays)).toEqual({
    end: '1994-01-18',
    start: '1994-01-05',
  })

  expect(shiftCalendarAnchor('month', '1994-01-01', 1, 14)).toBe('1994-02-01')
  expect(shiftCalendarAnchor('week', '1994-01-02', -1, 14)).toBe('1993-12-26')
  expect(shiftCalendarAnchor('agenda', '1994-01-05', 1, 14)).toBe('1994-01-19')
})

test("the reader's first weekday and agenda length cut the windows", () => {
  // Weeks opening on Monday: January 1994's grid runs 27 December to 6 February.
  const mondays = { agendaDays: 14, firstDay: 1 }
  expect(calendarAnchorOf('week', '1994-01-05', 1)).toBe('1994-01-03')
  expect(calendarWindowOf('month', '1994-01-01', mondays)).toEqual({
    end: '1994-02-06',
    start: '1993-12-27',
  })
  // A week's agenda is seven days, and moving moves by seven.
  expect(calendarWindowOf('agenda', '1994-01-05', { ...mondays, agendaDays: 7 })).toEqual({
    end: '1994-01-11',
    start: '1994-01-05',
  })
  expect(shiftCalendarAnchor('agenda', '1994-01-05', -1, 30)).toBe('1993-12-06')
})

test("the agenda's length is chosen beside the view, and a grid has none", async () => {
  setMedia({ [calendarGridQuery]: true })
  const host = stubHost({
    '/api/v1/calendar': { end: '1994-01-30', entries: [], start: '1994-01-01' },
  })
  const onSearch = vi.fn()
  const { unmount } = renderApp(
    <CalendarPage firstDay={7} onSearch={onSearch} search={search({ days: 30 })} />,
  )
  await waitFor(() => expect(host.paths[0]).toContain('end=1994-01-30'))

  await userEvent.click(screen.getByRole('button', { name: /30 days/ }))
  await userEvent.click(await screen.findByRole('option', { name: '7 days' }))
  expect(onSearch).toHaveBeenCalledWith({ days: 7 })
  unmount()

  renderApp(<CalendarPage firstDay={7} onSearch={vi.fn()} search={search({ view: 'month' })} />)
  await screen.findByTestId('calendar-grid')
  expect(screen.queryByRole('button', { name: /days/ })).toBeNull()
})

test('a grid asked for at a phone width is listed by day instead, and says why', async () => {
  setMedia({ [calendarGridQuery]: false })
  stubHost({
    '/api/v1/calendar': { ...januaryWindow, entries: [entry({})] },
  })

  renderApp(<CalendarPage firstDay={7} onSearch={vi.fn()} search={search({ view: 'month' })} />)

  expect(await screen.findByTestId('calendar-entries')).toBeInTheDocument()
  expect(screen.queryByTestId('calendar-grid')).not.toBeInTheDocument()
  expect(
    screen.getByText(
      'A seven-column grid cannot be read at this width, so the window is listed by day.',
    ),
  ).toBeInTheDocument()
})

test('a window nothing is dated in still renders its days and says it is empty', async () => {
  setMedia({ [calendarGridQuery]: true })
  stubHost({ '/api/v1/calendar': { ...januaryWindow, entries: [] } })

  renderApp(<CalendarPage firstDay={7} onSearch={vi.fn()} search={search({ view: 'month' })} />)

  // An imported library can carry no air dates at all, so the empty window is a
  // real answer rather than a failure: the grid is still there to be moved.
  expect(await screen.findByText('Nothing is dated in this window.')).toBeInTheDocument()
  expect(screen.getByTestId('calendar-grid')).toBeInTheDocument()
})
