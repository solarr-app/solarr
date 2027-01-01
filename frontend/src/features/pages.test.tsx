import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type {
  AcquisitionSearch,
  CalendarSearch,
  LibrarySearch,
  WantedSearch,
} from '../routing/state'
import { expectNoAccessibilityViolations } from '../test/axe'
import { setMedia } from '../test/media'
import { mediaKinds, mediaKindsWithoutAudiobooks } from '../test/media-kinds'
import { renderApp, sessionFor } from '../test/render'
import { narrowDataQuery } from '../ui'
import { CalendarPage } from './calendar-page'
import { HistoryPage } from './history-page'
import { LibraryPage } from './library-page'
import { QueuePage } from './queue-page'
import { SetupChecklist } from './setup-readiness'
import { TargetPage } from './target-page'
import { WantedPage } from './wanted-page'

/**
 * Route-level coverage of the Phase 3.2 read surfaces.
 *
 * Each page is exercised the way a person reaches it: loaded from a stubbed
 * host, read for the facts it promises, driven by keyboard, and checked for
 * serious or critical accessibility violations. The pages take their URL state
 * as props, so a filter or page change is observed here rather than inferred
 * from a router.
 */

type Bodies = Readonly<Record<string, unknown>>

function stubHost(bodies: Bodies): { paths: string[] } {
  const paths: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const url = new URL(request.url)
      paths.push(url.pathname + url.search)
      const body = bodies[url.pathname]
      if (url.pathname === '/api/v1/tags' && body === undefined) {
        return Promise.resolve(Response.json([]))
      }
      if (url.pathname === '/api/v1/file-organization' && body === undefined) {
        return Promise.resolve(Response.json({ operations: [] }))
      }
      if (url.pathname === '/api/v1/search-operations' && body === undefined) {
        return Promise.resolve(Response.json([]))
      }
      if (body === undefined)
        return Promise.resolve(Response.json({ detail: 'no' }, { status: 404 }))
      return Promise.resolve(Response.json(body))
    }),
  )
  return { paths }
}

const librarySearch: LibrarySearch = {
  descending: false,
  kind: undefined,
  monitored: undefined,
  query: undefined,
  sort: 'title',
}

const acquisitionSearch: AcquisitionSearch = { page: 1, state: undefined, target: undefined }

const calendarSearch: CalendarSearch = {
  anchor: '1994-01-26',
  days: 14,
  kind: undefined,
  monitored: undefined,
  view: 'agenda',
}

function libraryRow(index: number) {
  return {
    details: null,
    file_count: 0,
    item_count: 1,
    key: `title-${index}`,
    kind: index % 2 === 0 ? 'movie' : 'series',
    missing_count: 1,
    monitored: true,
    owner: index % 2 === 0 ? 'movie' : 'tv',
    // Alternating, so one page renders both the image and the placeholder.
    poster: index % 2 === 0,
    target: `${index % 2 === 0 ? 'movie' : 'tv'}/title-${index}`,
    title: `Title ${index}`,
    year: 2000 + index,
  }
}

/** One grabbed download, the queue row the download tests vary. */
const queueRow = {
  download_client: 'qbittorrent',
  import_failures: [],
  files: [],
  format_score: 0,
  id: 'acq-active',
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
  release: { protocol: 'torrent', seeders: 4, size: 900, title: 'Arrival.2016.1080p' },
  state: 'grabbed',
  target: 'movie/arrival',
  title: 'Arrival',
}

afterEach(() => {
  vi.unstubAllGlobals()
})

const providerInstance = (enabled: boolean) => ({
  config_schema_version: 1,
  configuration: {},
  enabled,
  id: 1,
  key: 'one',
  message: 'adapter available',
  name: 'One',
  plugin_id: 'one',
  provenance: null,
  status: 'available',
})

const setupProfile = {
  cutoff: null,
  cutoff_format_score: 0,
  format_scores: {},
  groups: [['webdl-1080p']],
  key: 'web',
  language: null,
  min_format_score: 0,
  min_upgrade_format_score: 1,
  name: 'Web',
  upgrade_allowed: false,
}

test('a host missing required setup lists what is left, linked to where it is done', async () => {
  stubHost({
    '/api/v1/download-clients': [providerInstance(false)],
    '/api/v1/health': { status: 'ok' },
    '/api/v1/indexers': [],
    '/api/v1/metadata-providers': [providerInstance(true)],
    '/api/v1/quality-profiles': [],
    '/api/v1/root-folders': [{ id: 1, name: null, path: '/library' }],
  })

  const { container } = renderApp(<SetupChecklist />)

  const checklist = await screen.findByTestId('setup-checklist')
  expect(screen.getByRole('heading', { name: 'Finish setting up' })).toBeInTheDocument()
  // Done steps read as done; a disabled download client is not a configured one.
  expect(within(checklist).getByText('A root folder to file titles in')).not.toHaveAttribute('href')
  expect(
    within(checklist).getByRole('link', { name: 'An enabled indexer, to find releases' }),
  ).toHaveAttribute('href', '/settings/indexers')
  expect(
    within(checklist).getByRole('link', { name: 'An enabled download client, to fetch releases' }),
  ).toHaveAttribute('href', '/settings/download-clients')
  // Adding a title asks for a profile, and a new host has none.
  expect(
    within(checklist).getByRole('link', {
      name: 'A quality profile, to say which releases to take',
    }),
  ).toHaveAttribute('href', '/settings/profiles')
  expect(within(checklist).getAllByRole('link')).toHaveLength(3)
  // Unfinished steps say so aloud, as finished ones say they are done.
  expect(within(checklist).getAllByText(/not done yet/)).toHaveLength(3)
  await expectNoAccessibilityViolations(container)
})

