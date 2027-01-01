import { expect, test } from 'vite-plus/test'

import { noPageViews, type PageViews } from '../api/queries'
import {
  rememberCalendar,
  rememberCleanup,
  rememberLibrary,
  rememberWanted,
  resolveAcquisition,
  resolveCalendar,
  resolveCleanup,
  resolveLibrary,
  resolveWanted,
  type LibraryLink,
} from './remembered'

/** A library link stating only `stated`, as a URL would. */
function link(stated: Partial<LibraryLink> = {}): LibraryLink {
  return { query: undefined, ...stated }
}

/**
 * Remembered page views (ADR-0068): what a URL leaves out is what the reader
 * last chose on the page; what a URL states wins.
 */

const library: PageViews['library'] = {
  cutoffUnmet: null,
  descending: true,
  kind: 'movie',
  missingOnly: true,
  monitored: null,
  sort: 'size',
}

test('a bare library link opens on the remembered arrangement, filters and layout', () => {
  expect(resolveLibrary(link(), library, 'table')).toMatchObject({
    cutoffUnmet: false,
    descending: true,
    kind: 'movie',
    missingOnly: true,
    monitored: undefined,
    sort: 'size',
    view: 'table',
  })
})

test('a link to the numbering review is not narrowed by remembered filters, nor remembered', () => {
  const review = resolveLibrary(link({ numberingSuggested: true }), library, 'table')
  expect(review).toMatchObject({ kind: 'movie', missingOnly: false, numberingSuggested: true })
  expect(rememberLibrary(review).view).not.toHaveProperty('numberingSuggested')
})

test('with nothing remembered a bare link is the built-in view', () => {
  expect(resolveLibrary(link())).toMatchObject({
    descending: false,
    kind: 'movie',
    missingOnly: false,
    sort: 'title',
    view: 'poster',
  })
})

test('what a link states wins, one arrangement value at a time', () => {
  const search = resolveLibrary(link({ view: 'list', sort: 'year' }), library, 'table')
  expect(search.view).toBe('list')
  expect(search.sort).toBe('year')
  // A sort named without a direction reads ascending, not with the direction
  // remembered for another sort.
  expect(search.descending).toBe(false)
})

test('a link asking its own question is not narrowed by remembered filters', () => {
  // "The unmonitored titles" link: the remembered missing-only stays out,
  // while the single-kind tab and remembered order still apply.
  expect(resolveLibrary(link({ monitored: false }), library)).toMatchObject({
    kind: 'movie',
    missingOnly: false,
    monitored: false,
    sort: 'size',
  })
  // Search text and tags keep a single resolved kind too.
  expect(resolveLibrary(link({ query: 'dune' }), library).kind).toBe('movie')
  expect(resolveLibrary(link({ tagIds: [3] }), library).kind).toBe('movie')
})

test('what a library change saves is the drawn view, built-in values as not remembered', () => {
  expect(rememberLibrary(resolveLibrary(link()))).toEqual({
    layout: null,
    view: { ...noPageViews.library, kind: 'movie' },
  })
  expect(rememberLibrary(resolveLibrary(link(), library, 'table'))).toEqual({
    layout: 'table',
    view: library,
  })
  // Clearing a filter is remembered as no filter.
  const cleared = { ...resolveLibrary(link(), library), kind: undefined }
  expect(rememberLibrary(cleared).view.kind).toBeNull()
})

