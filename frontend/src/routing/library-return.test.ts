import { expect, test } from 'vite-plus/test'

import { scrollRestorationKey } from './library-return'
import { noPageViews, type LibraryLayout, type PageViews } from '../api/queries'
import { librarySearchDefaults } from './state'

function at(pathname: string, search: Record<string, unknown>, key = 'entry') {
  return { href: `${pathname}?entry=${key}`, pathname, search, state: { __TSR_key: key } }
}

test('the library keeps one scroll place per view, whichever entry reaches it', () => {
  // The sidebar's bare link and the detail page's stated defaults are new
  // history entries asking the same question, so they share a place.
  expect(scrollRestorationKey(at('/library', {}, 'a'))).toBe(
    scrollRestorationKey(at('/library/', { ...librarySearchDefaults }, 'b')),
  )
  // A different filter, order or layout is a different view and starts fresh.
  const base = scrollRestorationKey(at('/library', {}))
  expect(scrollRestorationKey(at('/library', { kind: 'movie' }))).toBe(base)
  expect(scrollRestorationKey(at('/library', { kind: 'series' }))).not.toBe(base)
  expect(scrollRestorationKey(at('/library', { sort: 'year' }))).not.toBe(base)
  // The list scrolls rather than pages, so an old link's page is the same view.
  expect(scrollRestorationKey(at('/library', { page: 2 }))).toBe(base)
  expect(scrollRestorationKey(at('/library', { view: 'list' }))).not.toBe(base)
  // With nothing remembered an explicit poster view is the bare link's view, and
  // an unreadable layout is the bare link.
  expect(scrollRestorationKey(at('/library', { view: 'poster' }))).toBe(base)
  expect(scrollRestorationKey(at('/library', { view: 'grid' }))).toBe(base)
})

function remembering(layout: LibraryLayout | null, library: Partial<PageViews['library']> = {}) {
  return {
    libraryLayout: layout,
    pages: { ...noPageViews, library: { ...noPageViews.library, ...library } },
  }
}

test('a bare library link shares its place with a link naming the remembered view', () => {
  const table = remembering('table', { sort: 'size' })
  const bare = scrollRestorationKey(at('/library', {}), table)

  expect(scrollRestorationKey(at('/library', { view: 'table', sort: 'size' }), table)).toBe(bare)
  expect(scrollRestorationKey(at('/library', { view: 'poster' }), table)).not.toBe(bare)
  expect(scrollRestorationKey(at('/library', {}), remembering('list'))).not.toBe(bare)
  expect(scrollRestorationKey(at('/library', {}), remembering('table'))).not.toBe(bare)
})

test('every other page keeps the router key of its history entry', () => {
  expect(scrollRestorationKey(at('/queue', {}, 'a'))).toBe('a')
  expect(scrollRestorationKey(at('/library/movie/arrival', {}, 'b'))).toBe('b')
})

test('scrollRestorationKey aligns disabled kinds with the fallback kind and normalizes legacy sort=kind', () => {
  const enabled = ['movie', 'series']
  expect(scrollRestorationKey(at('/library', { kind: 'audiobook' }), null, enabled)).toBe(
    scrollRestorationKey(at('/library', { kind: 'movie' }), null, enabled),
  )
  expect(scrollRestorationKey(at('/library', { sort: 'kind' }))).toBe(
    scrollRestorationKey(at('/library', {})),
  )
  expect(scrollRestorationKey(at('/library', { descending: true, sort: 'kind' }))).toBe(
    scrollRestorationKey(at('/library', {})),
  )
})