test('a fully set-up host shows no checklist, and neither does one it cannot read', async () => {
  const complete = {
    '/api/v1/download-clients': [providerInstance(true)],
    '/api/v1/indexers': [providerInstance(true)],
    '/api/v1/metadata-providers': [providerInstance(true)],
    '/api/v1/quality-profiles': [{ ...setupProfile }],
    '/api/v1/root-folders': [{ id: 1, name: null, path: '/library' }],
  }
  const read = Object.keys(complete)
  const first = stubHost(complete)
  const { unmount } = renderApp(<SetupChecklist />)
  await waitFor(() => expect(first.paths).toEqual(expect.arrayContaining(read)))
  await new Promise((resolve) => setTimeout(resolve, 50))
  expect(screen.queryByTestId('setup-checklist')).toBeNull()
  unmount()

  // An unanswered read is not evidence that something is missing.
  const { '/api/v1/indexers': _unread, ...partial } = complete
  const second = stubHost({ ...partial, '/api/v1/root-folders': [] })
  renderApp(<SetupChecklist />)
  await waitFor(() => expect(second.paths).toEqual(expect.arrayContaining(read)))
  await new Promise((resolve) => setTimeout(resolve, 50))
  expect(screen.queryByTestId('setup-checklist')).toBeNull()
})

test('the checklist is for a role that can finish setting up, not one that cannot', async () => {
  const { paths } = stubHost({
    '/api/v1/download-clients': [],
    '/api/v1/indexers': [],
    '/api/v1/metadata-providers': [],
    '/api/v1/root-folders': [],
  })
  renderApp(<SetupChecklist />, { session: sessionFor('editor') })
  await new Promise((resolve) => setTimeout(resolve, 50))
  expect(screen.queryByTestId('setup-checklist')).toBeNull()
  // Nothing is read for a checklist that will not be shown.
  expect(paths).toEqual([])
})

