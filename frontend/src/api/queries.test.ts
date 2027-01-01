import { afterEach, expect, test, vi } from 'vite-plus/test'

import type {
  CalendarWindow,
  HistoryRow,
  LibraryRow,
  PageEnvelope,
  QueueRow,
  TargetDetail,
} from './reads'
import type { SessionResponse } from './generated/types.gen'
import {
  calendarQuery,
  historyQuery,
  libraryFieldsQuery,
  libraryQuery,
  mediaKindsQuery,
  queueQuery,
  targetQuery,
  noPageViews,
  toPageViews,
  toPageViewsPatch,
  toSession,
} from './queries'
import { applyChange } from './preferences'
import { mediaKinds } from '../test/media-kinds'

/**
 * Guards the generated client against the host's real payloads: the response
 * style the SDK types promise has to be the shape these query functions read,
 * and every request has to carry the filters and paging the host expects.
 */

const libraryPage = {
  items: [
    {
      details: { added: '2024-01-01T00:00:00Z', monitored: true, path: '/movies/arrival' },
      file_count: 1,
      item_count: 1,
      key: 'arrival',
      kind: 'movie',
      missing_count: 0,
      monitored: true,
      owner: 'movie',
      sort_title: 'arrival',
      target: 'movie/arrival',
      title: 'Arrival',
      year: 2016,
      size_on_disk: 4_500_000_000,
      quality_profile: 'HD-1080p',
      status: 'Released',
      network: 'Lava Bear Films',
      release: null,
      last_aired: '2016-11-11',
      rating: 7.9,
    },
    {
      details: null,
      file_count: 0,
      item_count: 2,
      key: 'babylon-5',
      kind: 'series',
      missing_count: 2,
      monitored: false,
      owner: 'tv',
      sort_title: 'babylon 5',
      target: 'tv/babylon-5',
      title: 'Babylon 5',
      year: null,
      size_on_disk: 0,
      quality_profile: 'Any',
      status: null,
      network: null,
      release: '2999-01-01',
      last_aired: null,
      rating: null,
    },
  ],
  page: 2,
  page_size: 50,
  pages: 4,
  total: 175,
}

function capture() {
  const requests: URL[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const url = new URL(request.url)
      requests.push(url)
      return Promise.resolve(Response.json(bodyFor(url.pathname)))
    }),
  )
  return requests
}