test('the calendar opens on its remembered view, anchored the way that view is', () => {
  const remembered = { ...noPageViews.calendar, monitored: true, view: 'month' as const }
  expect(
    resolveCalendar({ anchor: '2026-10-24', kind: undefined, monitored: undefined }, remembered, 1),
  ).toEqual({
    anchor: '2026-10-01',
    days: 14,
    kind: undefined,
    monitored: true,
    view: 'month',
  })
  // A link naming a view and a filter keeps both, and its own anchor.
  expect(
    resolveCalendar(
      { anchor: '2026-10-19', kind: 'series', monitored: undefined, view: 'week' },
      remembered,
      1,
    ),
  ).toEqual({
    anchor: '2026-10-19',
    days: 14,
    kind: 'series',
    monitored: undefined,
    view: 'week',
  })
  expect(
    rememberCalendar({
      anchor: '2026-10-01',
      days: 14,
      kind: undefined,
      monitored: true,
      view: 'agenda',
    }),
  ).toEqual({ days: null, kind: null, monitored: true, view: null })
  // The agenda's length is an arrangement: remembered, and a link's own wins.
  const month = { ...remembered, days: 30 as const }
  expect(
    resolveCalendar({ anchor: '2026-10-24', kind: undefined, monitored: undefined }, month, 1).days,
  ).toBe(30)
  expect(
    resolveCalendar(
      { anchor: '2026-10-24', days: 7, kind: undefined, monitored: undefined },
      month,
      1,
    ).days,
  ).toBe(7)
})

test('Downloads and History remember their filter unless a link names one or a title', () => {
  const bare = { page: 1, state: undefined, target: undefined }
  expect(resolveAcquisition(bare, 'any').state).toBe('any')
  expect(resolveAcquisition({ ...bare, state: 'failed' }, 'any').state).toBe('failed')
  // A title's downloads are every one of them, not the remembered state's.
  expect(resolveAcquisition({ ...bare, target: 'movie:1' }, 'any').state).toBeUndefined()
  expect(resolveAcquisition(bare, null).state).toBeUndefined()
})

test('Wanted and Cleanup resolve and remember the same way', () => {
  expect(
    resolveWanted(
      { kind: undefined, page: 1 },
      { cutoffUnmet: null, kind: 'series', missingOnly: true, pageSize: null },
    ),
  ).toEqual({ cutoffUnmet: false, kind: 'series', missingOnly: true, page: 1 })
  expect(
    resolveWanted(
      { kind: 'movie', page: 1 },
      { cutoffUnmet: null, kind: 'series', missingOnly: true, pageSize: null },
    ),
  ).toEqual({
    cutoffUnmet: false,
    kind: 'movie',
    missingOnly: false,
    page: 1,
  })
  expect(
    rememberWanted({ cutoffUnmet: false, kind: undefined, missingOnly: false, page: 2 }),
  ).toEqual({
    cutoffUnmet: null,
    kind: null,
    missingOnly: null,
  })

  const cleanup = {
    direction: 'desc',
    pageSize: null,
    preset: 'movies',
    sort: 'size',
    status: 'all',
  } as const
  const { pageSize: _size, ...arranged } = cleanup
  expect(resolveCleanup({ page: 1 }, cleanup)).toEqual({ ...arranged, page: 1 })
  // A link naming a status keeps the remembered order but not the preset.
  expect(resolveCleanup({ page: 1, status: 'watched' }, cleanup)).toEqual({
    direction: 'desc',
    page: 1,
    preset: 'all',
    sort: 'size',
    status: 'watched',
  })
  expect(rememberCleanup(resolveCleanup({ page: 1 }))).toEqual({
    direction: null,
    preset: null,
    sort: null,
    status: null,
  })
})

test('resolveLibrary resolves a single enabled kind even when query is set or bookmark is disabled or all', () => {
  expect(
    resolveLibrary(link({ query: 'dune' }), library, 'table', ['movie', 'series', 'audiobook']),
  ).toMatchObject({ kind: 'movie', query: 'dune' })
  expect(
    resolveLibrary(
      link({ kind: 'audiobook', query: 'dune' }),
      { ...library, kind: 'series' },
      'table',
      ['movie', 'series'],
    ),
  ).toMatchObject({ kind: 'series', query: 'dune' })
  expect(
    resolveLibrary(link({ kind: 'all', query: 'dune' }), noPageViews.library, null, [
      'series',
      'movie',
    ]),
  ).toMatchObject({ kind: 'series', query: 'dune' })
  expect(
    resolveLibrary(link({ kind: 'audiobook' }), noPageViews.library, null, ['series', 'movie']),
  ).toMatchObject({ kind: 'series' })
  expect(rememberLibrary({ ...resolveLibrary(link()), kind: 'all' }).view.kind).toBeNull()
})