test('the library shows media-kind tabs, links each target and loads more from the host', async () => {
  const { paths } = stubHost({
    '/api/v1/media-kinds': mediaKindsWithoutAudiobooks,
    '/api/v1/library': {
      items: [libraryRow(0), libraryRow(1)],
      page: 1,
      page_size: 50,
      pages: 4,
      total: 175,
    },
  })
  const onSearch = vi.fn()

  const { container } = renderApp(
    <LibraryPage onSearch={onSearch} search={{ ...librarySearch, view: 'list' }} />,
  )

  expect(await screen.findByText('Title 0')).toBeInTheDocument()
  expect(screen.getByTestId('library-targets').children).toHaveLength(2)
  // The total is the host's, so the page never had to hold 175 rows to say it.
  expect(screen.getByText('175 titles')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Title 1' })).toHaveAttribute(
    'href',
    expect.stringContaining('/library/tv/title-1'),
  )
  // Both enabled media kinds appear as underline tabs while rows omit the redundant kind fact.
  expect(screen.getByRole('tab', { name: 'Movies' })).toBeInTheDocument()
  expect(screen.getByRole('tab', { name: 'TV' })).toBeInTheDocument()
  // Monitoring is stated in text, not only in tone.
  expect(screen.getAllByText('Monitored').length).toBeGreaterThan(0)
  expect(paths.some((path) => path.includes('page_size=50'))).toBe(true)

  // The rest is asked of the host as the list ends, not as a page in the URL.
  expect(screen.getByRole('button', { name: 'Show more titles' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Next page' })).toBeNull()

  await expectNoAccessibilityViolations(container)
})

test('a library row carries cover art served by this host, never by a provider', async () => {
  stubHost({
    '/api/v1/media-kinds': mediaKindsWithoutAudiobooks,
    '/api/v1/library': {
      items: [libraryRow(0), libraryRow(1)],
      page: 1,
      page_size: 50,
      pages: 1,
      total: 2,
    },
  })

  const { container } = renderApp(
    <LibraryPage onSearch={vi.fn()} search={{ ...librarySearch, view: 'list' }} />,
  )

  await screen.findByText('Title 0')
  // Row 0 has artwork and row 1 does not, so both branches are on this page.
  const artwork = screen.getByAltText('Title 0')
  expect(artwork.getAttribute('src')).toBe(
    `${globalThis.location.origin}/api/v1/library/movie/title-0/poster`,
  )
  expect(artwork).toHaveAttribute('loading', 'lazy')
  expect(artwork).toHaveAttribute('decoding', 'async')
  expect(screen.queryByAltText('Title 1')).toBeNull()
  const noArtwork = screen.getByRole('link', { name: 'Title 1' }).closest('li') as HTMLElement
  const placeholder = noArtwork.querySelector('[data-poster]')
  expect(placeholder).toHaveAttribute('data-poster', 'placeholder')
  expect(noArtwork.querySelector('img')).toBeNull()
  expect(within(noArtwork).getByText('T1')).toHaveAttribute('aria-hidden', 'true')
  expectEverySourceIsSameOrigin(container)
  await expectNoAccessibilityViolations(container)
})

/**
 * The rule that has to hold on every surface: an image `src` is a request the
 * browser makes on its own, so one naming a provider's CDN would leak a reader
 * to a third party no matter what the rest of the client does.
 */
function expectEverySourceIsSameOrigin(container: Element): void {
  const sources = [...container.querySelectorAll('img')].map((image) => image.src)
  expect(sources.length).toBeGreaterThan(0)
  for (const source of sources) {
    expect(new URL(source).origin).toBe(globalThis.location.origin)
  }
}

test('a library search is submitted, not typed into the URL on every keystroke', async () => {
  stubHost({
    '/api/v1/media-kinds': mediaKindsWithoutAudiobooks,
    '/api/v1/library': { items: [libraryRow(0)], page: 1, page_size: 50, pages: 1, total: 1 },
  })
  const onSearch = vi.fn()
  const user = userEvent.setup()

  renderApp(<LibraryPage onSearch={onSearch} search={librarySearch} />)

  await screen.findByText('Title 0')
  await user.click(screen.getByLabelText('Search titles'))
  await user.keyboard('arrival')
  expect(onSearch).not.toHaveBeenCalled()
  // Enter submits the form, which is the keyboard path to the same control.
  await user.keyboard('{Enter}')
  expect(onSearch).toHaveBeenCalledWith({ query: 'arrival' })
})

test('the library kind filter is operable by keyboard and reports the host word', async () => {
  stubHost({
    '/api/v1/media-kinds': mediaKinds,
    '/api/v1/library': { items: [libraryRow(0)], page: 1, page_size: 50, pages: 1, total: 1 },
  })
  const onSearch = vi.fn()
  const user = userEvent.setup()

  renderApp(<LibraryPage onSearch={onSearch} search={librarySearch} />)

  await screen.findByText('Title 0')
  const moviesTab = screen.getByRole('tab', { name: 'Movies' })
  const tvTab = screen.getByRole('tab', { name: 'TV' })
  moviesTab.focus()
  await user.keyboard('{ArrowRight}')
  expect(tvTab).toHaveFocus()
  expect(onSearch).not.toHaveBeenCalled()
  await user.keyboard('{Enter}')

  expect(onSearch).toHaveBeenCalledWith({ kind: 'series' })
})

test('a failed read is announced as an alert and offers a retry', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) =>
      Promise.resolve(
        new URL(request.url).pathname === '/api/v1/tags'
          ? Response.json([])
          : Response.json({ detail: 'boom' }, { status: 500 }),
      ),
    ),
  )

  const { container } = renderApp(<LibraryPage onSearch={vi.fn()} search={librarySearch} />)

  const alert = await screen.findByRole('alert')
  expect(alert).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('a target detail page joins its facts and bounds a long item list', async () => {
  const longItemTitle = 'The Very Long Chapter Title That Must Stay Readable on a Phone'
  const items = Array.from({ length: 120 }, (_value, index) => ({
    acquisition: index === 0 ? { state: 'imported' } : null,
    dated: '1994-01-26',
    file:
      index === 0
        ? {
            path: '/tv/b5/s01e01.mkv',
            quality: 'webdl-1080p',
            release_title: 'B5.S01E01',
            size: 1_500_000_000,
            parts: [
              {
                path: '/tv/b5/s01e01.mkv',
                role: 'primary',
                size: 1_500_000_000,
                position: 0,
                missing: false,
              },
            ],
          }
        : null,
    group: null,
    key: `s01e${index}`,
    label: index === 0 ? longItemTitle : `S01E${index}`,
    monitored: true,
    ordering: [1, index],
    unreleased: false,
    wanted_reason: index === 0 ? null : 'no file is present',
  }))
  stubHost({
    '/api/v1/library/tv/babylon-5': {
      aired: null,
      assigned_profile: null,
      release: null,
      details: { added: '2024-05-01T10:00:00Z', monitored: true, path: '/tv/babylon-5' },
      effective_profile: 'any',
      future_items: null,
      file_count: 1,
      item_count: 120,
      items,
      key: 'babylon-5',
      kind: 'series',
      metadata: null,
      missing_count: 119,
      monitored: true,
      owner: 'tv',
      poster: true,
      target: 'tv/babylon-5',
      title: 'Babylon 5',
      year: null,
    },
  })

  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  expect(await screen.findByRole('heading', { level: 1, name: 'Babylon 5' })).toBeInTheDocument()
  expect(screen.getByAltText('Babylon 5').getAttribute('src')).toBe(
    `${globalThis.location.origin}/api/v1/library/tv/babylon-5/poster`,
  )
  expect(screen.getByText('any (inherited)')).toBeInTheDocument()
  expect(screen.getByText('Series')).toBeInTheDocument()
  expect(screen.getByText('1 of 120 with files')).toBeInTheDocument()
  // 120 items, 50 rendered: the bound is the point of this page.
  const rows = screen.getByTestId('target-items').querySelectorAll('tbody tr')
  expect(rows).toHaveLength(50)
  expect(screen.getByText('Page 1 of 3')).toBeInTheDocument()
  expect(screen.getByText('webdl-1080p · 1.4GB')).toBeInTheDocument()
  expect(screen.getAllByText('Missing').length).toBeGreaterThan(0)
  expect(screen.getByText(longItemTitle)).toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
  expect(screen.getByText('Page 2 of 3')).toBeInTheDocument()

  await expectNoAccessibilityViolations(container)
})

function seasonItem(season: number, number: number, hasFile: boolean) {
  const key = `s0${season}e0${number}`
  return {
    acquisition: null,
    dated: null,
    file: hasFile
      ? {
          path: `/tv/b5/${key}.mkv`,
          quality: 'webdl-1080p',
          release_title: `B5.${key}`,
          size: 1_000_000_000,
          parts: [
            {
              path: `/tv/b5/${key}.mkv`,
              role: 'primary',
              size: 1_000_000_000,
              position: 0,
              missing: false,
            },
          ],
        }
      : null,
    group:
      season === 0
        ? { key: 'specials', kind: 'specials', label: 'Specials', number: null, order: 0 }
        : {
            key: `season-${season}`,
            kind: 'season',
            label: `Season ${season}`,
            number: season,
            order: season,
          },
    key,
    label: `S0${season}E0${number}`,
    monitored: true,
    ordering: [season, number],
    unreleased: false,
    wanted_reason: hasFile ? null : 'no file is present',
  }
}

test('a target the host divides reads newest section first, all folded', async () => {
  const loose = { ...seasonItem(1, 9, true), group: null, key: 'extra', label: 'Extra' }
  const completeSeason = Array.from({ length: 20 }, (_item, index) =>
    seasonItem(1, index + 1, true),
  )
  const wantedSeasons = Array.from({ length: 5 }, (_season, season) =>
    Array.from({ length: 20 }, (_episode, episode) => seasonItem(season + 2, episode + 1, false)),
  ).flat()
  const items = [seasonItem(0, 1, true), ...completeSeason, ...wantedSeasons, loose]
  stubHost({
    '/api/v1/library/tv/babylon-5': {
      aired: null,
      assigned_profile: null,
      release: null,
      details: { added: '2024-05-01T10:00:00Z', monitored: true, path: '/tv/babylon-5' },
      effective_profile: 'any',
      future_items: null,
      file_count: 22,
      item_count: items.length,
      items,
      key: 'babylon-5',
      kind: 'series',
      metadata: null,
      missing_count: wantedSeasons.length,
      monitored: true,
      owner: 'tv',
      poster: false,
      target: 'tv/babylon-5',
      title: 'Babylon 5',
      year: null,
    },
  })

  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await screen.findByRole('heading', { level: 1, name: 'Babylon 5' })
  // Newest first, and the items the host placed in no division last. The
  // client translates the divisions it knows and never infers one from a label.
  const sections = screen.getByTestId('target-groups')
  expect(
    [...sections.querySelectorAll('[data-testid^="target-group-"]')].map((node) =>
      node.getAttribute('data-testid'),
    ),
  ).toEqual([
    'target-group-season-6',
    'target-group-season-5',
    'target-group-season-4',
    'target-group-season-3',
    'target-group-season-2',
    'target-group-season-1',
    'target-group-specials',
    'target-group-ungrouped',
  ])
  // A closed section that still rendered its table would cost a long run its
  // whole DOM.
  expect(sections.querySelectorAll('table')).toHaveLength(0)
  // The heading is the reader's words for the division plus what it holds.
  expect(screen.getByRole('button', { name: 'Season 2 0/20 with files' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: /^Other items/ })).toBeInTheDocument()
  const opened = () =>
    screen
      .getAllByRole('button', { name: /^(Season|Specials|Other items)/ })
      .filter((section) => section.getAttribute('aria-expanded') === 'true')
      .map((section) => section.textContent)
  expect(opened()).toEqual([])
  await userEvent.click(screen.getByRole('button', { name: /^Season 6/ }))
  expect(opened()).toEqual([expect.stringContaining('Season 6')])
  expect(sections.querySelectorAll('[data-testid^="target-items-"] tbody tr')).toHaveLength(20)
  // Sectioned items are all on the page, so there is nothing left to page.
  expect(screen.queryByRole('button', { name: 'Next page' })).not.toBeInTheDocument()

  // Another closed section still opens on demand.
  await userEvent.click(screen.getByRole('button', { name: /^Season 2/ }))
  expect(opened()).toHaveLength(2)

  await expectNoAccessibilityViolations(container)
})

test('the queue reads the host page and links each row to its target', async () => {
  stubHost({
    '/api/v1/queue': {
      items: [
        {
          download_client: 'qbittorrent',
          import_failures: [],
          files: [],
          format_score: 0,
          id: 'acq-1',
          indexer: 'local',
          items: ['s01e01'],
          item_labels: ['S01E01'],
          item_summary: 'S01E01',
          title: 'Babylon 5',
          key: 'babylon-5',
          matched_formats: [],
          message: '',
          owner: 'tv',
          profile: 'any',
          quality: 'webdl-1080p',
          query: 'Babylon 5 S01E01',
          rejections: [],
          release: { protocol: 'torrent', seeders: 9, size: 1_500_000_000, title: 'B5.S01E01' },
          state: 'grabbed',
          target: 'tv/babylon-5',
        },
      ],
      page: 1,
      page_size: 50,
      pages: 1,
      total: 1,
    },
  })
  const onSearch = vi.fn()
  const user = userEvent.setup()

  const { container } = renderApp(<QueuePage onSearch={onSearch} search={acquisitionSearch} />)

  const table = await screen.findByTestId('queue-rows')
  expect(table).toHaveTextContent('B5.S01E01')
  expect(table).toHaveTextContent('qbittorrent')
  expect(table).toHaveTextContent('Grabbed')
  expect(table).toHaveTextContent('1.4GB')
  expect(screen.getByRole('link', { name: 'Babylon 5' })).toHaveAttribute(
    'href',
    expect.stringContaining('/library/tv/babylon-5'),
  )

  await user.click(screen.getByRole('button', { name: /State/ }))
  await user.click(await screen.findByRole('option', { name: 'Failed' }))
  expect(onSearch).toHaveBeenCalledWith({ state: 'failed' })

  await expectNoAccessibilityViolations(container)
})

test('downloads open on unfinished work and leave finished imports to history', async () => {
  const empty = { items: [], page: 1, page_size: 50, pages: 0, total: 0 }
  const { paths } = stubHost({ '/api/v1/queue': empty })
  const onSearch = vi.fn()
  const user = userEvent.setup()

  const { container } = renderApp(<QueuePage onSearch={onSearch} search={acquisitionSearch} />)

  // The host filters, so the total and the pages count only unfinished work.
  expect(await screen.findByText('Nothing is downloading.')).toBeInTheDocument()
  const asked = paths.filter((path) => path.startsWith('/api/v1/queue'))
  expect(asked.every((path) => path.includes('state=grabbed&state=failed'))).toBe(true)
  // Only current failures: not searches that grabbed nothing nor attempts
  // tried again since.
  expect(asked.every((path) => path.includes('current=true'))).toBe(true)
  expect(screen.getByRole('link', { name: 'Open History' })).toHaveAttribute(
    'href',
    '/history?page=1',
  )
  expect(screen.getByRole('button', { name: /State/ })).toHaveTextContent('In progress or failed')
  // Failures grabbed again since are hidden, not gone: one step away.
  await user.click(screen.getByRole('button', { name: 'Show failed' }))
  expect(onSearch).toHaveBeenCalledWith({ state: 'failed' })
  await user.click(screen.getByRole('button', { name: /State/ }))
  await user.click(await screen.findByRole('option', { name: 'Any state' }))
  expect(onSearch).toHaveBeenCalledWith({ state: 'any' })
  await expectNoAccessibilityViolations(container)
})

test('an explicit any-state filter on downloads asks the host for every state', async () => {
  const { paths } = stubHost({
    '/api/v1/queue': { items: [], page: 1, page_size: 50, pages: 0, total: 0 },
  })

  // *Any* is its own URL value, so a reload keeps it and drops the default.
  renderApp(<QueuePage onSearch={vi.fn()} search={{ ...acquisitionSearch, state: 'any' }} />)

  expect(await screen.findByText('The queue is empty.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: /State/ })).toHaveTextContent('Any state')
  const asked = paths.filter((path) => path.startsWith('/api/v1/queue'))
  expect(asked.length).toBeGreaterThan(0)
  expect(asked.some((path) => path.includes('state='))).toBe(false)
  expect(asked.some((path) => path.includes('current='))).toBe(false)
})

test('an explicit failed filter on downloads shows every failure', async () => {
  const { paths } = stubHost({
    '/api/v1/queue': { items: [], page: 1, page_size: 50, pages: 0, total: 0 },
  })

  renderApp(<QueuePage onSearch={vi.fn()} search={{ ...acquisitionSearch, state: 'failed' }} />)

  expect(await screen.findByText('No downloads match this state.')).toBeInTheDocument()
  const asked = paths.filter((path) => path.startsWith('/api/v1/queue'))
  expect(asked.length).toBeGreaterThan(0)
  expect(asked.every((path) => path.includes('state=failed'))).toBe(true)
  expect(asked.some((path) => path.includes('current='))).toBe(false)
})

test('a slow read still renders the page it is loading', async () => {
  // The live run found every data route blank while loading: not even the
  // filter bar, which needs no data. The chrome is not the read's to withhold.
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const { pathname } = new URL(request.url)
      if (pathname === '/api/v1/tags') return Promise.resolve(Response.json([]))
      if (pathname === '/api/v1/media-kinds') return Promise.resolve(Response.json(mediaKinds))
      return new Promise<Response>(() => {})
    }),
  )

  const { container } = renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />)

  expect(
    await screen.findByRole('heading', { level: 2, name: 'Combined library' }),
  ).toBeInTheDocument()
  expect(await screen.findByRole('searchbox', { name: 'Search titles' })).toBeInTheDocument()
  expect(container).not.toBeEmptyDOMElement()
  expect(
    screen
      .getAllByRole('status')
      .some((status) => status.textContent?.includes('Loading the library')),
  ).toBe(true)
})