function bodyFor(pathname: string): unknown {
  if (pathname === '/api/v1/library') return libraryPage
  if (pathname === '/api/v1/library/movie/arrival') {
    return {
      aired: null,
      assigned_profile: null,
      release: null,
      details: { added: '2024-01-01T00:00:00Z', monitored: true, path: '/movies/arrival' },
      effective_profile: 'any',
      future_items: null,
      file_count: 1,
      item_count: 2,
      items: [
        {
          acquisition: { state: 'imported' },
          dated: null,
          file: {
            path: '/movies/arrival/arrival.mkv',
            quality: 'bluray-1080p',
            release_title: 'Arrival.2016.1080p',
            size: 8_000_000_000,
            incomplete: false,
            parts: [
              {
                path: '/movies/arrival/arrival.mkv',
                role: 'primary',
                size: 8_000_000_000,
                position: 0,
                missing: false,
              },
            ],
          },
          group: null,
          key: 'default',
          label: 'Arrival',
          monitored: true,
          ordering: [0],
          wanted_reason: null,
        },
        {
          acquisition: null,
          dated: null,
          file: null,
          group: null,
          key: 'extended',
          label: 'Extended',
          monitored: false,
          ordering: [1],
          wanted_reason: 'no file is present',
        },
      ],
      key: 'arrival',
      kind: 'movie',
      metadata: {
        alternate_titles: [{ source: 'tmdb', title: 'Story of Your Life' }],
        certification: 'PG-13',
        genres: ['Science Fiction'],
        identifiers: [{ namespace: 'tmdb', value: '329865' }],
        network: '',
        original_language: 'en',
        original_title: 'Arrival',
        overview: 'A linguist is recruited to communicate with extraterrestrials.',
        provider: 'tmdb-main',
        ratings: [{ source: 'tmdb', value: 7.6, votes: 18_000 }],
        refreshed: '2024-01-01T00:00:00Z',
        runtime_minutes: 116,
        status: 'Released',
        studio: 'FilmNation Entertainment',
      },
      missing_count: 1,
      monitored: true,
      owner: 'movie',
      target: 'movie/arrival',
      title: 'Arrival',
      year: 2016,
    }
  }
  if (pathname === '/api/v1/calendar') {
    return {
      end: '1994-02-10',
      entries: [
        {
          date: '1994-01-26',
          has_file: false,
          item: 's01e01',
          key: 'babylon-5',
          kind: 'series',
          label: 'S01E01',
          monitored: false,
          owner: 'tv',
          state: 'not_monitored',
          target: 'tv/babylon-5',
          title: 'Babylon 5',
        },
      ],
      start: '1994-01-26',
    }
  }
  if (pathname === '/api/v1/queue') {
    return {
      items: [
        {
          download_client: 'qbittorrent',
          import_failures: [],
          files: [],
          format_score: 0,
          id: 'acq-1',
          indexer: 'local',
          items: ['default'],
          key: 'arrival',
          matched_formats: [],
          message: '',
          owner: 'movie',
          profile: 'any',
          quality: 'bluray-1080p',
          query: 'Arrival 2016',
          rejections: [],
          release: { protocol: 'torrent', seeders: 12, size: 8_000_000_000, title: 'Arrival.2016' },
          state: 'grabbed',
          target: 'movie/arrival',
        },
      ],
      page: 1,
      page_size: 50,
      pages: 1,
      total: 1,
    }
  }
  if (pathname === '/api/v1/history') {
    return {
      items: [
        {
          acquisition: 'acq-1',
          items: ['default'],
          key: 'arrival',
          message: '',
          owner: 'movie',
          position: 7,
          quality: 'bluray-1080p',
          recorded: '2024-01-01T09:41:00Z',
          release_title: 'Arrival.2016',
          removed: false,
          state: 'grabbed',
          target: 'movie/arrival',
          title: 'Arrival',
        },
        {
          acquisition: 'acq-gone',
          items: [],
          // The target is gone, so its two halves are null with it.
          key: null,
          message: 'no release was chosen',
          owner: null,
          position: 6,
          quality: null,
          // Written before the host recorded a time; unknown stays unknown.
          recorded: null,
          release_title: null,
          removed: true,
          state: 'failed',
          target: null,
          title: '',
        },
      ],
      page: 1,
      page_size: 50,
      pages: 1,
      total: 2,
    }
  }
  throw new Error(`no fixture for ${pathname}`)
}