test('a slow queue, history and calendar read announce their own pending state', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => new Promise<Response>(() => {})),
  )

  renderApp(
    <>
      <QueuePage onSearch={() => {}} search={acquisitionSearch} />
      <HistoryPage onSearch={() => {}} search={acquisitionSearch} />
      <CalendarPage firstDay={7} onSearch={() => {}} search={calendarSearch} />
    </>,
  )

  const announced = await screen.findAllByRole('status')
  const texts = announced.map((node) => node.textContent ?? '')
  expect(texts.some((text) => text.includes('the queue'))).toBe(true)
  expect(texts.some((text) => text.includes('history'))).toBe(true)
  expect(texts.some((text) => text.includes('the calendar'))).toBe(true)
})

test('the target page heading is the target, not the word "Title"', async () => {
  stubHost({
    '/api/v1/library/movie/arrival': {
      aired: null,
      assigned_profile: null,
      release: null,
      details: { added: null, monitored: true, path: '/movies/arrival' },
      effective_profile: 'any',
      future_items: null,
      file_count: 0,
      item_count: 1,
      items: [
        {
          acquisition: null,
          dated: null,
          file: null,
          group: null,
          key: 'default',
          label: 'Arrival',
          monitored: true,
          ordering: [1],
          unreleased: false,
          wanted_reason: 'no file is present',
        },
      ],
      key: 'arrival',
      kind: 'movie',
      metadata: null,
      missing_count: 1,
      monitored: true,
      owner: 'movie',
      poster: false,
      target: 'movie/arrival',
      title: 'Arrival',
      year: 2016,
    },
  })

  renderApp(<TargetPage itemKey="arrival" owner="movie" />)

  // The name with its year is the page's one h1, opening the header
  // block that holds the poster and facts, not a top-bar heading.
  const heading = await screen.findByRole('heading', { level: 1, name: 'Arrival (2016)' })
  expect(screen.getAllByRole('heading', { level: 1 })).toEqual([heading])
  expect(screen.queryByRole('heading', { name: 'Title' })).not.toBeInTheDocument()
  expect(screen.queryByRole('heading', { level: 2, name: 'Arrival (2016)' })).toBeNull()
  const block = screen.getByRole('region', { name: 'Arrival (2016)' })
  const poster = block.querySelector('[data-poster]')
  if (poster === null) throw new Error('the header block has no poster')
  expect(heading.compareDocumentPosition(poster) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  // The kind is secondary copy.
  expect(within(block).getByText('Movie')).toBeInTheDocument()
})

test('a long single section opens to one page of mobile cards', async () => {
  setMedia({ [narrowDataQuery]: true })
  const items = Array.from({ length: 167 }, (_item, index) => seasonItem(1, index + 1, false))
  stubHost({
    '/api/v1/library/tv/babylon-5': {
      aired: null,
      assigned_profile: null,
      release: null,
      details: { added: null, monitored: true, path: '/tv/babylon-5' },
      effective_profile: 'any',
      future_items: null,
      file_count: 0,
      item_count: items.length,
      items,
      key: 'babylon-5',
      kind: 'series',
      metadata: null,
      missing_count: items.length,
      monitored: true,
      owner: 'tv',
      poster: false,
      target: 'tv/babylon-5',
      title: 'Babylon 5',
      year: null,
    },
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  const section = await screen.findByRole('button', { name: /^Season 1/ })
  expect(section).toHaveAccessibleName(expect.stringContaining('167'))
  expect(section).toHaveAttribute('aria-expanded', 'false')
  await userEvent.click(section)
  const episodes = screen.getByRole('list', { name: 'Season 1 of Babylon 5' })
  expect(episodes.children).toHaveLength(12)
  const firstEpisode = screen.getByRole('checkbox', { name: 'Choose S01E01' })
  await userEvent.click(firstEpisode)
  expect(screen.getByText('1 item chosen')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Next page' })).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
  expect(screen.getByText('Page 2 of 14')).toBeInTheDocument()
  expect(screen.getByText('1 item chosen')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Previous page' }))
  expect(screen.getByRole('checkbox', { name: 'Choose S01E01' })).toBeChecked()
})

test('a season says what is here, coming and moving, and an announced one waits its turn', async () => {
  const coming = (number: number) => ({ ...seasonItem(3, number, false), unreleased: true })
  const items = [
    { ...seasonItem(2, 1, true), monitored: false },
    { ...seasonItem(2, 2, false), name: 'The Long Night' },
    { ...seasonItem(2, 3, false), acquisition: { state: 'grabbed' } },
    { ...seasonItem(2, 4, false), monitored: false },
    { ...seasonItem(2, 5, false), unreleased: true },
    coming(1),
    coming(2),
  ]
  stubHost({
    '/api/v1/library/tv/babylon-5': {
      aired: null,
      assigned_profile: null,
      release: null,
      details: { added: null, monitored: true, path: '/tv/babylon-5' },
      effective_profile: 'any',
      future_items: null,
      file_count: 1,
      item_count: items.length,
      items,
      key: 'babylon-5',
      kind: 'series',
      metadata: null,
      missing_count: 2,
      monitored: true,
      owner: 'tv',
      poster: false,
      target: 'tv/babylon-5',
      title: 'Babylon 5',
      year: null,
    },
  })

  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(
    await screen.findByRole('button', {
      name: 'Season 2 1/5 with files · 953.7MB · 1 downloading · 1 not out yet',
    }),
  )
  expect(
    screen.getByRole('button', { name: 'Season 3 0/2 with files · 2 not out yet' }),
  ).toHaveAttribute('aria-expanded', 'false')

  const rows = [...screen.getByTestId('target-items-season-2').querySelectorAll('tbody tr')]
  expect(rows.map((row) => row.textContent)).toEqual([
    expect.stringMatching(/S02E01.*webdl-1080p · 953.7MB.*Not monitored/),
    expect.stringMatching(/S02E02 · The Long Night.*Missing/),
    expect.stringMatching(/S02E03.*Missing.*Downloading/),
    expect.stringMatching(/S02E04.*No file.*Not monitored/),
    expect.stringMatching(/S02E05.*Not out yet/),
  ])
  await expectNoAccessibilityViolations(container)
})

test('an ungrouped target pages mobile cards in phone-sized sets', async () => {
  setMedia({ [narrowDataQuery]: true })
  const items = Array.from({ length: 24 }, (_item, index) => ({
    ...seasonItem(1, index + 1, false),
    group: null,
  }))
  stubHost({
    '/api/v1/library/tv/babylon-5': {
      aired: null,
      assigned_profile: null,
      release: null,
      details: { added: null, monitored: true, path: '/tv/babylon-5' },
      effective_profile: 'any',
      future_items: null,
      file_count: 0,
      item_count: items.length,
      items,
      key: 'babylon-5',
      kind: 'series',
      metadata: null,
      missing_count: items.length,
      monitored: true,
      owner: 'tv',
      poster: false,
      target: 'tv/babylon-5',
      title: 'Babylon 5',
      year: null,
    },
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  const itemsList = await screen.findByTestId('target-items')
  expect(itemsList.children).toHaveLength(12)
  expect(itemsList).toHaveTextContent('S01E01')
  expect(itemsList).not.toHaveTextContent('S01E013')

  await userEvent.click(screen.getByRole('button', { name: 'Next page' }))

  expect(itemsList.children).toHaveLength(12)
  expect(itemsList).toHaveTextContent('S01E013')
})

test('a date column empty for the whole target is not rendered', async () => {
  stubHost({
    '/api/v1/library/movie/arrival': {
      aired: null,
      assigned_profile: null,
      release: null,
      details: { added: null, monitored: true, path: '/movies/arrival' },
      effective_profile: 'any',
      future_items: null,
      file_count: 0,
      item_count: 2,
      items: [
        {
          acquisition: null,
          dated: null,
          file: null,
          group: null,
          key: 'default',
          label: 'Arrival',
          monitored: true,
          ordering: [1],
          unreleased: false,
          wanted_reason: 'no file is present',
        },
        {
          acquisition: null,
          dated: null,
          file: null,
          group: null,
          key: 'extended',
          label: 'Extended',
          monitored: true,
          ordering: [1],
          unreleased: false,
          wanted_reason: 'no file is present',
        },
      ],
      key: 'arrival',
      kind: 'movie',
      metadata: null,
      missing_count: 1,
      monitored: true,
      owner: 'movie',
      poster: false,
      target: 'movie/arrival',
      title: 'Arrival',
      year: 2016,
    },
  })

  renderApp(<TargetPage itemKey="arrival" owner="movie" />)

  const table = await screen.findByTestId('target-items')
  const headers = [...table.querySelectorAll('thead th')].map((cell) => cell.textContent)
  expect(headers).not.toContain('Date')
  expect(headers).toContain('File')
})

const wantedSearch: WantedSearch = {
  cutoffUnmet: false,
  kind: undefined,
  missingOnly: false,
  page: 1,
}

const wantedEpisode = {
  dated: '1994-01-26',
  group: { key: 'season-1', kind: 'season', label: 'Season 1', number: 1, order: 1 },
  item: 's01e01',
  key: 'babylon-5',
  kind: 'series',
  label: 'S01E01',
  name: 'Midnight on the Firing Line',
  owner: 'tv',
  present: {
    acquisition: null,
    format_score: 0,
    item: 's01e01',
    path: '/tv/b5/s01e01.mkv',
    quality: 'hdtv-720p',
    release_title: 'B5.S01E01.720p',
    revision: { version: 1, real: 0, is_repack: false },
    size: 900_000_000,
    parts: [
      {
        path: '/tv/b5/s01e01.mkv',
        role: 'primary',
        size: 900_000_000,
        position: 0,
        missing: false,
      },
    ],
    target: 'tv/babylon-5',
  },
  profile: 'web',
  reason: 'the present HDTV-720p file is below the cutoff',
  target: 'tv/babylon-5',
  title: 'Babylon 5',
}

test('the wanted view counts what each title lacks and names the one thing it does', async () => {
  const title = {
    cutoff_unmet: 0,
    kind: 'series',
    missing: 0,
    only: null,
    owner: 'tv',
    profile: 'web',
    profile_name: 'Web 1080p',
  }
  stubHost({
    '/api/v1/wanted-titles': {
      items: [
        {
          ...title,
          key: 'arrival',
          kind: 'movie',
          missing: 1,
          only: {
            ...wantedEpisode,
            group: null,
            key: 'arrival',
            kind: 'movie',
            label: 'Arrival',
            name: null,
            owner: 'movie',
            present: null,
            reason: 'no file is present',
            title: 'Arrival',
          },
          owner: 'movie',
          target: 'movie/arrival',
          title: 'Arrival',
        },
        {
          ...title,
          cutoff_unmet: 1,
          key: 'babylon-5',
          only: wantedEpisode,
          target: 'tv/babylon-5',
          title: 'Babylon 5',
        },
        {
          ...title,
          cutoff_unmet: 3,
          key: 'simpsons',
          missing: 799,
          target: 'tv/simpsons',
          title: 'The Simpsons',
        },
      ],
      page: 1,
      page_size: 50,
      pages: 1,
      total: 3,
    },
  })

  const { container } = renderApp(<WantedPage onSearch={() => {}} search={wantedSearch} />)

  expect(await screen.findByText('3 titles')).toBeInTheDocument()
  expect(screen.getByText('No file')).toBeInTheDocument()
  expect(screen.getByText('S01E01 · Midnight on the Firing Line')).toBeInTheDocument()
  // The host's own reason, with what is there to judge it by.
  expect(
    screen.getByText(/the present HDTV-720p file is below the cutoff \(.*MB\)/),
  ).toBeInTheDocument()
  expect(screen.getByText('799 missing')).toBeInTheDocument()
  expect(screen.getByText('3 below the cutoff')).toBeInTheDocument()
  expect(screen.getAllByText('Web 1080p')).toHaveLength(3)
  expect(screen.getByRole('link', { name: 'Babylon 5' }).getAttribute('href')).toContain(
    '/library/tv/babylon-5',
  )
  // Only a title that wants several things has them to show.
  expect(screen.getAllByRole('button', { name: /^What .* wants$/ })).toHaveLength(1)
  await expectNoAccessibilityViolations(container)
})

test('the wanted view can be narrowed to absent files or to ones below the cutoff', async () => {
  const { paths } = stubHost({
    '/api/v1/wanted-titles': { items: [], page: 1, page_size: 50, pages: 1, total: 0 },
  })
  const asked: Partial<WantedSearch>[] = []

  renderApp(
    <WantedPage
      onSearch={(next) => asked.push(next)}
      search={{ ...wantedSearch, cutoffUnmet: true }}
    />,
  )

  expect(await screen.findByText(/Nothing is below its cutoff/)).toBeInTheDocument()
  await userEvent.click(screen.getByRole('checkbox', { name: 'No file at all' }))

  // No item is both, so one choice lets go of the other.
  expect(asked).toEqual([{ cutoffUnmet: false, missingOnly: true }])
  expect(
    paths.some((path) => path.includes('cutoff_unmet=true') && path.includes('missing_only=false')),
  ).toBe(true)
})

test('a host-paged list resets before changing its page size at a live breakpoint', async () => {
  setMedia({ [narrowDataQuery]: false })
  const { paths } = stubHost({
    '/api/v1/wanted-titles': { items: [], page: 1, page_size: 50, pages: 1, total: 0 },
  })
  const onSearch = vi.fn()

  renderApp(<WantedPage onSearch={onSearch} search={{ ...wantedSearch, page: 2 }} />)

  await waitFor(() =>
    expect(paths.some((path) => path.includes('page=2') && path.includes('page_size=50'))).toBe(
      true,
    ),
  )

  act(() => setMedia({ [narrowDataQuery]: true }))

  await waitFor(() => expect(onSearch).toHaveBeenCalledWith({ page: 1 }))
  expect(paths.some((path) => path.includes('page=1') && path.includes('page_size=12'))).toBe(true)
  expect(paths.some((path) => path.includes('page=2') && path.includes('page_size=12'))).toBe(false)
})

test('a slow target read announces itself without wearing the word "Title"', async () => {
  // The pending heading shipped as the literal string "Title" through four
  // commits because every other data route had a pending-state test and this
  // one did not.
  vi.stubGlobal(
    'fetch',
    vi.fn(() => new Promise<Response>(() => {})),
  )

  const { container } = renderApp(<TargetPage itemKey="arrival" owner="movie" />)

  expect(await screen.findByRole('status')).toHaveTextContent('this title')
  expect(container).not.toBeEmptyDOMElement()
  expect(screen.queryByRole('heading', { name: 'Title' })).not.toBeInTheDocument()
  expect(screen.queryByText('Title')).not.toBeInTheDocument()
})

test('downloads present library labels while keeping opaque identities in links', async () => {
  const key = 'movie:v1:W1siaW1kYiIsInR0MzU1MzgwMzMiXV0'
  const item = 'item:v1:W1siaW1kYiIsInR0MzU1MzgwMzMiXV0'
  stubHost({
    '/api/v1/queue': {
      items: [
        {
          ...queueRow,
          id: '6',
          key,
          target: `movie/${key}`,
          title: 'A readable movie title',
          items: [item],
          item_labels: ['Theatrical edition'],
          item_summary: 'Theatrical edition',
          state: 'failed',
        },
      ],
      page: 1,
      page_size: 50,
      pages: 1,
      total: 1,
    },
  })
  const { container } = renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />)
  const link = await screen.findByRole('link', { name: 'A readable movie title' })
  expect(link).toHaveAttribute('href', expect.stringContaining(encodeURIComponent(key)))
  expect(screen.getByText('Theatrical edition')).toBeInTheDocument()
  const selection = screen.getByRole('checkbox', {
    name: 'Select A readable movie title — Theatrical edition',
  })
  expect(container).not.toHaveTextContent(key)
  expect(container).not.toHaveTextContent(item)
  await userEvent.click(selection)
  await userEvent.click(screen.getByRole('button', { name: 'Remove them' }))
  expect(await screen.findByRole('dialog')).toHaveTextContent('A readable movie title')
  expect(screen.getByRole('dialog')).not.toHaveTextContent(key)
})

test('downloads use a readable fallback when the library title is unavailable', async () => {
  const key = 'movie:v1:opaque'
  stubHost({
    '/api/v1/queue': {
      items: [
        {
          ...queueRow,
          key,
          title: null,
          release: null,
          items: ['item:v1:opaque'],
          item_labels: [],
          item_summary: '',
          state: 'failed',
        },
      ],
      page: 1,
      page_size: 50,
      pages: 1,
      total: 1,
    },
  })
  const { container } = renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />)
  await screen.findByRole('link', { name: 'Unknown title' })
  expect(container).not.toHaveTextContent(key)
  expect(container).not.toHaveTextContent('item:v1:opaque')
})