/** Drives a query's own function, so the test exercises the real request path. */
async function run<TData>(options: { queryFn?: unknown }): Promise<TData> {
  const { queryFn } = options
  if (typeof queryFn !== 'function') throw new Error('the query has no query function')
  return (queryFn as (context: never) => Promise<TData>)(undefined as never)
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('the library query sends its filters and reads the host paging envelope', async () => {
  const requests = capture()

  const page = await run<PageEnvelope<LibraryRow>>(
    libraryQuery({ descending: true, kind: 'movie', monitored: true, page: 2, query: 'arr' }),
  )

  const sent = requests[0]
  expect(sent?.pathname).toBe('/api/v1/library')
  expect(sent?.searchParams.get('kind')).toBe('movie')
  expect(sent?.searchParams.get('query')).toBe('arr')
  expect(sent?.searchParams.get('monitored')).toBe('true')
  expect(sent?.searchParams.get('descending')).toBe('true')
  expect(sent?.searchParams.get('page')).toBe('2')
  expect(sent?.searchParams.get('page_size')).toBe('50')
  expect(page).toEqual({
    items: [
      {
        author: undefined,
        fileCount: 1,
        itemCount: 1,
        key: 'arrival',
        kind: 'movie',
        missingCount: 0,
        monitored: true,
        narrator: undefined,
        owner: 'movie',
        poster: undefined,
        runtimeMinutes: undefined,
        tagIds: [],
        target: 'movie/arrival',
        title: 'Arrival',
        year: 2016,
        added: '2024-01-01T00:00:00Z',
        network: 'Lava Bear Films',
        path: '/movies/arrival',
        qualityProfile: 'HD-1080p',
        rating: 7.9,
        release: null,
        lastAired: '2016-11-11',
        sizeOnDisk: 4_500_000_000,
        status: 'Released',
      },
      {
        author: undefined,
        fileCount: 0,
        itemCount: 2,
        key: 'babylon-5',
        kind: 'series',
        missingCount: 2,
        monitored: false,
        narrator: undefined,
        owner: 'tv',
        poster: undefined,
        runtimeMinutes: undefined,
        tagIds: [],
        target: 'tv/babylon-5',
        title: 'Babylon 5',
        year: null,
        added: null,
        network: null,
        path: null,
        qualityProfile: 'Any',
        rating: null,
        release: '2999-01-01',
        lastAired: null,
        sizeOnDisk: 0,
        status: null,
      },
    ],
    // The host's totals, not a count of the rows this page happens to hold.
    page: 2,
    pageSize: 50,
    pages: 4,
    total: 175,
  })
})

test('an absent filter is omitted rather than sent as an empty value', async () => {
  const requests = capture()

  await run(libraryQuery())

  const sent = requests[0]
  expect(sent?.searchParams.has('kind')).toBe(false)
  expect(sent?.searchParams.has('monitored')).toBe(false)
  expect(sent?.searchParams.get('sort')).toBe('title')
})

test('the target read arrives joined, including a file, an item state and a reason', async () => {
  capture()

  const detail = await run<TargetDetail>(targetQuery('movie', 'arrival'))

  expect(detail).toMatchObject({
    assignedProfile: null,
    effectiveProfile: 'any',
    fileCount: 1,
    itemCount: 2,
    kind: 'movie',
    missingCount: 1,
    path: '/movies/arrival',
    title: 'Arrival',
  })
  // The provider's answer, kept as it came: a blank network is the provider's
  // own blank, and the snapshot says whose it is and when it was fetched.
  expect(detail.metadata).toEqual({
    alternateTitles: [{ source: 'tmdb', title: 'Story of Your Life' }],
    certification: 'PG-13',
    genres: ['Science Fiction'],
    identifiers: [{ namespace: 'tmdb', value: '329865' }],
    network: '',
    originalLanguage: 'en',
    originalTitle: 'Arrival',
    overview: 'A linguist is recruited to communicate with extraterrestrials.',
    provider: 'tmdb-main',
    ratings: [{ source: 'tmdb', value: 7.6, votes: 18_000 }],
    refreshed: '2024-01-01T00:00:00Z',
    runtimeMinutes: 116,
    status: 'Released',
    studio: 'FilmNation Entertainment',
  })
  expect(detail.items).toEqual([
    {
      acquisitionState: 'imported',
      dated: null,
      file: {
        path: '/movies/arrival/arrival.mkv',
        quality: 'bluray-1080p',
        releaseTitle: 'Arrival.2016.1080p',
        size: 8_000_000_000,
        incomplete: false,
        parts: [
          {
            missing: false,
            path: '/movies/arrival/arrival.mkv',
            role: 'primary',
            size: 8_000_000_000,
          },
        ],
      },
      group: null,
      key: 'default',
      label: 'Arrival',
      monitored: true,
      wantedReason: null,
    },
    {
      acquisitionState: null,
      dated: null,
      file: null,
      group: null,
      key: 'extended',
      label: 'Extended',
      monitored: false,
      wantedReason: 'no file is present',
    },
  ])
})

test('the calendar sends its window and reads the window the host answered with', async () => {
  const requests = capture()

  const answer = await run<CalendarWindow>(
    calendarQuery({ end: '1994-02-10', start: '1994-01-26' }),
  )

  expect(requests[0]?.searchParams.get('start')).toBe('1994-01-26')
  expect(requests[0]?.searchParams.get('end')).toBe('1994-02-10')
  expect(answer.start).toBe('1994-01-26')
  expect(answer.entries).toEqual([
    {
      date: '1994-01-26',
      hasFile: false,
      item: 's01e01',
      key: 'babylon-5',
      kind: 'series',
      label: 'S01E01',
      monitored: false,
      owner: 'tv',
      // The host's word, in the client's spelling.
      state: 'notMonitored',
      target: 'tv/babylon-5',
      title: 'Babylon 5',
    },
  ])
})

test('the queue splits an acquisition target into a linkable identity', async () => {
  const requests = capture()

  const page = await run<PageEnvelope<QueueRow>>(queueQuery({ states: ['grabbed', 'failed'] }))

  // A state set is the repeated parameter the host reads.
  expect(requests[0]?.searchParams.getAll('state')).toEqual(['grabbed', 'failed'])
  expect(page.items[0]).toEqual({
    downloadClient: 'qbittorrent',
    id: 'acq-1',
    indexer: 'local',
    items: ['default'],
    itemSummary: '',
    key: 'arrival',
    message: '',
    owner: 'movie',
    quality: 'bluray-1080p',
    importFailures: [],
    rejections: [],
    releaseSize: 8_000_000_000,
    releaseTitle: 'Arrival.2016',
    state: 'grabbed',
    target: 'movie/arrival',
    title: null,
  })
})

test('a history row that names no target keeps the transition', async () => {
  capture()

  const page = await run<PageEnvelope<HistoryRow>>(historyQuery())

  expect(page.items[0]).toMatchObject({
    position: 7,
    recorded: '2024-01-01T09:41:00Z',
    target: 'movie/arrival',
    title: 'Arrival',
  })
  expect(page.items[1]).toMatchObject({
    key: null,
    owner: null,
    position: 6,
    // A row the host has no time for reads as unknown, never as a stand-in.
    recorded: null,
    state: 'failed',
    target: null,
  })
})

test('a session from a host older than account preferences reads as none saved', () => {
  // A host released before ADR-0062 answers without the field. The frontend
  // can be ahead of the host (a staged rollout, a preview against a deployed
  // release); it should fall back to the built-in defaults, not fail to start.
  const older = {
    authenticated: true,
    permissions: ['library.read'],
    principal: { kind: 'user' },
    setup_required: false,
    user: null,
  } as unknown as SessionResponse

  expect(toSession(older).preferences).toBeNull()
})

test('preferences from a host older than view options, notices and pages read as unsaved', () => {
  // A host released before layouts had their own views saves a default layout but
  // has no views, notices or pages key; the client falls back to the built-in options.
  const older = {
    authenticated: true,
    permissions: ['library.read'],
    preferences: { library: { default_layout: 'table' }, version: 1 },
    principal: { kind: 'user' },
    setup_required: false,
    user: { id: 1, role: 'admin', username: 'ada' },
  } as unknown as SessionResponse

  expect(toSession(older).preferences).toEqual({
    libraryLayout: 'table',
    libraryViews: { listFacts: null, posterFacts: null, posterSize: null, tableColumns: null },
    libraryViewsByKind: {},
    mutedNotices: [],
    pages: noPageViews,
    startPage: null,
    firstDayOfWeek: null,
    dates: { dateStyle: null, hourCycle: null, longDateStyle: null, relativeDates: null },
  })
})

test('remembered pages read from the host and patch back under its own keys', () => {
  const pages = toPageViews({
    library: { cutoff_unmet: true, missing_only: null, sort: 'size' },
    wanted: { missing_only: true },
  })
  expect(pages.library).toEqual({ ...noPageViews.library, cutoffUnmet: true, sort: 'size' })
  expect(pages.wanted).toEqual({
    cutoffUnmet: null,
    kind: null,
    missingOnly: true,
    pageSize: null,
  })
  expect(pages.calendar).toEqual(noPageViews.calendar)

  expect(toPageViewsPatch('library', pages.library)).toEqual({
    library: {
      cutoff_unmet: true,
      descending: null,
      kind: null,
      missing_only: null,
      monitored: null,
      sort: 'size',
    },
  })
  expect(toPageViewsPatch('history', { event: 'imported' })).toEqual({
    history: { event: 'imported' },
  })
  expect(toPageViews({ requests: { kinds: ['movie', 'series'] } }).requests).toEqual({
    kinds: ['movie', 'series'],
  })
  expect(toPageViewsPatch('requests', { kinds: ['movie', 'series'] })).toEqual({
    requests: { kinds: ['movie', 'series'] },
  })
  expect(toPageViewsPatch('requests', { kinds: null })).toEqual({
    requests: { kinds: null },
  })
})

test('media kinds, library fields, library rows and per-kind view preferences map cleanly', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const { pathname } = new URL(request.url)
      if (pathname === '/api/v1/media-kinds') return Promise.resolve(Response.json(mediaKinds))
      if (pathname === '/api/v1/library/fields') {
        return Promise.resolve(
          Response.json([
            {
              descending_first: false,
              filterable: false,
              format: 'text',
              id: 'author',
              media_kinds: ['audiobook'],
              sortable: true,
            },
          ]),
        )
      }
      return Promise.resolve(
        Response.json({
          items: [
            {
              author: 'Andy Weir',
              details: null,
              file_count: 1,
              item_count: 1,
              key: 'phm',
              kind: 'audiobook',
              last_aired: null,
              missing_count: 0,
              monitored: true,
              narrator: 'Ray Porter',
              network: null,
              owner: 'audiobook',
              poster: true,
              quality_profile: 'Spoken',
              rating: 4.9,
              release: null,
              runtime_minutes: 970,
              size_on_disk: 500_000_000,
              sort_title: 'project hail mary',
              status: null,
              tag_ids: [],
              target: 'audiobook/phm',
              title: 'Project Hail Mary',
              year: 2021,
            },
          ],
          page: 1,
          page_size: 50,
          pages: 1,
          total: 1,
        }),
      )
    }),
  )

  const kinds = await run<readonly Record<string, unknown>[]>(mediaKindsQuery())
  expect(kinds.find((kind) => kind['id'] === 'audiobook')).toMatchObject({
    coverAspect: 'square',
    defaultLibraryViews: {
      listFacts: ['author', 'narrator', 'runtime', 'files', 'missing'],
      posterFacts: ['author', 'narrator', 'runtime'],
      tableColumns: ['author', 'narrator', 'runtime', 'year', 'files', 'monitored'],
    },
  })

  const fields = await run<readonly Record<string, unknown>[]>(libraryFieldsQuery())
  expect(fields).toEqual([
    {
      descendingFirst: false,
      filterable: false,
      format: 'text',
      id: 'author',
      mediaKinds: ['audiobook'],
      sortable: true,
    },
  ])

  const page = await run<PageEnvelope<LibraryRow>>(libraryQuery())
  expect(page.items[0]).toMatchObject({
    author: 'Andy Weir',
    narrator: 'Ray Porter',
    runtimeMinutes: 970,
  })

  const session = toSession({
    authenticated: true,
    permissions: ['library.read'],
    preferences: {
      library: {
        default_layout: 'poster',
        views: {
          list: { facts: null },
          poster: { facts: null, size: null },
          table: { columns: null },
        },
        views_by_kind: {
          audiobook: {
            list: { facts: ['author'] },
            poster: { facts: ['narrator'], size: 'small' },
            table: { columns: ['author', 'runtime'] },
          },
        },
      },
      version: 1,
    },
    principal: { kind: 'user' },
    setup_required: false,
    user: { id: 1, role: 'admin', username: 'ada' },
  } as unknown as SessionResponse)
  expect(session.preferences?.libraryViewsByKind).toEqual({
    audiobook: {
      listFacts: ['author'],
      posterFacts: ['narrator'],
      posterSize: 'small',
      tableColumns: ['author', 'runtime'],
    },
  })

  const patched = applyChange(session.preferences!, {
    libraryViewsByKind: {
      audiobook: { poster: { size: 'large' } },
      movie: { table: { columns: ['year', 'rating'] } },
    },
  })
  expect(patched.libraryViewsByKind).toEqual({
    audiobook: {
      listFacts: ['author'],
      posterFacts: ['narrator'],
      posterSize: 'large',
      tableColumns: ['author', 'runtime'],
    },
    movie: {
      listFacts: null,
      posterFacts: null,
      posterSize: null,
      tableColumns: ['year', 'rating'],
    },
  })
})
