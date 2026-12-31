import { QueryClient } from '@tanstack/react-query'
import { act, screen, waitFor, within } from '@testing-library/react'
import { useLocation } from '@tanstack/react-router'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeAll, expect, test, vi } from 'vite-plus/test'
import { useState } from 'react'

import type { AcquisitionSearch } from '../routing/state'
import type { SearchOperationResponse } from '../api/generated/types.gen'
import { toSearchOperation, toTargetDetail } from '../api/reads'
import { loadCatalog } from '../i18n/catalog-loader'
import { expectNoAccessibilityViolations } from '../test/axe'
import { removal, removalTitle } from '../test/removal'
import { renderApp, sessionFor } from '../test/render'
import { ActivitySection } from './activity-nav'
import { QueuePage } from './queue-page'
import { SearchOperationStatus } from './search-operation-status'
import { AcquisitionActions } from './target-actions'
import { TargetPage } from './target-page'
import { TOAST_MS } from '../ui'

beforeAll(() => loadCatalog('en-XA'))

/**
 * Route-level coverage of the Phase 3.3 daily actions and recovery.
 *
 * Every test here drives a real write: it asserts the exact request body the
 * client sends the host, that the outcome is announced rather than only drawn,
 * that a failure carries the host's own words, and that the whole path is
 * operable from the keyboard. A controlled failed import is diagnosed and
 * recovered using nothing but these surfaces, which is the second half of the
 * slice's acceptance. Every rendered state is checked for serious or critical
 * accessibility violations.
 */

type Handler = (request: Request, url: URL) => Response | Promise<Response>

function stubHost(handlers: Readonly<Record<string, Handler>>): { requests: Request[] } {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      requests.push(request.clone())
      const url = new URL(request.url)
      const handler = handlers[url.pathname]
      if (url.pathname === '/api/v1/tags' && handler === undefined) {
        return Promise.resolve(Response.json([]))
      }
      if (url.pathname === '/api/v1/file-organization' && handler === undefined) {
        return Promise.resolve(Response.json({ operations: [] }))
      }
      if (url.pathname === '/api/v1/search-operations' && handler === undefined) {
        return Promise.resolve(Response.json([]))
      }
      // A title's page also reads its own history; empty unless asked.
      if (url.pathname === '/api/v1/history' && handler === undefined) {
        return Promise.resolve(
          Response.json({ items: [], page: 1, page_size: 10, pages: 1, total: 0 }),
        )
      }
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

async function bodyOf(request: Request | undefined): Promise<unknown> {
  return request === undefined ? undefined : await request.json()
}

const acquisitionSearch: AcquisitionSearch = { page: 1, state: undefined, target: undefined }

function item(key: string, extra: Readonly<Record<string, unknown>> = {}) {
  return {
    acquisition: null,
    dated: null,
    file: null,
    group: null,
    key,
    label: key.toUpperCase(),
    monitored: true,
    name: null,
    ordering: [1],
    unreleased: false,
    wanted_reason: 'no file is present',
    ...extra,
  }
}

function detail(extra: Readonly<Record<string, unknown>> = {}) {
  return {
    aired: null,
    assigned_profile: null,
    release: null,
    details: {
      added: '2024-05-01T10:00:00Z',
      monitored: true,
      path: '/tv/babylon-5',
      root_folder: '/tv',
    },
    effective_profile: 'any',
    file_count: 0,
    item_count: 2,
    items: [item('s01e01'), item('s01e02')],
    key: 'babylon-5',
    kind: 'series',
    metadata: null,
    availability: null,
    numbering: null,
    missing_count: 2,
    monitored: true,
    owner: 'tv',
    poster: false,
    sort_title: 'babylon 5',
    tag_ids: [],
    future_items: null,
    target: 'tv/babylon-5',
    title: 'Babylon 5',
    year: null,
    ...extra,
  }
}

const TARGET_PATH = '/api/v1/library/tv/babylon-5'
const MONITORING_PATH = '/api/v1/library/tv/babylon-5/monitoring'
const MONITORING_PRESETS = [
  'All existing items',
  'Missing existing items',
  'Future episodes',
  'None',
] as const

function monitoringTrigger(): HTMLElement {
  return screen.getByRole('button', { name: /Monitoring/ })
}

function expectSelectedMonitoring(
  selected: (typeof MONITORING_PRESETS)[number] | null,
  _showMissing = true,
): void {
  const trigger = monitoringTrigger()
  if (selected === null) {
    expect(trigger).toHaveTextContent('Custom')
  } else {
    expect(trigger).toHaveTextContent(selected)
  }
}

async function chooseMonitoringPreset(
  label: (typeof MONITORING_PRESETS)[number],
  confirm = true,
): Promise<void> {
  await userEvent.click(monitoringTrigger())
  await userEvent.click(await screen.findByRole('option', { name: label }))
  const dialog = await screen.findByRole('dialog', { name: 'Change monitoring?' })
  await userEvent.click(
    within(dialog).getByRole('button', { name: confirm ? 'Apply monitoring' : 'Cancel' }),
  )
}

function expectNoCurrentMonitoringSummary(): void {
  expect(screen.queryByText(/Current monitoring:/i)).not.toBeInTheDocument()
}

function storedFile(itemKey: string) {
  return {
    format_score: 0,
    item: itemKey,
    path: `/tv/babylon-5/${itemKey}.mkv`,
    quality: 'webdl-1080p',
    release_title: `Babylon.5.${itemKey.toUpperCase()}`,
    revision: { is_repack: false, real: 0, version: 1 },
    size: 1_400_000_000,
    parts: [
      {
        path: `/tv/babylon-5/${itemKey}.mkv`,
        role: 'primary',
        size: 1_400_000_000,
        position: 0,
        missing: false,
      },
    ],
    target: 'tv/babylon-5',
  }
}

function detailWithOneFile(fileMonitored = true) {
  return detail({
    file_count: 1,
    items: [
      item('s01e01'),
      item('s01e02', { file: storedFile('s01e02'), monitored: fileMonitored }),
    ],
    missing_count: 1,
  })
}

const acceptedRelease = {
  accepted: true,
  format_score: 50,
  grabbable: true,
  id: 'cand-accepted',
  indexer: 'sonarr:indexer:23',
  indexer_name: 'Controlled indexer',
  info_url: null,
  matched_formats: ['hevc'],
  protocol: 'torrent',
  quality: 'webdl-1080p',
  reason: 'accepted as WEBDL-1080p scoring 50',
  seeders: 12,
  size: 8_000_000_000,
  title: 'Babylon.5.S01E01.1080p.WEB-DL-GRP',
  category: null,
  languages: ['english'],
  published: new Date(Date.now() - 3 * 86_400_000).toISOString(),
}

const refusedRelease = {
  accepted: false,
  format_score: 0,
  grabbable: true,
  id: 'cand-cam',
  indexer: 'sonarr:indexer:23',
  indexer_name: 'Controlled indexer',
  info_url: null,
  matched_formats: [],
  protocol: 'torrent',
  quality: 'cam',
  reason: "quality CAM is not allowed by profile 'Any'",
  seeders: 90,
  size: 700_000_000,
  title: 'Babylon.5.S01E01.CAM-GRP',
  category: 'quality',
  languages: [],
  published: null,
}

const unpickableRelease = {
  accepted: false,
  format_score: 0,
  grabbable: false,
  id: 'cand-decoy',
  indexer: 'sonarr:indexer:23',
  indexer_name: 'Controlled indexer',
  info_url: null,
  matched_formats: [],
  protocol: 'torrent',
  quality: null,
  reason: 'no claim covers this target',
  seeders: 99,
  size: 900_000_000,
  title: 'Some.Other.Show.S01E01-DECOY',
  category: 'mismatch',
  languages: [],
  published: null,
}

/** Choose one action from a row's overflow menu. */
async function chooseRowAction(subject: string, action: string): Promise<void> {
  await userEvent.click(await screen.findByRole('button', { name: `More actions for ${subject}` }))
  await userEvent.click(await screen.findByRole('menuitem', { name: action }))
}

function queueRow(extra: Readonly<Record<string, unknown>> = {}) {
  return {
    download_client: 'client',
    import_failures: [],
    files: [],
    id: 'acq-1',
    indexer: 'controlled',
    item_labels: ['S01E01'],
    item_summary: 'S01E01',
    items: ['s01e01'],
    message: 'transfer started',
    quality: 'webdl-1080p',
    rejections: [],
    release: {
      protocol: 'torrent',
      seeders: 12,
      size: 8_000_000_000,
      title: 'Babylon.5.S01E01.1080p.WEB-DL-GRP',
    },
    state: 'grabbed',
    target: 'tv/babylon-5',
    title: 'Babylon 5',
    ...extra,
  }
}

function queuePage(rows: readonly unknown[]) {
  return { items: rows, page: 1, page_size: 50, pages: 1, total: rows.length }
}

/** A host's search operation; `extra` may carry values a newer host sends. */
function searchOperation(extra: Readonly<Record<string, unknown>> = {}): SearchOperationResponse {
  return {
    acquisition: null,
    cancel_requested: false,
    category: '',
    created: '2026-09-25T10:00:00Z',
    deadline: '2026-09-25T10:05:00Z',
    ended: null,
    id: 'search-1',
    items: ['s01e01'],
    item_labels: [],
    item_summary: '',
    key: 'babylon-5',
    late_acquisition: null,
    message: '',
    outcome: 'pending',
    owner: 'tv',
    phase: 'searching',
    reused: false,
    started: '2026-09-25T10:00:01Z',
    state: 'running',
    target: 'tv/babylon-5',
    title: null,
    ...extra,
  } as SearchOperationResponse
}

afterEach(() => {
  globalThis.localStorage.clear()
  vi.unstubAllGlobals()
})

// -- monitoring ------------------------------------------------------------

function seasonDetail() {
  const season = { key: 'season-1', kind: 'season', label: 'Season 1', number: 1, order: 1 }
  return detail({
    items: [item('s01e01', { group: season }), item('s01e02', { group: season })],
  })
}

function RoutePath() {
  const pathname = useLocation({ select: (location) => location.pathname })
  return <output data-testid="route-path">{pathname}</output>
}

test('a section monitoring edit names every item in it, in one write', async () => {
  let monitoring = { s01e01: true, s01e02: false }
  const current = () => {
    const group = { key: 'season-1', kind: 'season', label: 'Season 1', number: 1, order: 1 }
    return detail({
      items: [
        item('s01e01', { group, monitored: monitoring.s01e01 }),
        item('s01e02', { group, monitored: monitoring.s01e02 }),
      ],
    })
  }
  const { requests } = stubHost({
    [MONITORING_PATH]: async (request) => {
      const body = (await request.json()) as { items: Record<string, boolean> }
      monitoring = { ...monitoring, ...body.items }
      return Response.json(current())
    },
    [TARGET_PATH]: () => Response.json(current()),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  // A mixed season offers to monitor every item, not to stop its watched item.
  const monitor = await screen.findByRole('button', { name: 'Monitor all items in Season 1' })
  expect(monitor).toHaveAttribute('aria-pressed', 'false')
  // The header says in words how much of the section is watched.
  expect(screen.getByText('1/2 monitored')).toBeInTheDocument()
  expect(
    screen.getByRole('checkbox', { name: 'Choose all items in Season 1' }).closest('label'),
  ).toHaveTextContent('Choose all')
  await userEvent.click(monitor)
  await waitFor(() => expect(sent(requests, 'PUT', MONITORING_PATH)).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'PUT', MONITORING_PATH)[0])).toEqual({
    items: { s01e01: true, s01e02: true },
  })

  // Each direction is one editorial act and one request (ADR-0035 Decision 6).
  const unmonitor = await screen.findByRole('button', { name: 'Monitor all items in Season 1' })
  expect(unmonitor).toHaveAttribute('aria-pressed', 'true')
  expect(screen.getByText('All monitored')).toBeInTheDocument()
  await userEvent.click(unmonitor)
  await waitFor(() => expect(sent(requests, 'PUT', MONITORING_PATH)).toHaveLength(2))
  expect(await bodyOf(sent(requests, 'PUT', MONITORING_PATH)[1])).toEqual({
    items: { s01e01: false, s01e02: false },
  })
  expect(
    await screen.findByRole('button', { name: 'Monitor all items in Season 1' }),
  ).toHaveAttribute('aria-pressed', 'false')
})

test('a refused section monitoring edit is announced beside the section it named', async () => {
  stubHost({
    [MONITORING_PATH]: json({ detail: 'unknown item keys: s01e02' }, 404),
    [TARGET_PATH]: json(seasonDetail()),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(
    await screen.findByRole('button', { name: 'Monitor all items in Season 1' }),
  )

  const alert = await screen.findByRole('alert', {}, { timeout: 5000 })
  expect(alert).toHaveTextContent('Monitoring for Season 1 was not changed')
  expect(alert).toHaveTextContent('unknown item keys: s01e02')
})

test('a section choice feeds the same selection a search acts on', async () => {
  let operation: ReturnType<typeof searchOperation> | null = null
  const { requests } = stubHost({
    '/api/v1/search-operations': (request) => {
      if (request.method === 'GET') return Response.json(operation === null ? [] : [operation])
      operation = searchOperation({ items: ['s01e01', 's01e02'] })
      return Response.json(operation, { status: 202 })
    },
    [TARGET_PATH]: json(seasonDetail()),
  })

  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(
    await screen.findByRole('checkbox', { name: 'Choose all items in Season 1' }),
  )
  expect(screen.getByText('2 items chosen')).toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: 'Search' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/search-operations')).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'POST', '/api/v1/search-operations')[0])).toEqual({
    items: ['s01e01', 's01e02'],
    target: 'tv/babylon-5',
  })
  await expectNoAccessibilityViolations(container)
})

test('a section search asks for its monitored items only, without a choosing step', async () => {
  let operation: ReturnType<typeof searchOperation> | null = null
  const season = { key: 'season-1', kind: 'season', label: 'Season 1', number: 1, order: 1 }
  const { requests } = stubHost({
    '/api/v1/search-operations': (request) => {
      if (request.method === 'GET') return Response.json(operation === null ? [] : [operation])
      operation = searchOperation({ items: ['s01e01', 's01e03'] })
      return Response.json(operation, { status: 202 })
    },
    [TARGET_PATH]: json(
      detail({
        items: [
          item('s01e01', { group: season, monitored: true }),
          item('s01e02', { group: season, monitored: false }),
          // No recorded preference is monitored, as the section's toggle reads it.
          item('s01e03', { group: season, monitored: null }),
        ],
      }),
    ),
  })

  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  const search = await screen.findByRole('button', { name: 'Search monitored items in Season 1' })
  expect(search).toHaveTextContent('Search monitored')
  await waitFor(() => expect(search).toBeEnabled())
  // The page's own selection is untouched: the section search needs none.
  expect(screen.getByText('No items chosen')).toBeInTheDocument()
  await userEvent.click(search)

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/search-operations')).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'POST', '/api/v1/search-operations')[0])).toEqual({
    items: ['s01e01', 's01e03'],
    target: 'tv/babylon-5',
  })
  // Once submitted, the running operation itself covers the section, so it
  // cannot be started twice.
  expect(await screen.findByText('Searching')).toBeInTheDocument()
  // Disabled while it holds focus, it keeps it.
  expect(search).toHaveFocus()
  expect(search).toHaveAttribute('aria-disabled', 'true')
  await expectNoAccessibilityViolations(container)
  // Held, Enter starts nothing; once focus leaves, it is really disabled.
  await userEvent.keyboard('{Enter}')
  expect(sent(requests, 'POST', '/api/v1/search-operations')).toHaveLength(1)
  await userEvent.tab()
  expect(search).toBeDisabled()
})

test('a section with nothing monitored cannot start a search', async () => {
  const one = { key: 'season-1', kind: 'season', label: 'Season 1', number: 1, order: 1 }
  const two = { key: 'season-2', kind: 'season', label: 'Season 2', number: 2, order: 2 }
  stubHost({
    '/api/v1/search-operations': json([]),
    [TARGET_PATH]: json(
      detail({
        items: [
          item('s01e01', { group: one, monitored: false }),
          item('s01e02', { group: one, monitored: false }),
          item('s02e01', { group: two }),
        ],
      }),
    ),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  // Season 2 opening up proves host status settled, so only Season 1's empty
  // monitored set can be holding its button back.
  await waitFor(() =>
    expect(
      screen.getByRole('button', { name: 'Search monitored items in Season 2' }),
    ).toBeEnabled(),
  )
  expect(screen.getByRole('button', { name: 'Search monitored items in Season 1' })).toBeDisabled()
})

test('a search running in one section leaves another section searchable', async () => {
  const one = { key: 'season-1', kind: 'season', label: 'Season 1', number: 1, order: 1 }
  const two = { key: 'season-2', kind: 'season', label: 'Season 2', number: 2, order: 2 }
  stubHost({
    '/api/v1/search-operations': json([searchOperation({ items: ['s01e01'] })]),
    [TARGET_PATH]: json(
      detail({
        items: [
          item('s01e01', { group: one }),
          item('s01e02', { group: one }),
          item('s02e01', { group: two }),
          item('s02e02', { group: two }),
        ],
      }),
    ),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await waitFor(() =>
    expect(
      screen.getByRole('button', { name: 'Search monitored items in Season 2' }),
    ).toBeEnabled(),
  )
  expect(screen.getByRole('button', { name: 'Search monitored items in Season 1' })).toBeDisabled()
})

test('a search within a season is started and reported at that season', async () => {
  let operation: ReturnType<typeof searchOperation> | null = null
  const one = { key: 'season-1', kind: 'season', label: 'Season 1', number: 1, order: 1 }
  const two = { key: 'season-2', kind: 'season', label: 'Season 2', number: 2, order: 2 }
  const { requests } = stubHost({
    '/api/v1/search-operations': (request) => {
      if (request.method === 'GET') return Response.json(operation === null ? [] : [operation])
      operation = searchOperation({
        item_summary: 'S02E02',
        items: ['s02e02'],
        title: 'Babylon 5',
      })
      return Response.json(operation, { status: 202 })
    },
    [TARGET_PATH]: json(
      detail({
        item_count: 3,
        items: [
          item('s01e01', { group: one }),
          item('s02e01', { group: two }),
          item('s02e02', { group: two }),
        ],
      }),
    ),
  })

  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(await screen.findByRole('button', { name: /^Season 2/ }))
  // One press on the row, with no choosing step, for that row alone.
  const search = await screen.findByRole('button', { name: 'Search for S02E02' })
  await waitFor(() => expect(search).toBeEnabled())
  await userEvent.click(search)
  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/search-operations')).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'POST', '/api/v1/search-operations')[0])).toEqual({
    items: ['s02e02'],
    target: 'tv/babylon-5',
  })

  const season = within(screen.getByTestId('target-group-season-2'))
  expect(await season.findByRole('button', { name: 'Cancel search' })).toBeInTheDocument()
  expect(season.getByText('Searching')).toBeInTheDocument()
  // Once: the page's own status does not repeat what a season reports.
  expect(screen.queryByRole('region', { name: 'Automatic search status' })).toBeNull()
  // Held, not disabled: it keeps the focus of who pressed it, and does nothing.
  await userEvent.click(search)
  expect(sent(requests, 'POST', '/api/v1/search-operations')).toHaveLength(1)
  expect(screen.getByRole('button', { name: 'Search for S02E01' })).toBeEnabled()

  // It stays with its season when that is folded away.
  await userEvent.click(screen.getByRole('button', { name: /^Season 2/ }))
  expect(season.getByRole('button', { name: 'Cancel search' })).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('a refused section search is announced beside the section it named', async () => {
  stubHost({
    '/api/v1/search-operations': (request) =>
      request.method === 'GET'
        ? Response.json([])
        : Response.json({ detail: 'no indexer is configured' }, { status: 409 }),
    [TARGET_PATH]: json(seasonDetail()),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  const search = await screen.findByRole('button', { name: 'Search monitored items in Season 1' })
  await waitFor(() => expect(search).toBeEnabled())
  await userEvent.click(search)

  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent('The search for Season 1 did not run')
  expect(alert).toHaveTextContent('no indexer is configured')
})

test('a target monitoring preset confirms before saving and reports success', async () => {
  let current = detailWithOneFile()
  const { requests } = stubHost({
    [MONITORING_PATH]: async (request) => {
      expect(await request.json()).toEqual({ preset: 'missing' })
      current = detailWithOneFile(false)
      return Response.json({
        ...current,
        monitoring: {
          item_count: 2,
          missing_item_count: 1,
          monitored_item_count: 1,
          preset: 'missing',
          target_monitored: true,
        },
      })
    },
    [TARGET_PATH]: () => Response.json(current),
  })

  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await screen.findByRole('button', { name: /Monitoring/ })
  expectSelectedMonitoring('All existing items')
  expectNoCurrentMonitoringSummary()

  // Canceling the confirmation sends nothing and keeps the persisted value.
  await chooseMonitoringPreset('Missing existing items', false)
  expect(sent(requests, 'PUT', MONITORING_PATH)).toHaveLength(0)
  expectSelectedMonitoring('All existing items')

  await chooseMonitoringPreset('Missing existing items', true)

  await waitFor(() => expect(sent(requests, 'PUT', MONITORING_PATH)).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'PUT', MONITORING_PATH)[0])).toEqual({ preset: 'missing' })
  expect(await screen.findByText('Monitoring saved.')).toBeVisible()
  expectSelectedMonitoring('Missing existing items')
  expectNoCurrentMonitoringSummary()
  expect(monitoringTrigger()).toBeEnabled()
  await expectNoAccessibilityViolations(container)
})

test.each([
  {
    current: detail({
      file_count: 1,
      items: [
        item('s01e01', {
          file: {
            format_score: 0,
            item: 's01e01',
            path: '/tv/babylon-5/s01e01.mkv',
            quality: 'webdl-1080p',
            release_title: 'Babylon.5.S01E01',
            revision: { is_repack: false, real: 0, version: 1 },
            size: 1_400_000_000,
            parts: [
              {
                path: '/tv/babylon-5/s01e01.mkv',
                role: 'primary',
                size: 1_400_000_000,
                position: 0,
                missing: false,
              },
            ],
            target: 'tv/babylon-5',
          },
          monitored: false,
        }),
        item('s01e02'),
      ],
      missing_count: 1,
    }),
    selected: 'Missing existing items',
    state: 'Missing existing items',
  },
  {
    current: detail({
      monitored: false,
      items: [item('s01e01', { monitored: false }), item('s01e02', { monitored: false })],
    }),
    selected: 'None',
    state: 'None',
  },
  {
    current: detail({ items: [item('s01e01'), item('s01e02', { monitored: false })] }),
    selected: null,
    state: 'Custom',
  },
  {
    current: detail({ item_count: 3 }),
    selected: null,
    state: 'Custom',
  },
  {
    current: detail({
      items: [item('s01e01', { monitored: null }), item('s01e02', { monitored: true })],
    }),
    selected: 'All existing items',
    state: 'All existing items',
  },
  {
    current: detail({
      file_count: 1,
      items: [
        item('s01e01', { monitored: null }),
        item('s01e02', {
          file: {
            format_score: 0,
            item: 's01e02',
            path: '/tv/babylon-5/s01e02.mkv',
            quality: 'webdl-1080p',
            release_title: 'Babylon.5.S01E02',
            revision: { is_repack: false, real: 0, version: 1 },
            size: 1_400_000_000,
            parts: [
              {
                path: '/tv/babylon-5/s01e02.mkv',
                role: 'primary',
                size: 1_400_000_000,
                position: 0,
                missing: false,
              },
            ],
            target: 'tv/babylon-5',
          },
          monitored: false,
        }),
      ],
      missing_count: 1,
    }),
    selected: 'Missing existing items',
    state: 'Missing existing items',
  },
  {
    current: detail({
      monitored: false,
      items: [item('s01e01', { monitored: null }), item('s01e02', { monitored: false })],
    }),
    selected: null,
    state: 'Custom',
  },
] as const)(
  'persisted target detail identifies $state monitoring',
  async ({ current, selected, state }) => {
    stubHost({ [TARGET_PATH]: json(current) })

    renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

    await screen.findByRole('button', { name: /Monitoring/ })
    const showMissing =
      current.items.length !== current.item_count ||
      current.items.some((entry) => entry.file !== null)
    expectSelectedMonitoring(selected, showMissing)
    if (state === 'Custom') expect(monitoringTrigger()).toHaveTextContent('Custom')
    else expect(monitoringTrigger()).not.toHaveTextContent('Custom')
    expectNoCurrentMonitoringSummary()
  },
)

test('Future episodes is applied, and keeps its name when Missing means the same', async () => {
  let current = { ...detailWithOneFile(), future_items: ['s01e01'] }
  const { requests } = stubHost({
    [MONITORING_PATH]: () => {
      current = { ...detailWithOneFile(false), future_items: ['s01e01'] }
      return Response.json({
        ...current,
        monitoring: {
          item_count: 2,
          missing_item_count: 1,
          monitored_item_count: 1,
          preset: 'future',
          target_monitored: true,
        },
      })
    },
    [TARGET_PATH]: () => Response.json(current),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await screen.findByRole('button', { name: /Monitoring/ })
  await userEvent.click(monitoringTrigger())
  await userEvent.click(await screen.findByRole('option', { name: 'Future episodes' }))
  const dialog = await screen.findByRole('dialog', { name: 'Change monitoring?' })
  expect(dialog).toHaveTextContent('Monitor only the 1 episode of Babylon 5')
  await userEvent.click(within(dialog).getByRole('button', { name: 'Apply monitoring' }))

  await screen.findByText('Monitoring saved.')
  expect(await bodyOf(sent(requests, 'PUT', MONITORING_PATH)[0])).toEqual({ preset: 'future' })
  expectSelectedMonitoring('Future episodes')
})

test('an applied Missing reads as All once no item has a file', async () => {
  let current = detailWithOneFile()
  stubHost({
    [MONITORING_PATH]: () => {
      // The file is gone by the time the page reads the title again.
      current = detail()
      return Response.json({
        ...current,
        monitoring: {
          item_count: 2,
          missing_item_count: 2,
          monitored_item_count: 2,
          preset: 'missing',
          target_monitored: true,
        },
      })
    },
    [TARGET_PATH]: () => Response.json(current),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await screen.findByRole('button', { name: /Monitoring/ })
  await chooseMonitoringPreset('Missing existing items')
  await screen.findByText('Monitoring saved.')
  await waitFor(() => expectSelectedMonitoring('All existing items'))
})

test('Future episodes is not offered where the title has no such preset', async () => {
  stubHost({ [TARGET_PATH]: json(detailWithOneFile()) })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await screen.findByRole('button', { name: /Monitoring/ })
  await userEvent.click(monitoringTrigger())
  await screen.findByRole('option', { name: 'Missing existing items' })
  expect(screen.queryByRole('option', { name: 'Future episodes' })).not.toBeInTheDocument()
})

test('an empty monitored target selects All before the equivalent Missing preset', async () => {
  const empty = detail({ item_count: 0, items: [], missing_count: 0 })
  stubHost({ [TARGET_PATH]: json(empty) })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await screen.findByRole('button', { name: /Monitoring/ })
  expectSelectedMonitoring('All existing items', false)
  expectNoCurrentMonitoringSummary()
})

test('pending and refused presets keep the persisted monitoring selection', async () => {
  let finishWrite: ((response: Response) => void) | undefined
  const current = detailWithOneFile()
  stubHost({
    [MONITORING_PATH]: () =>
      new Promise<Response>((resolve) => {
        finishWrite = resolve
      }),
    [TARGET_PATH]: json(current),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await screen.findByRole('button', { name: /Monitoring/ })
  expectSelectedMonitoring('All existing items')
  await chooseMonitoringPreset('Missing existing items')

  expect(screen.getByText('Loading the monitoring change…')).toBeVisible()
  expectSelectedMonitoring('All existing items')
  expectNoCurrentMonitoringSummary()

  finishWrite?.(Response.json({ detail: 'unknown item keys: s01e02' }, { status: 404 }))
  await screen.findByRole('alert', {}, { timeout: 5000 })
  expectSelectedMonitoring('All existing items')
  expectNoCurrentMonitoringSummary()
})

test('a legacy Missing preference is ignored when Missing is equivalent to All', async () => {
  globalThis.localStorage.setItem('solarr.monitoring-choice:tv/babylon-5', 'missing')
  stubHost({ [TARGET_PATH]: json(detail()) })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await screen.findByRole('button', { name: /Monitoring/ })
  expectSelectedMonitoring('All existing items', false)
  expectNoCurrentMonitoringSummary()
})

test('a successful preset re-read updates the persisted monitoring selection', async () => {
  let reads = 0
  const all = detailWithOneFile()
  const missing = detailWithOneFile(false)
  stubHost({
    [MONITORING_PATH]: () =>
      Response.json({
        ...all,
        monitoring: {
          item_count: 2,
          missing_item_count: 1,
          monitored_item_count: 2,
          preset: 'all',
          target_monitored: true,
        },
      }),
    [TARGET_PATH]: () => Response.json(reads++ === 0 ? all : missing),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await screen.findByRole('button', { name: /Monitoring/ })
  expectSelectedMonitoring('All existing items')
  await chooseMonitoringPreset('Missing existing items')

  await waitFor(() => expect(reads).toBeGreaterThan(1))
  await waitFor(() => expectSelectedMonitoring('Missing existing items'))
  expectNoCurrentMonitoringSummary()
  expect(await screen.findByText('Monitoring saved.')).toBeVisible()
})

test('monitoring choices prevent duplicate writes while one is pending', async () => {
  let finishWrite: ((response: Response) => void) | undefined
  const { requests } = stubHost({
    [MONITORING_PATH]: () =>
      new Promise<Response>((resolve) => {
        finishWrite = resolve
      }),
    [TARGET_PATH]: () => Response.json(detail()),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  const trigger = await screen.findByRole('button', { name: /Monitoring/ })
  expect(trigger).toBeEnabled()
  await chooseMonitoringPreset('None')

  await waitFor(() => expect(sent(requests, 'PUT', MONITORING_PATH)).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'PUT', MONITORING_PATH)[0])).toEqual({ preset: 'none' })
  expect(screen.getByText('Loading the monitoring change…')).toBeVisible()
  // Pending, not disabled: the select trigger refuses opening while in flight.
  expect(trigger).toHaveAttribute('aria-disabled', 'true')
  expect(trigger).not.toBeDisabled()

  await userEvent.click(trigger)
  expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
  expect(sent(requests, 'PUT', MONITORING_PATH)).toHaveLength(1)

  finishWrite?.(
    Response.json({
      ...detail(),
      monitoring: {
        item_count: 2,
        missing_item_count: 2,
        monitored_item_count: 0,
        preset: 'none',
        target_monitored: false,
      },
    }),
  )
  expect(await screen.findByText('Monitoring saved.')).toBeVisible()
})

test('an empty target hides Missing while keeping the distinct direct actions', async () => {
  const empty = detail({ item_count: 0, items: [], missing_count: 0 })
  const { requests } = stubHost({
    [MONITORING_PATH]: () =>
      Response.json({
        ...empty,
        monitoring: {
          item_count: 0,
          missing_item_count: 0,
          monitored_item_count: 0,
          preset: 'none',
          target_monitored: false,
        },
      }),
    [TARGET_PATH]: () => Response.json(empty),
  })

  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)
  const trigger = await screen.findByRole('button', { name: /Monitoring/ })
  await userEvent.click(trigger)
  expect(screen.queryByRole('option', { name: 'Missing existing items' })).not.toBeInTheDocument()
  await userEvent.click(await screen.findByRole('option', { name: 'None' }))
  const dialog = await screen.findByRole('dialog', { name: 'Change monitoring?' })
  await userEvent.click(within(dialog).getByRole('button', { name: 'Apply monitoring' }))

  await waitFor(() => expect(sent(requests, 'PUT', MONITORING_PATH)).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'PUT', MONITORING_PATH)[0])).toEqual({ preset: 'none' })
  await expectNoAccessibilityViolations(container)
})

test('one item monitoring edit names only that item', async () => {
  let monitored = true
  const current = () => detail({ items: [item('s01e01'), item('s01e02', { monitored })] })
  const { requests } = stubHost({
    [MONITORING_PATH]: async (request) => {
      const body = (await request.json()) as { items: Record<string, boolean> }
      monitored = body.items.s01e02 ?? monitored
      return Response.json(current())
    },
    [TARGET_PATH]: () => Response.json(current()),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  // The toggle keeps one name and reports it pressed; only the exception is
  // also said in words on the row.
  const row = await screen.findByRole('row', { name: /S01E02/ })
  expect(row).not.toHaveTextContent('Not monitored')
  expect(row).not.toHaveTextContent('Unmonitor')
  const toggle = within(row).getByRole('button', { name: 'Monitor S01E02' })
  expect(toggle).toHaveAttribute('aria-pressed', 'true')
  await userEvent.click(toggle)

  await waitFor(() => expect(sent(requests, 'PUT', MONITORING_PATH)).toHaveLength(1))
  // The target's own flag is not restated, so an item edit cannot reset it.
  expect(await bodyOf(sent(requests, 'PUT', MONITORING_PATH)[0])).toEqual({
    items: { s01e02: false },
  })
  await waitFor(() => expectSelectedMonitoring(null, false))
  expect(monitoringTrigger()).toHaveTextContent('Custom (1 of 2)')
  expectNoCurrentMonitoringSummary()
  expect(await screen.findByRole('button', { name: 'Monitor S01E02' })).toHaveAttribute(
    'aria-pressed',
    'false',
  )
  const control = screen.getByRole('button', { name: 'Monitor S01E02' })
  expect(control).toHaveAttribute('aria-pressed', 'false')
  expect(screen.getByRole('row', { name: /S01E02/ })).toHaveTextContent('Not monitored')
  await userEvent.click(control)

  await waitFor(() => expect(sent(requests, 'PUT', MONITORING_PATH)).toHaveLength(2))
  expect(await bodyOf(sent(requests, 'PUT', MONITORING_PATH)[1])).toEqual({
    items: { s01e02: true },
  })
  await waitFor(() => expectSelectedMonitoring('All existing items', false))
  expect(screen.queryByText('Custom')).not.toBeInTheDocument()
  expectNoCurrentMonitoringSummary()
})

test('a refused item monitoring edit is announced beside the item it named', async () => {
  stubHost({
    [MONITORING_PATH]: json({ detail: 'unknown item keys: s01e02' }, 404),
    [TARGET_PATH]: json(detail()),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(await screen.findByRole('button', { name: 'Monitor S01E02' }))

  // A monitoring action that silently snaps back is indistinguishable from one nobody pressed.
  const alert = await screen.findByRole('alert', {}, { timeout: 5000 })
  expect(alert).toHaveTextContent('Monitoring for S01E02 was not changed')
  expect(alert).toHaveTextContent('unknown item keys: s01e02')
})

test('refused monitoring of a one-item title is announced and can be dismissed', async () => {
  const { requests } = stubHost({
    [MONITORING_PATH]: json({ detail: 'The library is read-only' }, 403),
    [TARGET_PATH]: json(
      detail({
        item_count: 1,
        items: [item('default', { label: 'Blades of Glory' })],
        kind: 'movie',
        title: 'Blades of Glory',
      }),
    ),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)
  await userEvent.click(await screen.findByRole('button', { name: 'Monitored' }))

  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent('The library is read-only')
  expect(await bodyOf(sent(requests, 'PUT', MONITORING_PATH)[0])).toEqual({ preset: 'none' })
  await userEvent.click(screen.getByRole('button', { name: /^Dismiss/ }))
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

test('a refused monitoring preset is announced and the same preset can be retried', async () => {
  let attempts = 0
  const current = detailWithOneFile()
  stubHost({
    [MONITORING_PATH]: () => {
      attempts += 1
      return attempts === 1
        ? Response.json({ detail: 'unknown item keys: s01e02' }, { status: 404 })
        : Response.json({
            ...detailWithOneFile(false),
            monitoring: {
              item_count: 2,
              missing_item_count: 1,
              monitored_item_count: 1,
              preset: 'missing',
              target_monitored: true,
            },
          })
    },
    [TARGET_PATH]: json(current),
  })

  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await screen.findByRole('button', { name: /Monitoring/ })
  await chooseMonitoringPreset('Missing existing items')

  const alert = await screen.findByRole('alert', {}, { timeout: 5000 })
  expect(alert).toHaveTextContent('Monitoring was not changed')
  // The host's own words, not our generic fallback: a person cannot fix
  // "something went wrong", and can fix "unknown item keys: s01e02".
  expect(alert).toHaveTextContent('unknown item keys: s01e02')
  await expectNoAccessibilityViolations(container)
  await chooseMonitoringPreset('Missing existing items')

  expect(await screen.findByText('Monitoring saved.')).toBeVisible()
  expect(attempts).toBe(2)
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

// -- automatic search ------------------------------------------------------

test('an automatic search runs for the chosen items and states what it started', async () => {
  let operation: ReturnType<typeof searchOperation> | null = null
  const { requests } = stubHost({
    '/api/v1/search-operations': (request) => {
      if (request.method === 'GET') return Response.json(operation === null ? [] : [operation])
      operation = searchOperation({ phase: 'queued', started: null, state: 'queued' })
      return Response.json(operation, { status: 202 })
    },
    [TARGET_PATH]: json(detail()),
  })

  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  // Nothing chosen is nothing to act on: the selection toolbar takes no room.
  expect(await screen.findByRole('checkbox', { name: 'Choose S01E01' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Search' })).not.toBeInTheDocument()

  await userEvent.click(screen.getByRole('checkbox', { name: 'Choose S01E01' }))
  expect(screen.getByText('1 item chosen')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Search' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/search-operations')).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'POST', '/api/v1/search-operations')[0])).toEqual({
    items: ['s01e01'],
    target: 'tv/babylon-5',
  })
  expect(await screen.findByText('Waiting to search')).toBeInTheDocument()
  expect(screen.getByText('Searches continue on the host when you leave this page.')).toBeVisible()
  // Disabled while it holds focus, it keeps it.
  expect(screen.getByRole('button', { name: 'Search' })).toHaveFocus()
  expect(screen.getByRole('button', { name: 'Search' })).toHaveAttribute('aria-disabled', 'true')
  await expectNoAccessibilityViolations(container)
  // Held, Enter starts nothing; once focus leaves, it is really disabled.
  await userEvent.keyboard('{Enter}')
  expect(sent(requests, 'POST', '/api/v1/search-operations')).toHaveLength(1)
  await userEvent.tab()
  expect(screen.getByRole('button', { name: 'Search' })).toBeDisabled()
})

test('a single-item target searches its one item without a selection step', async () => {
  let operation: ReturnType<typeof searchOperation> | null = null
  const movie = detail({
    item_count: 1,
    items: [item('aurora', { label: 'Aurora' })],
    kind: 'movie',
    title: 'Aurora',
  })
  const { requests } = stubHost({
    '/api/v1/releases': json([]),
    '/api/v1/search-operations': (request) => {
      if (request.method === 'GET') return Response.json(operation === null ? [] : [operation])
      operation = searchOperation({ items: ['aurora'], phase: 'queued', started: null })
      return Response.json(operation, { status: 202 })
    },
    [TARGET_PATH]: json(movie),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  // Nothing to choose between, so nothing to choose: both actions are ready.
  const search = await screen.findByRole('button', { name: 'Search' })
  await waitFor(() => expect(search).toBeEnabled())
  expect(screen.queryByText('No items chosen')).not.toBeInTheDocument()
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: 'Search by hand' }))
  await waitFor(() => expect(sent(requests, 'GET', '/api/v1/releases')).toHaveLength(1))
  const searched = new URL(sent(requests, 'GET', '/api/v1/releases')[0]?.url ?? 'http://x/')
  expect(searched.searchParams.getAll('items')).toEqual(['aurora'])
  expect(screen.getByRole('dialog', { name: 'Search by hand for Aurora' })).toBeInTheDocument()
  await userEvent.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

  await userEvent.click(search)
  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/search-operations')).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'POST', '/api/v1/search-operations')[0])).toEqual({
    items: ['aurora'],
    target: 'tv/babylon-5',
  })
})

test('a series search runs each season apart, monitored episodes only', async () => {
  const season = (number: number) => ({
    key: `season-${number}`,
    kind: 'season',
    label: `Season ${number}`,
    number,
    order: number,
  })
  const started: ReturnType<typeof searchOperation>[] = []
  const { requests } = stubHost({
    '/api/v1/search-operations': async (request) => {
      if (request.method === 'GET') return Response.json(started)
      const { items } = (await request.json()) as { items: string[] }
      const operation = searchOperation({ id: `search-${started.length}`, items })
      started.push(operation)
      return Response.json(operation, { status: 202 })
    },
    [TARGET_PATH]: json(
      detail({
        item_count: 5,
        items: [
          item('s01e01', { group: season(1) }),
          item('s01e02', { group: season(1), monitored: false }),
          item('s02e01', { group: season(2) }),
          item('s02e02', { group: season(2) }),
          // Nothing watched here, so nothing to ask for.
          item('s03e01', { group: season(3), monitored: false }),
        ],
      }),
    ),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)
  const search = await screen.findByRole('button', { name: 'Search monitored' })
  await waitFor(() => expect(search).toBeEnabled())
  await userEvent.click(search)

  // One search settles on one release, so each season gets its own.
  expect(await screen.findByText('2 searches running')).toBeInTheDocument()
  const posts = sent(requests, 'POST', '/api/v1/search-operations')
  expect(
    await Promise.all(
      posts.map(async (post) => ((await bodyOf(post)) as { items: string[] }).items),
    ),
  ).toEqual([['s02e01', 's02e02'], ['s01e01']])
  // Every part is being searched: a second press starts nothing again.
  await waitFor(() => expect(search).toHaveAttribute('aria-disabled', 'true'))
  await userEvent.click(search)
  expect(sent(requests, 'POST', '/api/v1/search-operations')).toHaveLength(2)
})

test('a refused part of a title search is said beside the searches that did start', async () => {
  const started: ReturnType<typeof searchOperation>[] = []
  const { requests } = stubHost({
    '/api/v1/search-operations': async (request) => {
      if (request.method === 'GET') return Response.json(started)
      if (started.length > 0)
        return Response.json({ detail: 'searching is paused' }, { status: 409 })
      const { items } = (await request.json()) as { items: string[] }
      started.push(searchOperation({ id: 'search-1', items }))
      return Response.json(started[0], { status: 202 })
    },
    // No sections, as a film's editions: each is a release of its own.
    [TARGET_PATH]: json(detail({ item_count: 2, items: [item('theatrical'), item('extended')] })),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)
  const search = await screen.findByRole('button', { name: 'Search monitored' })
  await waitFor(() => expect(search).toBeEnabled())
  await userEvent.click(search)

  expect(await screen.findByText('searching is paused')).toBeInTheDocument()
  expect(await screen.findByText('1 search running')).toBeInTheDocument()
  // What did not start can still be asked for.
  expect(search).not.toHaveAttribute('aria-disabled')
  const posts = sent(requests, 'POST', '/api/v1/search-operations')
  expect(await Promise.all(posts.map((post) => bodyOf(post)))).toMatchObject([
    { items: ['theatrical'] },
    { items: ['extended'] },
  ])
})

test('one loaded row of a larger target still needs choosing before a search', async () => {
  stubHost({
    '/api/v1/search-operations': json([]),
    // Only the item count says whether a lone row is the whole target.
    [TARGET_PATH]: json(detail({ item_count: 2, items: [item('s01e01')] })),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  expect(await screen.findByRole('checkbox', { name: 'Choose S01E01' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Search' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Search by hand' })).not.toBeInTheDocument()
})

test('a failed automatic search is not repeated behind the reader', async () => {
  let attempts = 0
  const { requests } = stubHost({
    '/api/v1/search-operations': (request) => {
      if (request.method === 'GET') return Response.json([])
      attempts += 1
      return Response.json({ detail: 'no indexer is configured' }, { status: 409 })
    },
    [TARGET_PATH]: json(detail()),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Choose S01E01' }))
  await userEvent.click(screen.getByRole('button', { name: 'Search' }))

  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent('The search did not run')
  expect(alert).toHaveTextContent('no indexer is configured')
  // Recovery reads authoritative target status, but never repeats the POST.
  expect(attempts).toBe(1)
  expect(sent(requests, 'POST', '/api/v1/search-operations')).toHaveLength(1)
  expect(sent(requests, 'GET', '/api/v1/search-operations').length).toBeGreaterThan(1)
})

test('an active search is recovered without a selection and whole-operation cancellation restores focus', async () => {
  let operation = searchOperation()
  const { requests } = stubHost({
    '/api/v1/search-operations': () => Response.json([operation]),
    '/api/v1/search-operations/search-1/cancel': () => {
      operation = searchOperation({
        ended: '2026-09-25T10:01:00Z',
        message: 'search cancelled',
        outcome: 'cancelled',
        phase: 'cancelled',
        state: 'cancelled',
      })
      return Response.json(operation)
    },
    [TARGET_PATH]: json(detail()),
  })

  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  expect(await screen.findByText('Searching')).toBeInTheDocument()
  expect(screen.getByText('No items chosen')).toBeInTheDocument()
  const cancel = screen.getByRole('button', { name: 'Cancel search' })
  await userEvent.click(cancel)

  expect(await screen.findByText('Search cancelled')).toBeInTheDocument()
  expect(sent(requests, 'POST', '/api/v1/search-operations/search-1/cancel')).toHaveLength(1)
  expect(document.activeElement?.closest('li')).toHaveTextContent('Search cancelled')

  await userEvent.click(screen.getByRole('checkbox', { name: 'Choose S01E01' }))
  expect(screen.getByRole('button', { name: 'Search' })).toBeEnabled()
  await expectNoAccessibilityViolations(container)
})

test('a lost submission response recovers the operation without a second POST', async () => {
  let submitted = false
  const { requests } = stubHost({
    '/api/v1/search-operations': (request) => {
      if (request.method === 'GET') return Response.json(submitted ? [searchOperation()] : [])
      submitted = true
      return Response.json({ detail: 'gateway lost the response' }, { status: 502 })
    },
    [TARGET_PATH]: json(detail()),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)
  await userEvent.click(await screen.findByRole('checkbox', { name: 'Choose S01E01' }))
  await userEvent.click(screen.getByRole('button', { name: 'Search' }))

  expect(await screen.findByText('Searching')).toBeInTheDocument()
  expect(sent(requests, 'POST', '/api/v1/search-operations')).toHaveLength(1)
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

test('a title refresh that fails keeps the page, and the search it watches still reports', async () => {
  let targetFails = false
  let operation = searchOperation()
  stubHost({
    '/api/v1/search-operations': () => Response.json([operation]),
    [TARGET_PATH]: () =>
      targetFails
        ? Response.json({ detail: 'database is busy' }, { status: 503 })
        : Response.json(detail()),
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />, { queryClient })
  expect(await screen.findByText('Searching')).toBeInTheDocument()

  targetFails = true
  await act(() => queryClient.invalidateQueries({ queryKey: ['target'] }))
  expect(await screen.findByText('database is busy')).toBeInTheDocument()
  expect(screen.getByText('Searching')).toBeInTheDocument()
  expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)

  // It finishes while the title still cannot be read, then the title can.
  operation = searchOperation({ outcome: 'failed', phase: 'failed', state: 'failed' })
  await act(() => queryClient.invalidateQueries({ queryKey: ['search-operations'] }))
  expect(await screen.findByText('Search failed')).toBeInTheDocument()
  targetFails = false
  await act(() => queryClient.invalidateQueries({ queryKey: ['target'] }))
  await waitFor(() => expect(screen.queryByText('database is busy')).not.toBeInTheDocument())
  expect(screen.getByText('Search failed')).toBeInTheDocument()
})

test('a late answer to a start never takes a finished search back to waiting', async () => {
  let posted = false
  let answer: (() => void) | undefined
  const answered = new Promise<void>((resolve) => {
    answer = resolve
  })
  let holdReads = false
  stubHost({
    '/api/v1/search-operations': async (request) => {
      if (request.method === 'GET') {
        // Once the start is answered, only the cache speaks.
        if (holdReads) await new Promise(() => undefined)
        return Response.json(
          posted ? [searchOperation({ outcome: 'failed', phase: 'failed', state: 'failed' })] : [],
        )
      }
      posted = true
      await answered
      return Response.json(searchOperation({ phase: 'queued', started: null, state: 'queued' }), {
        status: 202,
      })
    },
    [TARGET_PATH]: json(detail()),
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />, { queryClient })
  await userEvent.click(await screen.findByRole('checkbox', { name: 'Choose S01E01' }))
  await userEvent.click(screen.getByRole('button', { name: 'Search' }))
  await waitFor(() => expect(posted).toBe(true))
  await act(() => queryClient.invalidateQueries({ queryKey: ['search-operations'] }))
  expect(await screen.findByText('Search failed')).toBeInTheDocument()

  holdReads = true
  answer?.()
  await waitFor(() => expect(queryClient.isMutating()).toBe(0))
  expect(screen.getByText('Search failed')).toBeInTheDocument()
  expect(screen.queryByText('Waiting to search')).not.toBeInTheDocument()
})

test('unavailable status is distinct and prevents an idle automatic search', async () => {
  stubHost({
    '/api/v1/search-operations': json({ detail: 'status read unavailable' }, 503),
    [TARGET_PATH]: json(detail()),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)
  await userEvent.click(await screen.findByRole('checkbox', { name: 'Choose S01E01' }))

  expect(screen.getByText('Automatic search status unavailable')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Search' })).toBeDisabled()
})

test('a remount keeps automatic search gated until fresh host status settles', async () => {
  let statusReads = 0
  let releaseSecondRead: (() => void) | undefined
  const secondRead = new Promise<void>((resolve) => {
    releaseSecondRead = resolve
  })
  stubHost({
    '/api/v1/search-operations': async () => {
      statusReads += 1
      if (statusReads > 1) await secondRead
      return Response.json([])
    },
  })

  function Harness() {
    const [mounted, setMounted] = useState(true)
    return (
      <>
        <button onClick={() => setMounted(false)} type="button">
          Unmount actions
        </button>
        <button onClick={() => setMounted(true)} type="button">
          Mount actions
        </button>
        {mounted ? (
          <AcquisitionActions
            detail={toTargetDetail(detail())}
            items={['s01e01']}
            onClear={() => {}}
          />
        ) : null}
      </>
    )
  }

  renderApp(<Harness />)
  await waitFor(() => expect(screen.getByRole('button', { name: 'Search' })).toBeEnabled())
  await userEvent.click(screen.getByRole('button', { name: 'Unmount actions' }))
  await userEvent.click(screen.getByRole('button', { name: 'Mount actions' }))

  expect(screen.getByRole('button', { name: 'Search' })).toBeDisabled()
  expect(screen.getByText('Reading automatic search status…')).toBeInTheDocument()
  releaseSecondRead?.()
  await waitFor(() => expect(screen.getByRole('button', { name: 'Search' })).toBeEnabled())
})

test('a failed refresh keeps the last-known operation visible and marked stale', async () => {
  renderApp(
    <SearchOperationStatus
      error={new Error('host unavailable')}
      isPending={false}
      onRetry={() => undefined}
      operations={[
        toSearchOperation(
          searchOperation({
            item_summary: 'S01E01 · Midnight on the Firing Line',
            title: 'Babylon 5',
          }),
        ),
      ]}
    />,
  )

  expect(await screen.findByRole('alert')).toHaveTextContent('could not confirm')
  expect(screen.getByText('Last known status')).toBeInTheDocument()
  expect(screen.getByText('Babylon 5 — S01E01 · Midnight on the Firing Line')).toBeInTheDocument()
  expect(screen.getByText('Searching')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Try again' })).toBeEnabled()
})

test('cancellation completion does not steal focus after the reader moves it', async () => {
  let finishCancellation: (() => void) | undefined
  const cancellation = new Promise<void>((resolve) => {
    finishCancellation = resolve
  })
  stubHost({
    '/api/v1/search-operations/search-1/cancel': async () => {
      await cancellation
      return Response.json(
        searchOperation({
          ended: '2026-09-25T10:01:00Z',
          outcome: 'cancelled',
          state: 'cancelled',
        }),
      )
    },
  })

  renderApp(
    <>
      <SearchOperationStatus
        error={null}
        isPending={false}
        onRetry={() => undefined}
        operations={[toSearchOperation(searchOperation())]}
      />
      <button type="button">Keep focus here</button>
    </>,
  )

  await userEvent.click(await screen.findByRole('button', { name: 'Cancel search' }))
  const safeTarget = screen.getByRole('button', { name: 'Keep focus here' })
  await userEvent.click(safeTarget)
  finishCancellation?.()
  await waitFor(() =>
    expect(screen.queryByText('Loading the cancellation…')).not.toBeInTheDocument(),
  )
  expect(document.activeElement).toBe(safeTarget)
})

test('terminal operation outcomes remain distinct and link known downloads', async () => {
  const outcomes: readonly (readonly [string, string, Readonly<Record<string, unknown>>])[] = [
    ['zero', 'started', { acquisition: 'acq-0' }],
    ['one', 'no_result', {}],
    ['two', 'reused', { acquisition: 'acq-2', reused: true }],
    ['three', 'timeout', {}],
    ['four', 'cancelled', {}],
    ['five', 'failed', {}],
    ['six', 'uncertain', { late_acquisition: 'acq-6' }],
    ['seven', 'interrupted', {}],
    ['eight', 'download_already_started', { acquisition: 'acq-8' }],
    ['nine', 'new-host-outcome', {}],
  ]
  let finished = false
  stubHost({
    // Outcomes are reported for searches this view watched finish.
    '/api/v1/search-operations': () =>
      Response.json(
        outcomes.map(([id, outcome, extra]) =>
          finished
            ? searchOperation({
                ended: '2026-09-25T10:01:00Z',
                id,
                outcome,
                phase: outcome,
                state:
                  outcome === 'cancelled'
                    ? 'cancelled'
                    : ['started', 'reused', 'no_result'].includes(outcome)
                      ? 'completed'
                      : 'failed',
                ...extra,
              })
            : searchOperation({ id }),
        ),
      ),
    [TARGET_PATH]: json(detail()),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)
  await waitFor(() => expect(screen.getAllByText('Searching')).toHaveLength(outcomes.length))
  finished = true

  // The next status poll reports them all at once (active work polls every 2 s).
  expect(await screen.findByText('Download started', {}, { timeout: 4_000 })).toBeInTheDocument()
  for (const label of [
    'No matching download started',
    'Existing download reused',
    'Search timed out',
    'Search cancelled',
    'Search failed',
    'Download status unknown',
    'Search interrupted',
    'Download already started',
    'Search finished',
  ])
    expect(screen.getByText(label)).toBeInTheDocument()
  expect(screen.getAllByRole('link', { name: /Open the download/ })).toHaveLength(4)
})

// -- manual search and grab ------------------------------------------------

test('the manual search shows every verdict and grabs the release a person picks', async () => {
  const { requests } = stubHost({
    '/api/v1/releases': json([acceptedRelease, refusedRelease, unpickableRelease]),
    '/api/v1/releases/grab': json(queueRow({ message: 'transfer started' }), 201),
    [TARGET_PATH]: json(detail()),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Choose S01E01' }))
  await userEvent.click(screen.getByRole('button', { name: 'Search by hand' }))

  const table = await screen.findByTestId('release-candidates')
  expect(screen.getByText('3 releases')).toBeInTheDocument()
  expect(within(table).getAllByRole('row')).toHaveLength(3)
  expect(table).toHaveTextContent('Accepted')
  expect(table).toHaveTextContent('Controlled indexer')
  expect(table).not.toHaveTextContent('sonarr:indexer:23')
  // A refusal is said in a word or two, with the host's own reason on demand.
  expect(table).toHaveTextContent('Quality not in the profile')
  await userEvent.click(
    screen.getByRole('button', { name: 'Details for Babylon.5.S01E01.CAM-GRP' }),
  )
  expect(table).toHaveTextContent("quality CAM is not allowed by profile 'Any'")
  // Another title's release waits behind its count, opened by keyboard.
  expect(table).not.toHaveTextContent('Not this title')
  expect(screen.queryByRole('button', { name: 'Grab Some.Other.Show.S01E01-DECOY' })).toBeNull()
  const foreign = screen.getByRole('button', { name: /^1 release for another title/ })
  expect(foreign).toHaveAttribute('aria-expanded', 'false')
  foreign.focus()
  await userEvent.keyboard('{Enter}')
  expect(foreign).toHaveAttribute('aria-expanded', 'true')
  expect(screen.getByTestId('release-candidates-foreign-table')).toHaveTextContent('Not this title')
  // Overruling the profile is a person's to do; overruling the claim is not.
  expect(screen.getByRole('button', { name: 'Grab Some.Other.Show.S01E01-DECOY' })).toBeDisabled()
  await expectNoAccessibilityViolations(screen.getByRole('dialog'))

  await userEvent.click(screen.getByRole('button', { name: 'Grab Babylon.5.S01E01.CAM-GRP' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/releases/grab')).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'POST', '/api/v1/releases/grab')[0])).toEqual({
    candidate: 'cand-cam',
  })
  const searched = new URL(sent(requests, 'GET', '/api/v1/releases')[0]?.url ?? 'http://x/')
  expect(searched.searchParams.getAll('items')).toEqual(['s01e01'])
  expect(searched.searchParams.get('target')).toBe('tv/babylon-5')
})

test('a hand search across seasons opens over the page and gives focus back', async () => {
  const one = { key: 'season-1', kind: 'season', label: 'Season 1', number: 1, order: 1 }
  const two = { key: 'season-2', kind: 'season', label: 'Season 2', number: 2, order: 2 }
  const { requests } = stubHost({
    '/api/v1/releases': json([acceptedRelease]),
    [TARGET_PATH]: json(
      detail({
        items: [item('s01e01', { group: one }), item('s02e01', { group: two })],
      }),
    ),
  })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(
    await screen.findByRole('checkbox', { name: 'Choose all items in Season 1' }),
  )
  const start = screen.getByRole('button', { name: 'Search by hand' })
  await userEvent.click(start)
  const single = await screen.findByRole('dialog', {
    name: 'Search by hand for Babylon 5 — S01E01',
  })
  expect(await within(single).findByTestId('release-candidates')).toBeInTheDocument()
  await userEvent.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  // The choice is kept, and focus is back where the search was asked for.
  await waitFor(() => expect(start).toHaveFocus())
  expect(screen.getByText('1 item chosen')).toBeInTheDocument()

  await userEvent.click(screen.getByRole('checkbox', { name: 'Choose all items in Season 2' }))
  await userEvent.click(start)
  expect(
    await screen.findByRole('dialog', { name: 'Search by hand for Babylon 5 — 2 items' }),
  ).toBeInTheDocument()
  await waitFor(() => expect(sent(requests, 'GET', '/api/v1/releases')).toHaveLength(2))
  const asked = new URL(sent(requests, 'GET', '/api/v1/releases')[1]?.url ?? 'http://x/')
  expect(asked.searchParams.getAll('items')).toEqual(['s01e01', 's02e01'])
})

test('a grab refused after its dialog was closed is still reported', async () => {
  let refuse = () => {}
  const held = new Promise<void>((resolve) => {
    refuse = resolve
  })
  stubHost({
    '/api/v1/releases': json([acceptedRelease]),
    '/api/v1/releases/grab': async () => {
      await held
      return Response.json({ detail: 'the download client is down' }, { status: 409 })
    },
    [TARGET_PATH]: json(detail()),
  })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Choose S01E01' }))
  await userEvent.click(screen.getByRole('button', { name: 'Search by hand' }))
  await userEvent.click(
    await screen.findByRole('button', { name: `Grab ${acceptedRelease.title}` }),
  )
  await userEvent.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  refuse()

  const message = await screen.findByText('The release was not grabbed')
  expect(message).toHaveTextContent(`${acceptedRelease.title} — the download client is down`)
})

test('releases are compared by column, and the refused ones can be hidden', async () => {
  const older = {
    ...acceptedRelease,
    format_score: 0,
    id: 'cand-older',
    indexer: 'radarr:indexer:7',
    indexer_name: 'Mirror',
    matched_formats: [],
    published: new Date(Date.now() - 400 * 86_400_000).toISOString(),
    quality: 'bluray-1080p',
    seeders: null,
    size: 9_000_000_000,
    title: 'Babylon.5.S01E01.1080p.BluRay-GRP',
  }
  stubHost({
    '/api/v1/quality-definitions': json(
      // Worst to best, as the host lists them: not the order of their names.
      [
        ['cam', 'CAM'],
        ['webdl-1080p', 'WEBDL-1080p'],
        ['bluray-1080p', 'Bluray-1080p'],
      ].map(([id, name]) => ({ id, modifier: 'none', name, resolutions: [1080], source: 'x' })),
    ),
    '/api/v1/releases': json([acceptedRelease, older, refusedRelease]),
    [TARGET_PATH]: json(detail()),
  })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)
  await userEvent.click(await screen.findByRole('checkbox', { name: 'Choose S01E01' }))
  await userEvent.click(screen.getByRole('button', { name: 'Search by hand' }))

  const table = await screen.findByTestId('release-candidates')
  const order = () =>
    within(table)
      .getAllByRole('button', { name: /^Grab / })
      .map((button) => button.getAttribute('aria-label')?.replace(/^Grab Babylon\.5\.S01E01\./, ''))
  const [web, bluray, cam] = ['1080p.WEB-DL-GRP', '1080p.BluRay-GRP', 'CAM-GRP']
  const press = (name: string) =>
    userEvent.click(within(table).getByRole('button', { name: new RegExp(`^${name}`) }))

  const cells = (await within(table).findByText('WEBDL-1080p')).closest('tr')?.cells ?? []
  expect([...cells].slice(1, 7).map((cell) => cell.textContent)).toEqual([
    'WEBDL-1080p',
    'English',
    '50',
    expect.stringMatching(/GB$/),
    '3 days',
    '12',
  ])
  expect(order()).toEqual([web, bluray, cam])
  await press('Quality')
  expect(order()).toEqual([bluray, web, cam])
  await press('Quality')
  expect(order()).toEqual([cam, web, bluray])
  // A third press gives the host's own order back.
  await press('Quality')
  expect(order()).toEqual([web, bluray, cam])
  // What the host does not know comes last whichever way round.
  await press('Seeders')
  expect(order()).toEqual([cam, web, bluray])
  await press('Seeders')
  expect(order()).toEqual([web, cam, bluray])
  await press('Age')
  expect(order()).toEqual([web, bluray, cam])
  expect(within(table).getByRole('columnheader', { name: /^Age/ })).toHaveAttribute(
    'aria-sort',
    'ascending',
  )

  // The filter knows an indexer by the name its rows show.
  const filter = screen.getByRole('textbox', { name: /Filter releases/ })
  await userEvent.type(filter, 'mirror')
  expect(order()).toEqual([bluray])
  await userEvent.clear(filter)

  await userEvent.click(screen.getByRole('checkbox', { name: 'Hide 1 refused' }))
  expect(order()).toEqual([web, bluray])
  expect(screen.getByText('3 releases')).toBeInTheDocument()
  await expectNoAccessibilityViolations(screen.getByRole('dialog'))
})

test('a grabbed release says it is downloading and links to it instead of grabbing again', async () => {
  // Asking the indexers again takes as long as the test lets it.
  let answerAgain: (response: Response) => void = () => {}
  let searches = 0
  stubHost({
    '/api/v1/releases': () => {
      searches += 1
      return searches === 1
        ? Response.json([acceptedRelease, refusedRelease])
        : new Promise<Response>((resolve) => {
            answerAgain = resolve
          })
    },
    '/api/v1/releases/grab': json(queueRow({ message: 'transfer started' }), 201),
    [TARGET_PATH]: json(detail()),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Choose S01E01' }))
  await userEvent.click(screen.getByRole('button', { name: 'Search by hand' }))
  const name = `Grab ${acceptedRelease.title}`
  await userEvent.click(await screen.findByRole('button', { name }))

  // Before the indexers have answered again, from the grab alone; focus stays
  // on the row rather than falling to the page with the button.
  const link = await screen.findByRole('link', {
    name: `Open in Downloads: ${acceptedRelease.title}`,
  })
  expect(screen.queryByRole('button', { name })).toBeNull()
  expect(link.closest('tr')).toHaveTextContent('Downloading')
  expect(link).toHaveAttribute('href', expect.stringContaining('target=tv%2Fbabylon-5'))
  await waitFor(() => expect(link).toHaveFocus())
  expect(screen.getByRole('button', { name: 'Grab Babylon.5.S01E01.CAM-GRP' })).toBeEnabled()

  // Grabbing another one keeps the first marked, though the search both wait
  // for is started over.
  await waitFor(() => expect(searches).toBe(2))
  await userEvent.click(screen.getByRole('button', { name: 'Grab Babylon.5.S01E01.CAM-GRP' }))
  await screen.findByRole('link', { name: 'Open in Downloads: Babylon.5.S01E01.CAM-GRP' })
  expect(screen.queryByRole('button', { name })).toBeNull()

  // Then the host's own answer holds: here both downloads are over already.
  await waitFor(() => expect(searches).toBe(3))
  answerAgain(Response.json([acceptedRelease, refusedRelease]))
  expect(await screen.findByRole('button', { name })).toBeEnabled()
})

test('a grabbed release keeps focus when the next search names it anew', async () => {
  let searches = 0
  stubHost({
    // The host gives every release a new id at each search.
    '/api/v1/releases': () => {
      searches += 1
      const acquisition = searches === 1 ? null : 'acq-1'
      return Response.json([
        { ...acceptedRelease, acquisition, id: `first-${searches}` },
        { ...refusedRelease, id: `second-${searches}` },
      ])
    },
    '/api/v1/releases/grab': json(queueRow({ message: 'transfer started' }), 201),
    [TARGET_PATH]: json(detail()),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Choose S01E01' }))
  await userEvent.click(screen.getByRole('button', { name: 'Search by hand' }))
  await userEvent.click(
    await screen.findByRole('button', { name: `Grab ${acceptedRelease.title}` }),
  )
  const name = `Open in Downloads: ${acceptedRelease.title}`
  await waitFor(() => expect(screen.getByRole('link', { name })).toHaveFocus())
  const link = screen.getByRole('link', { name })
  await waitFor(() => expect(searches).toBe(2))

  // The same row, not one drawn again in its place.
  await waitFor(() => expect(screen.getByRole('link', { name })).toBe(link))
  await expect(waitFor(() => expect(link).not.toHaveFocus(), { timeout: 300 })).rejects.toThrow()
})

test('a release the host says is downloading is marked on arrival', async () => {
  stubHost({
    '/api/v1/releases': json([{ ...acceptedRelease, acquisition: 'acq-1' }, refusedRelease]),
    [TARGET_PATH]: json(detail()),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Choose S01E01' }))
  await userEvent.click(screen.getByRole('button', { name: 'Search by hand' }))

  const link = await screen.findByRole('link', {
    name: `Open in Downloads: ${acceptedRelease.title}`,
  })
  expect(link.closest('tr')).not.toHaveTextContent('Accepted')
  expect(screen.queryByRole('button', { name: `Grab ${acceptedRelease.title}` })).toBeNull()
})

test('a long manual search is paged and still counts every release', async () => {
  const refused = Array.from({ length: 55 }, (_, index) => ({
    ...refusedRelease,
    id: `cand-cam-${index}`,
    title: `Babylon.5.S01E01.CAM-GRP${index}`,
  }))
  stubHost({
    '/api/v1/releases': json([acceptedRelease, ...refused, unpickableRelease]),
    [TARGET_PATH]: json(detail()),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Choose S01E01' }))
  await userEvent.click(screen.getByRole('button', { name: 'Search by hand' }))

  const table = await screen.findByTestId('release-candidates')
  expect(screen.getByText('57 releases')).toBeInTheDocument()
  // A header row and one page of fifty, in the host's order.
  expect(within(table).getAllByRole('row')).toHaveLength(51)
  expect(within(table).getAllByRole('row')[1]).toHaveTextContent(acceptedRelease.title)
  const pager = screen.getByRole('navigation', { name: 'Pagination' })
  expect(pager).toHaveTextContent('Page 1 of 2')
  await userEvent.click(within(pager).getByRole('button', { name: 'Next page' }))
  expect(within(table).getAllByRole('row')).toHaveLength(7)
  expect(screen.getByRole('button', { name: 'Grab Babylon.5.S01E01.CAM-GRP54' })).toBeEnabled()
})

test('a manual search names a blocklisted release and still lets a person grab it', async () => {
  const blocked = {
    ...refusedRelease,
    blocklist_id: '7',
    category: 'blocklisted',
    reason: 'release is blocklisted since 2026-09-25: fake release',
  }
  stubHost({ '/api/v1/releases': json([blocked]), [TARGET_PATH]: json(detail()) })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Choose S01E01' }))
  await userEvent.click(screen.getByRole('button', { name: 'Search by hand' }))

  const table = await screen.findByTestId('release-candidates')
  expect(table).toHaveTextContent('Blocklisted')
  await userEvent.click(
    screen.getByRole('button', { name: 'Details for Babylon.5.S01E01.CAM-GRP' }),
  )
  expect(table).toHaveTextContent('release is blocklisted since 2026-09-25: fake release')
  // ADR-0046: the block binds automation, not a person's own pick.
  expect(screen.getByRole('button', { name: 'Grab Babylon.5.S01E01.CAM-GRP' })).toBeEnabled()
})

test('a refused release of this title is never called another title’s', async () => {
  // A pack that covers more than was asked for: refused, and still grabbable.
  const pack = { ...refusedRelease, category: 'mismatch', reason: 'it also covers S01E02' }
  stubHost({ '/api/v1/releases': json([pack]), [TARGET_PATH]: json(detail()) })
  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Choose S01E01' }))
  await userEvent.click(screen.getByRole('button', { name: 'Search by hand' }))

  const table = await screen.findByTestId('release-candidates')
  expect(table).toHaveTextContent('Not what was asked for')
  expect(table).not.toHaveTextContent('Not this title')
})

test('a manual search that found nothing says so instead of looking broken', async () => {
  stubHost({ '/api/v1/releases': json([]), [TARGET_PATH]: json(detail()) })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Choose S01E01' }))
  await userEvent.click(screen.getByRole('button', { name: 'Search by hand' }))

  expect(await screen.findByText('No indexer returned anything')).toBeInTheDocument()
  await expectNoAccessibilityViolations(screen.getByRole('dialog'))
})

// -- removal ---------------------------------------------------------------

// A real host key, so the confirmation is proved to name the episode rather
// than the key the write addresses.
const EPISODE_KEY = 'item:v1:W1sidHZkYiIsIjcwNzI2Il0sWyJlcGlzb2RlIiwiMXgxIl1d'
const EPISODE_FILE_PATH = `/api/v1/item-files/tv/babylon-5/${encodeURIComponent(EPISODE_KEY)}`

test('removing an item file asks first and can be abandoned with Escape', async () => {
  const withFile = detail({
    file_count: 1,
    items: [
      item(EPISODE_KEY, {
        file: {
          format_score: 0,
          item: EPISODE_KEY,
          path: '/tv/babylon-5/s01e01.mkv',
          quality: 'webdl-1080p',
          release_title: 'Babylon.5.S01E01',
          revision: { is_repack: false, real: 0, version: 1 },
          size: 1_400_000_000,
          parts: [
            {
              path: '/tv/babylon-5/s01e01.mkv',
              role: 'primary',
              size: 1_400_000_000,
              position: 0,
              missing: false,
            },
          ],
          target: 'tv/babylon-5',
        },
        label: 'S01E01',
      }),
      item('s01e02'),
    ],
    missing_count: 1,
  })
  let current = withFile
  const { requests } = stubHost({
    [EPISODE_FILE_PATH]: () => {
      current = detail()
      return Response.json({
        error: null,
        item: 's01e01',
        path: '/tv/babylon-5/s01e01.mkv',
        record_removed: true,
        removed: true,
        status: 'deleted',
      })
    },
    [TARGET_PATH]: () => Response.json(current),
  })

  const { container } = renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  await userEvent.click(await screen.findByRole('button', { name: 'Details for S01E01' }))
  await userEvent.click(screen.getByRole('button', { name: 'Remove file: S01E01' }))
  const question = await screen.findByRole('dialog')
  expect(question).toHaveTextContent('Remove the file recorded for S01E01?')
  expect(
    within(question).getByRole('checkbox', { name: 'Also delete file from disk' }),
  ).not.toBeChecked()
  await expectNoAccessibilityViolations(container)

  // Escape abandons without writing, and hands focus back to the trigger.
  await userEvent.keyboard('{Escape}')
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  expect(sent(requests, 'DELETE', EPISODE_FILE_PATH)).toHaveLength(0)
  expect(screen.getByRole('button', { name: 'Remove file: S01E01' })).toHaveFocus()

  // The whole confirmation is reachable and completable by keyboard alone.
  await userEvent.keyboard('{Enter}')
  const reopened = await screen.findByRole('dialog')
  const deleteFile = within(reopened).getByRole('checkbox', {
    name: 'Also delete file from disk',
  })
  expect(deleteFile).not.toBeChecked()
  await userEvent.click(deleteFile)
  await userEvent.click(within(reopened).getByRole('button', { name: 'Remove it' }))
  await waitFor(() => expect(sent(requests, 'DELETE', EPISODE_FILE_PATH)).toHaveLength(1))
  expect(
    new URL(sent(requests, 'DELETE', EPISODE_FILE_PATH)[0]?.url ?? '').searchParams.get(
      'delete_file',
    ),
  ).toBe('true')
  expect(await screen.findByText('The file was removed and deleted from disk.')).toBeInTheDocument()
  await waitFor(() =>
    expect(screen.queryByRole('button', { name: 'Remove file: S01E01' })).not.toBeInTheDocument(),
  )
  // The button is gone with its file; a keyboard goes on from the same row.
  await waitFor(() => expect(document.body).not.toHaveFocus())
})

test('chosen items are monitored and have their files removed from the selection toolbar', async () => {
  const filed = (key: string) => item(key, { file: storedFile(key) })
  const { requests } = stubHost({
    [MONITORING_PATH]: () => Response.json(detail()),
    '/api/v1/item-files/tv/babylon-5/s01e01': () =>
      Response.json({
        error: null,
        item: 's01e01',
        path: '/tv/babylon-5/s01e01.mkv',
        record_removed: true,
        removed: true,
        status: 'preserved',
      }),
    // One refused request is that item's failure; the rest still go.
    '/api/v1/item-files/tv/babylon-5/s01e02': () =>
      Response.json({ detail: 'database is locked' }, { status: 500 }),
    [TARGET_PATH]: json(
      detail({
        file_count: 2,
        item_count: 3,
        items: [filed('s01e01'), filed('s01e02'), item('s01e03')],
        missing_count: 1,
      }),
    ),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />)

  for (const key of ['S01E01', 'S01E02', 'S01E03']) {
    await userEvent.click(await screen.findByRole('checkbox', { name: `Choose ${key}` }))
  }
  const toolbar = screen.getByRole('region', { name: 'Chosen items' })
  expect(within(toolbar).getByText('3 items chosen')).toBeInTheDocument()

  await userEvent.click(within(toolbar).getByRole('button', { name: 'Unmonitor' }))
  await waitFor(() => expect(sent(requests, 'PUT', MONITORING_PATH)).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'PUT', MONITORING_PATH)[0])).toEqual({
    items: { s01e01: false, s01e02: false, s01e03: false },
  })

  // Only the chosen items that have a file are asked about, by name.
  await userEvent.click(within(toolbar).getByRole('button', { name: 'Remove files' }))
  const question = await screen.findByRole('dialog')
  expect(question).toHaveTextContent('Remove the files recorded for 2 items?')
  expect(within(question).getByText('S01E01')).toBeInTheDocument()
  expect(within(question).queryByText('S01E03')).not.toBeInTheDocument()
  await userEvent.click(within(question).getByRole('button', { name: 'Remove 2 files' }))

  expect(await screen.findByText('1 file removed.')).toBeInTheDocument()
  expect(screen.getByText(/^S01E02: /)).toBeInTheDocument()
  expect(sent(requests, 'DELETE', '/api/v1/item-files/tv/babylon-5/s01e01')).toHaveLength(1)
  expect(sent(requests, 'DELETE', '/api/v1/item-files/tv/babylon-5/s01e03')).toHaveLength(0)

  await userEvent.click(within(toolbar).getByRole('button', { name: 'Clear the selection' }))
  expect(screen.getByRole('checkbox', { name: 'Choose S01E01' })).not.toBeChecked()
  expect(screen.queryByRole('button', { name: 'Remove files' })).not.toBeInTheDocument()
  // The receipt outlives the selection it was made from, until dismissed: it
  // is outside the toolbar, which hides itself once nothing is chosen.
  expect(within(toolbar).queryByText('1 file removed.')).not.toBeInTheDocument()
  expect(screen.getByText('1 file removed.')).toBeVisible()
  expect(screen.getByText(/^S01E02: /)).toBeVisible()
  await userEvent.click(screen.getByRole('button', { name: 'Dismiss' }))
  expect(screen.queryByText('1 file removed.')).not.toBeInTheDocument()
})

const REMOVALS_PATH = '/api/v1/library-removals'

test('target removal can be cancelled, then confirms once and leaves the page', async () => {
  const { requests } = stubHost({
    [REMOVALS_PATH]: () =>
      Response.json(removal('one', 'running', [removalTitle('tv/babylon-5', 'Babylon 5')]), {
        status: 202,
      }),
    [TARGET_PATH]: json(detail()),
  })

  renderApp(
    <>
      <TargetPage itemKey="babylon-5" owner="tv" />
      <RoutePath />
    </>,
    { initialPath: '/library/tv/babylon-5' },
  )

  expect((await screen.findByTestId('route-path')).textContent).toBe('/library/tv/babylon-5')
  await chooseRowAction('Babylon 5', 'Remove')
  let question = await screen.findByRole('dialog')
  expect(question).toHaveTextContent('Remove Babylon 5 from the library?')
  const deleteFiles = within(question).getByRole('checkbox', {
    name: 'Also delete files from disk',
  })
  await userEvent.click(deleteFiles)
  await userEvent.click(within(question).getByRole('button', { name: 'Cancel' }))
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  expect(sent(requests, 'POST', REMOVALS_PATH)).toHaveLength(0)
  await waitFor(() =>
    expect(screen.getByRole('button', { name: 'More actions for Babylon 5' })).toHaveFocus(),
  )

  await chooseRowAction('Babylon 5', 'Remove')
  question = await screen.findByRole('dialog')
  expect(
    within(question).getByRole('checkbox', { name: 'Also delete files from disk' }),
  ).not.toBeChecked()
  await userEvent.click(within(question).getByRole('button', { name: 'Remove it' }))

  await waitFor(() => expect(sent(requests, 'POST', REMOVALS_PATH)).toHaveLength(1))
  expect(await sent(requests, 'POST', REMOVALS_PATH)[0]?.json()).toEqual({
    delete_files: false,
    targets: ['tv/babylon-5'],
  })
  // Before it ends: the reader is not kept on a page whose subject is going.
  await waitFor(() => expect(screen.getByTestId('route-path').textContent).toBe('/library'))
})

test('a title whose removal could not start stays open and says why', async () => {
  stubHost({
    [REMOVALS_PATH]: json({ detail: 'the host is shutting down' }, 503),
    [TARGET_PATH]: json(detail()),
  })
  renderApp(
    <>
      <TargetPage itemKey="babylon-5" owner="tv" />
      <RoutePath />
    </>,
    { initialPath: '/library/tv/babylon-5' },
  )

  await chooseRowAction('Babylon 5', 'Remove')
  await userEvent.click(await screen.findByRole('button', { name: 'Remove it' }))

  expect(await screen.findByText('the host is shutting down')).toBeInTheDocument()
  expect(screen.getByTestId('route-path').textContent).toBe('/library/tv/babylon-5')
})

const REFRESH_PATH = '/api/v1/library/tv/babylon-5/refresh'

test('refreshing a target posts once and reports new and retained items', async () => {
  const { requests } = stubHost({
    [TARGET_PATH]: json(detail()),
    [REFRESH_PATH]: json({ added: 3, retained: 1, title: 'Babylon 5' }),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />, { initialPath: '/library/tv/babylon-5' })

  await chooseRowAction('Babylon 5', 'Refresh')

  expect(await screen.findByText(/Refreshed Babylon 5: 3 new items\./)).toHaveTextContent(
    '1 item is no longer listed by the provider, kept.',
  )
  expect(sent(requests, 'POST', REFRESH_PATH)).toHaveLength(1)
})

test('a refresh that kept nothing does not mention retained items', async () => {
  stubHost({
    [TARGET_PATH]: json(detail()),
    [REFRESH_PATH]: json({ added: 1, retained: 0, title: 'Babylon 5' }),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />, { initialPath: '/library/tv/babylon-5' })

  await chooseRowAction('Babylon 5', 'Refresh')

  const done = await screen.findByText('Refreshed Babylon 5: 1 new item.')
  expect(done).not.toHaveTextContent('kept')
})

test('a pending refresh is announced and cannot be started twice', async () => {
  let release: () => void = () => undefined
  const { requests } = stubHost({
    [TARGET_PATH]: json(detail()),
    [REFRESH_PATH]: () =>
      new Promise<Response>((resolve) => {
        release = () => resolve(Response.json({ added: 0, retained: 0, title: 'Babylon 5' }))
      }),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />, { initialPath: '/library/tv/babylon-5' })

  await chooseRowAction('Babylon 5', 'Refresh')
  expect(await screen.findByRole('status')).toHaveTextContent('the refresh')
  await userEvent.click(screen.getByRole('button', { name: 'More actions for Babylon 5' }))
  expect(await screen.findByRole('menuitem', { name: 'Refresh' })).toHaveAttribute(
    'aria-disabled',
    'true',
  )
  await userEvent.keyboard('{Escape}')
  release()
  await screen.findByText('Refreshed Babylon 5: 0 new items.')
  expect(sent(requests, 'POST', REFRESH_PATH)).toHaveLength(1)
})

test('a refused refresh shows the host detail and can be dismissed', async () => {
  stubHost({
    [TARGET_PATH]: json(detail()),
    [REFRESH_PATH]: json({ detail: 'no metadata provider can list this title' }, 409),
  })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />, { initialPath: '/library/tv/babylon-5' })

  await chooseRowAction('Babylon 5', 'Refresh')

  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent('The title was not refreshed')
  expect(alert).toHaveTextContent('no metadata provider can list this title')
  await userEvent.click(screen.getByRole('button', { name: /^Dismiss/ }))
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

test('a role without library.manage is not offered a refresh', async () => {
  stubHost({ [TARGET_PATH]: json(detail()) })

  renderApp(<TargetPage itemKey="babylon-5" owner="tv" />, {
    initialPath: '/library/tv/babylon-5',
    session: sessionFor('viewer'),
  })

  await screen.findAllByText('S01E01')
  expect(screen.queryByRole('button', { name: /^More actions/ })).not.toBeInTheDocument()
})

// -- queue actions and recovery -------------------------------------------

/** The queue as the host answers it: only the asked-for states, if any. */
function queueByState(rows: () => readonly { state: string }[]): Handler {
  return (_request, url) => {
    const states = url.searchParams.getAll('state')
    return Response.json(
      queuePage(rows().filter((row) => states.length === 0 || states.includes(row.state))),
    )
  }
}

test('an import from the default view outlives its row and keeps focus on the queue', async () => {
  let current = queueRow()
  const { requests } = stubHost({
    '/api/v1/acquisitions/acq-1/import': () => {
      current = queueRow({ message: 'import complete', state: 'imported' })
      return Response.json(current)
    },
    '/api/v1/queue': queueByState(() => [current]),
  })

  const { container } = renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
  })

  const importButton = await screen.findByRole('button', { name: 'Import Babylon 5 — S01E01' })
  importButton.focus()
  await userEvent.keyboard('{Enter}')

  await waitFor(() =>
    expect(sent(requests, 'POST', '/api/v1/acquisitions/acq-1/import')).toHaveLength(1),
  )
  // Imported, the entry leaves the default view; what happened stays, named.
  expect(await screen.findByText('Nothing is downloading.')).toBeInTheDocument()
  expect(
    screen.getByText('Imported: import complete').closest('[role="status"]'),
  ).toHaveTextContent('Babylon 5 — S01E01Imported: import complete')
  // Focus does not fall to the page body with the row.
  await waitFor(() => expect(screen.getByRole('link', { name: 'Open History' })).toHaveFocus())
  await userEvent.click(
    screen.getByRole('button', { name: 'Dismiss the result for Babylon 5 — S01E01' }),
  )
  expect(screen.queryByText('Imported: import complete')).not.toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('a finished download the host cannot read is tried again, never downloaded again', async () => {
  const reason = 'the download client saved it in /data/B5, which does not exist on this host'
  const { requests } = stubHost({
    '/api/v1/acquisitions/acq-1/import': () => Response.json(queueRow({ state: 'imported' })),
    '/api/v1/queue': queueByState(() => [
      queueRow({
        import_failures: [{ file: 'B5.S01E01.mkv', reason, unseen: true }],
        message: `not imported yet, retrying: ${reason}`,
      }),
    ]),
  })
  const { container } = renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
  })

  const table = await screen.findByTestId('queue-rows')
  expect(await within(table).findByText('Import waiting')).toBeInTheDocument()
  expect(table).toHaveTextContent('/data/B5, which does not exist on this host')
  expect(within(table).getByRole('link', { name: 'Download client settings' })).toHaveAttribute(
    'href',
    '/settings/download-clients',
  )
  await expectNoAccessibilityViolations(container)
  // A new download would end in the same folder.
  await userEvent.click(
    within(table).getByRole('button', { name: 'More actions for Babylon 5 — S01E01' }),
  )
  expect(screen.queryByRole('menuitem', { name: 'Retry' })).not.toBeInTheDocument()
  await userEvent.keyboard('{Escape}')

  await userEvent.click(
    within(table).getByRole('button', { name: 'Try importing Babylon 5 — S01E01 again' }),
  )
  await waitFor(() =>
    expect(sent(requests, 'POST', '/api/v1/acquisitions/acq-1/import')).toHaveLength(1),
  )
})

test('an entry imported out of view hands focus to the next entry’s actions', async () => {
  // The queue's own landing on the row now at its place.
  let first = queueRow()
  const second = queueRow({
    id: 'acq-2',
    item_labels: ['S01E02'],
    item_summary: 'S01E02',
    items: ['s01e02'],
  })
  stubHost({
    '/api/v1/acquisitions/acq-1/import': () => {
      first = queueRow({ message: 'import complete', state: 'imported' })
      return Response.json(first)
    },
    '/api/v1/queue': queueByState(() => [first, second]),
  })

  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
  })

  const importFirst = await screen.findByRole('button', { name: 'Import Babylon 5 — S01E01' })
  importFirst.focus()
  await userEvent.keyboard('{Enter}')

  await waitFor(() =>
    expect(screen.queryByRole('button', { name: 'Import Babylon 5 — S01E01' })).toBeNull(),
  )
  await waitFor(() =>
    expect(screen.getByRole('button', { name: 'Import Babylon 5 — S01E02' })).toHaveFocus(),
  )
})

test.each([
  ['a clean import passes by itself', 'import complete', false],
  ['an import that left something behind stays', 'import complete; no subtitles', true],
])('%s', async (_, message, stays) => {
  stubHost({
    '/api/v1/acquisitions/acq-1/import': json(queueRow({ message, state: 'imported' })),
    '/api/v1/queue': json(queuePage([queueRow()])),
  })
  vi.useFakeTimers({ shouldAdvanceTime: true })
  try {
    const user = userEvent.setup({ advanceTimers: (ms) => vi.advanceTimersByTime(ms) })
    renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
      initialPath: '/queue',
    })
    await user.click(await screen.findByRole('button', { name: 'Import Babylon 5 — S01E01' }))
    expect(await screen.findByText(`Imported: ${message}`)).toBeInTheDocument()
    await act(() => vi.advanceTimersByTimeAsync(TOAST_MS * 2))
    expect(screen.queryByText(`Imported: ${message}`) !== null).toBe(stays)
  } finally {
    vi.useRealTimers()
  }
})

test('an import still running when History opens has its outcome waiting on Downloads', async () => {
  // The Activity section holds Downloads' notices, so a write that
  // settles while another tab is open is not lost with the unmounted page.
  let finish: () => void = () => {}
  let current = queueRow()
  const { requests } = stubHost({
    '/api/v1/acquisitions/acq-1/import': () =>
      new Promise<Response>((resolve) => {
        finish = () => {
          current = queueRow({ message: 'import complete', state: 'imported' })
          resolve(Response.json(current))
        }
      }),
    '/api/v1/history': json({ items: [], page: 1, page_size: 50, pages: 1, total: 0 }),
    '/api/v1/queue': queueByState(() => [current]),
  })
  const user = userEvent.setup()
  renderApp(null, {
    initialPath: '/queue',
    layout: { component: ActivitySection, paths: ['/queue', '/history', '/blocklist'] },
    pages: { '/queue': () => <QueuePage onSearch={vi.fn()} search={acquisitionSearch} /> },
  })
  const tabs = await screen.findByRole('navigation', { name: 'Activity sections' })

  await user.click(await screen.findByRole('button', { name: 'Import Babylon 5 — S01E01' }))
  await waitFor(() =>
    expect(sent(requests, 'POST', '/api/v1/acquisitions/acq-1/import')).toHaveLength(1),
  )
  await user.click(within(tabs).getByRole('link', { name: 'History' }))
  await waitFor(() =>
    expect(screen.queryByRole('button', { name: /^Import / })).not.toBeInTheDocument(),
  )
  expect(screen.queryByText('Nothing is downloading.')).toBeNull()

  finish()
  await waitFor(() => expect(sent(requests, 'GET', '/api/v1/queue').length).toBeGreaterThan(0))
  await user.click(within(tabs).getByRole('link', { name: 'Downloads' }))
  const outcome = await screen.findByText('Imported: import complete')
  expect(outcome.closest('[role="status"]')).toHaveTextContent(
    'Babylon 5 — S01E01Imported: import complete',
  )
})

test('an imported entry on Any loses its Import and focus moves to its overflow', async () => {
  let current = queueRow()
  stubHost({
    '/api/v1/acquisitions/acq-1/import': () => {
      current = queueRow({ message: 'import complete', state: 'imported' })
      return Response.json(current)
    },
    '/api/v1/queue': queueByState(() => [current]),
  })

  renderApp(<QueuePage onSearch={vi.fn()} search={{ ...acquisitionSearch, state: 'any' }} />, {
    initialPath: '/queue',
  })

  const importButton = await screen.findByRole('button', { name: 'Import Babylon 5 — S01E01' })
  importButton.focus()
  await userEvent.keyboard('{Enter}')

  expect(await screen.findByText('Imported: import complete')).toBeInTheDocument()
  // No next step and nothing to try again: only clearing it and blocking its
  // release remain, in the overflow, which now holds focus.
  const more = screen.getByRole('button', { name: 'More actions for Babylon 5 — S01E01' })
  await waitFor(() => expect(more).toHaveFocus())
  expect(screen.queryByRole('button', { name: 'Import Babylon 5 — S01E01' })).toBeNull()
  await userEvent.keyboard('{Enter}')
  const menu = await screen.findByRole('menu')
  expect(
    within(menu)
      .getAllByRole('menuitem')
      .map((item) => item.textContent),
  ).toEqual(['Block release', 'Remove'])
})

test('removing a queue entry states whether the data goes with it', async () => {
  const { requests } = stubHost({
    '/api/v1/acquisitions/acq-1': json({
      acquisition: queueRow(),
      deleted_data: true,
      detached: '',
      left_behind: '',
      removed: true,
    }),
    '/api/v1/queue': json(queuePage([queueRow()])),
  })

  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
  })

  await chooseRowAction('Babylon 5 — S01E01', 'Remove')
  const question = await screen.findByRole('dialog', { name: /Remove Babylon 5 — S01E01/ })
  expect(question).toHaveTextContent('The downloaded data is left alone.')

  await userEvent.click(
    within(question).getByRole('checkbox', { name: 'Delete the downloaded data as well' }),
  )
  // The question changes with the choice, so nobody confirms one thing and
  // gets another.
  expect(
    await screen.findByRole('dialog', { name: /delete its downloaded data/ }),
  ).not.toHaveTextContent('left alone')
  await userEvent.click(screen.getByRole('button', { name: 'Remove it' }))

  await waitFor(() =>
    expect(sent(requests, 'DELETE', '/api/v1/acquisitions/acq-1')).toHaveLength(1),
  )
  const removal = new URL(sent(requests, 'DELETE', '/api/v1/acquisitions/acq-1')[0]?.url ?? '')
  expect(removal.searchParams.get('delete_data')).toBe('true')
  expect(
    await screen.findByText('Babylon 5 — S01E01 was removed and its downloaded data deleted.'),
  ).toBeInTheDocument()
})

test.each([
  [false, 'The download client is still seeding it.'],
  [null, 'Solarr cannot tell whether the download client has finished seeding it.'],
])(
  'deleting an imported entry’s data warns while its seed goal is %s (ADR-0071)',
  async (seedGoalMet, warning) => {
    const imported = queueRow({ state: 'imported' })
    const { requests } = stubHost({
      '/api/v1/acquisitions/acq-1': json({
        acquisition: imported,
        deleted_data: true,
        detached: '',
        left_behind: '',
        removed: true,
      }),
      '/api/v1/acquisitions/acq-1/download': json({
        available: true,
        message: 'client state: uploading',
        seed_goal_met: seedGoalMet,
        stalled: false,
        state: 'completed',
        telemetry: null,
      }),
      '/api/v1/queue': json(queuePage([imported])),
    })

    renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
      initialPath: '/queue',
    })

    await chooseRowAction('Babylon 5 — S01E01', 'Remove')
    const question = await screen.findByRole('dialog', { name: /Remove Babylon 5 — S01E01/ })
    // Nothing is read from the client until deleting the data is chosen.
    expect(sent(requests, 'GET', '/api/v1/acquisitions/acq-1/download')).toHaveLength(0)
    await userEvent.click(
      within(question).getByRole('checkbox', { name: 'Delete the downloaded data as well' }),
    )

    expect(await within(question).findByText(new RegExp(warning))).toBeInTheDocument()
    await expectNoAccessibilityViolations(question)
    // A warning, not a refusal: the removal is still the person's to confirm.
    await userEvent.click(screen.getByRole('button', { name: 'Remove it' }))
    await waitFor(() =>
      expect(sent(requests, 'DELETE', '/api/v1/acquisitions/acq-1')).toHaveLength(1),
    )
  },
)

test.each([
  ['completed', true, 'The download client is still seeding it.'],
  ['failed', true, null],
  [null, false, 'Solarr cannot tell whether the download client has finished seeding it.'],
])(
  'deleting a failed entry’s data warns unless its transfer, %s in the client, never finished',
  async (clientState, available, warning) => {
    const failed = queueRow({ state: 'failed' })
    const { requests } = stubHost({
      '/api/v1/acquisitions/acq-1/download': json({
        available,
        message: '',
        seed_goal_met: clientState === 'completed' ? false : null,
        stalled: false,
        state: clientState,
        telemetry: null,
      }),
      '/api/v1/queue': json(queuePage([failed])),
    })

    renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
      initialPath: '/queue',
    })

    await chooseRowAction('Babylon 5 — S01E01', 'Remove')
    const question = await screen.findByRole('dialog', { name: /Remove Babylon 5 — S01E01/ })
    await userEvent.click(
      within(question).getByRole('checkbox', { name: 'Delete the downloaded data as well' }),
    )
    await waitFor(() =>
      expect(sent(requests, 'GET', '/api/v1/acquisitions/acq-1/download')).toHaveLength(1),
    )
    await waitFor(() => expect(question).not.toHaveTextContent('Checking whether'))
    expect(question.textContent?.match(/The download client is still|Solarr cannot tell/)).toEqual(
      warning === null ? null : expect.anything(),
    )
    if (warning !== null) expect(question).toHaveTextContent(warning)
  },
)

test('an imported entry whose client is done seeding is removed with no warning', async () => {
  const imported = queueRow({ state: 'imported' })
  const { requests } = stubHost({
    '/api/v1/acquisitions/acq-1/download': json({
      available: true,
      message: 'client state: stoppedUP',
      seed_goal_met: true,
      stalled: false,
      state: 'completed',
      telemetry: null,
    }),
    '/api/v1/queue': json(queuePage([imported])),
  })

  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
  })

  await chooseRowAction('Babylon 5 — S01E01', 'Remove')
  const question = await screen.findByRole('dialog', { name: /Remove Babylon 5 — S01E01/ })
  await userEvent.click(
    within(question).getByRole('checkbox', { name: 'Delete the downloaded data as well' }),
  )

  await waitFor(() =>
    expect(sent(requests, 'GET', '/api/v1/acquisitions/acq-1/download')).toHaveLength(1),
  )
  await waitFor(() => expect(question).not.toHaveTextContent('Checking whether'))
  expect(question).not.toHaveTextContent('seeding')
})

test('blocking an imported entry with its data warns while it seeds', async () => {
  const imported = queueRow({ state: 'imported' })
  stubHost({
    '/api/v1/acquisitions/acq-1/download': json({
      available: true,
      message: 'client state: uploading',
      seed_goal_met: false,
      stalled: false,
      state: 'completed',
      telemetry: null,
    }),
    '/api/v1/queue': json(queuePage([imported])),
  })

  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
  })

  await chooseRowAction('Babylon 5 — S01E01', 'Block release')
  const dialog = await screen.findByRole('dialog')
  await userEvent.click(
    within(dialog).getByRole('checkbox', { name: /Also remove from Downloads/ }),
  )
  expect(dialog).not.toHaveTextContent('still seeding')
  await userEvent.click(
    within(dialog).getByRole('checkbox', { name: 'Also delete the downloaded data' }),
  )

  expect(
    await within(dialog).findByText(/The download client is still seeding it\./),
  ).toBeInTheDocument()
})

test('removing a selection with its data notes that imported entries lose their transfer', async () => {
  stubHost({
    '/api/v1/queue': json(
      queuePage([
        queueRow(),
        queueRow({
          id: 'acq-2',
          item_labels: ['S01E02'],
          item_summary: 'S01E02',
          items: ['s01e02'],
          state: 'imported',
        }),
      ]),
    ),
  })

  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
  })

  await userEvent.click(
    await screen.findByRole('checkbox', { name: 'Select every entry on this page' }),
  )
  await userEvent.click(screen.getByRole('button', { name: 'Remove them' }))
  const question = await screen.findByRole('dialog', { name: /Remove 2 entries/ })
  expect(question).not.toHaveTextContent('still seeding')
  await userEvent.click(
    within(question).getByRole('checkbox', { name: 'Delete the downloaded data as well' }),
  )

  expect(question).toHaveTextContent(
    'Imported and failed entries lose their transfer in the download client too, even while it is still seeding.',
  )
})

test('a removal the download client refused still clears the entry and says so', async () => {
  stubHost({
    '/api/v1/acquisitions/acq-1': json({
      acquisition: queueRow(),
      deleted_data: false,
      detached: "download removal failed for plugin instance 'client': unreachable",
      left_behind: '',
      removed: true,
    }),
    '/api/v1/queue': json(queuePage([queueRow()])),
  })

  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
  })

  await chooseRowAction('Babylon 5 — S01E01', 'Remove')
  await userEvent.click(await screen.findByRole('button', { name: 'Remove it' }))

  expect(
    await screen.findByText(
      "The download client was not told: download removal failed for plugin instance 'client': unreachable",
    ),
  ).toBeInTheDocument()
})

test('a removal that left files behind says so, not that the client was not told', async () => {
  stubHost({
    '/api/v1/acquisitions/acq-1': json({
      acquisition: queueRow(),
      deleted_data: false,
      detached: '',
      left_behind: 'temporary files were left in its folder',
      removed: true,
    }),
    '/api/v1/queue': json(queuePage([queueRow()])),
  })

  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
  })

  await chooseRowAction('Babylon 5 — S01E01', 'Remove')
  await userEvent.click(await screen.findByRole('button', { name: 'Remove it' }))

  expect(
    await screen.findByText("Check the title's folder: temporary files were left in its folder"),
  ).toBeInTheDocument()
  expect(screen.queryByText(/client was not told/)).not.toBeInTheDocument()
})

test('bulk removing names what each entry left behind', async () => {
  stubHost({
    '/api/v1/acquisitions/acq-1': json({
      acquisition: queueRow(),
      deleted_data: false,
      detached: '',
      left_behind: 'temporary files were left in its folder',
      removed: true,
    }),
    '/api/v1/queue': json(queuePage([queueRow()])),
  })

  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, { initialPath: '/queue' })

  await userEvent.click(
    await screen.findByRole('checkbox', { name: 'Select every entry on this page' }),
  )
  await userEvent.click(screen.getByRole('button', { name: 'Remove them' }))
  const dialog = await screen.findByRole('dialog', { name: /Remove 1 entry from the queue/ })
  await userEvent.click(within(dialog).getByRole('button', { name: 'Remove them' }))

  expect(
    await screen.findByText(
      "Babylon 5 — S01E01: check the title's folder: temporary files were left in its folder",
    ),
  ).toBeInTheDocument()
})

// -- queue bulk selection --------------------------------------------------

test('clearing a selection writes once per entry and reports every outcome', async () => {
  const { requests } = stubHost({
    '/api/v1/acquisitions/acq-1': json({
      acquisition: queueRow(),
      deleted_data: false,
      detached: '',
      left_behind: '',
      removed: true,
    }),
    '/api/v1/acquisitions/acq-2': json({ detail: 'unknown acquisition' }, 404),
    '/api/v1/acquisitions/acq-3': json({
      acquisition: queueRow({
        id: 'acq-3',
        item_labels: ['S01E03'],
        item_summary: 'S01E03',
        items: ['s01e03'],
      }),
      deleted_data: false,
      detached: "download removal failed for plugin instance 'client': unreachable",
      left_behind: '',
      removed: true,
    }),
    '/api/v1/queue': json(
      queuePage([
        queueRow(),
        queueRow({
          id: 'acq-2',
          item_labels: ['S01E02'],
          item_summary: 'S01E02',
          items: ['s01e02'],
        }),
        queueRow({
          id: 'acq-3',
          item_labels: ['S01E03'],
          item_summary: 'S01E03',
          items: ['s01e03'],
        }),
      ]),
    ),
  })

  const { container } = renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
  })

  await userEvent.click(
    await screen.findByRole('checkbox', { name: 'Select every entry on this page' }),
  )
  expect(await screen.findByText('3 entries selected')).toBeInTheDocument()

  const removeSelected = screen.getByRole('button', { name: 'Remove them' })
  await userEvent.click(removeSelected)
  // The review names what will go, rather than counting it.
  let question = await screen.findByRole('dialog', { name: /Remove 3 entries from the queue/ })
  expect(question).toHaveTextContent('Babylon 5 — S01E01')
  expect(question).toHaveTextContent('Babylon 5 — S01E02')
  expect(question).toHaveTextContent('Babylon 5 — S01E03')
  const choices = within(question).getAllByRole('checkbox', {
    name: 'Delete the downloaded data as well',
  })
  expect(choices).toHaveLength(1)
  expect(choices[0]).not.toBeChecked()
  await userEvent.keyboard('{Escape}')
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  expect(removeSelected).toHaveFocus()
  expect(sent(requests, 'DELETE', '/api/v1/acquisitions/acq-1')).toHaveLength(0)

  await userEvent.click(removeSelected)
  question = await screen.findByRole('dialog', { name: /Remove 3 entries from the queue/ })
  const reopenedChoices = within(question).getAllByRole('checkbox', {
    name: 'Delete the downloaded data as well',
  })
  expect(reopenedChoices).toHaveLength(1)
  expect(reopenedChoices[0]).not.toBeChecked()
  await userEvent.click(reopenedChoices[0] as HTMLElement)
  expect(
    await screen.findByRole('dialog', { name: /delete the downloaded data/ }),
  ).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)

  await userEvent.click(within(question).getByRole('button', { name: 'Remove them' }))

  // One host write per entry, and a refusal in the middle does not stop the
  // entries after it.
  await waitFor(() =>
    expect(sent(requests, 'DELETE', '/api/v1/acquisitions/acq-3')).toHaveLength(1),
  )
  expect(sent(requests, 'DELETE', '/api/v1/acquisitions/acq-1')).toHaveLength(1)
  expect(sent(requests, 'DELETE', '/api/v1/acquisitions/acq-2')).toHaveLength(1)
  for (const id of ['acq-1', 'acq-2', 'acq-3']) {
    const removal = new URL(sent(requests, 'DELETE', `/api/v1/acquisitions/${id}`)[0]?.url ?? '')
    expect(removal.searchParams.get('delete_data'), id).toBe('true')
  }

  expect(await screen.findByText('2 of 3 entries were removed.')).toBeInTheDocument()
  expect(screen.getByText('Babylon 5 — S01E02: unknown acquisition')).toBeInTheDocument()
  expect(
    screen.getByText(
      "Babylon 5 — S01E03: the download client was not told: download removal failed for plugin instance 'client': unreachable",
    ),
  ).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('a queue selection clears once its removal starts, and the receipt still names it', async () => {
  let answer: (response: Response) => void = () => undefined
  stubHost({
    '/api/v1/acquisitions/acq-1': () => new Promise<Response>((resolve) => (answer = resolve)),
    '/api/v1/queue': json(queuePage([queueRow()])),
  })
  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, { initialPath: '/queue' })

  await userEvent.click(
    await screen.findByRole('checkbox', { name: 'Select every entry on this page' }),
  )
  await userEvent.click(screen.getByRole('button', { name: 'Remove them' }))
  await userEvent.click(
    within(await screen.findByRole('dialog')).getByRole('button', { name: 'Remove them' }),
  )

  await waitFor(() =>
    expect(
      screen.getByRole('checkbox', { name: 'Select every entry on this page' }),
    ).not.toBeChecked(),
  )
  answer(Response.json({ detail: 'unknown acquisition' }, { status: 404 }))
  expect(await screen.findByText('0 of 1 entries were removed.')).toBeInTheDocument()
  expect(screen.getByText('Babylon 5 — S01E01: unknown acquisition')).toBeInTheDocument()
})

test('the reachable selection toolbar keeps focus and clears without an inactive action', async () => {
  stubHost({
    '/api/v1/queue': json(
      queuePage([
        queueRow(),
        queueRow({
          id: 'acq-2',
          item_labels: ['S01E02'],
          item_summary: 'S01E02',
          items: ['s01e02'],
        }),
      ]),
    ),
  })

  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, { initialPath: '/queue' })

  const toolbar = await screen.findByRole('region', { name: 'Clear the selected entries' })
  // Idle, the list's own total is the only count line.
  expect(screen.getByText('2 downloads')).toBeInTheDocument()
  expect(
    within(toolbar).getByText('0 entries selected').closest('[aria-hidden="true"]'),
  ).not.toBeNull()
  expect(within(toolbar).queryByRole('button')).not.toBeInTheDocument()

  const first = screen.getByRole('checkbox', {
    name: 'Select Babylon 5 — S01E01',
  })
  first.focus()
  await userEvent.keyboard(' ')
  expect(first).toHaveFocus()
  expect(within(toolbar).getByText('1 entry selected')).toBeInTheDocument()

  await userEvent.click(within(toolbar).getByRole('button', { name: 'Clear the selection' }))
  expect(
    within(toolbar).getByText('0 entries selected').closest('[aria-hidden="true"]'),
  ).not.toBeNull()
  expect(within(toolbar).queryByRole('button')).not.toBeInTheDocument()
  expect(first).not.toBeChecked()
})

test('an entry that leaves the queue leaves the selection rather than being asked for twice', async () => {
  let rows: readonly unknown[] = [
    queueRow(),
    queueRow({ id: 'acq-2', item_labels: ['S01E02'], item_summary: 'S01E02', items: ['s01e02'] }),
  ]
  const { requests } = stubHost({
    '/api/v1/acquisitions/acq-1': json({
      acquisition: queueRow(),
      deleted_data: false,
      detached: '',
      left_behind: '',
      removed: true,
    }),
    '/api/v1/acquisitions/acq-2': () => {
      // The host stops listing it the moment it is gone, which is what the
      // selection has to notice.
      rows = [queueRow()]
      return Response.json({
        acquisition: queueRow({
          id: 'acq-2',
          item_labels: ['S01E02'],
          item_summary: 'S01E02',
          items: ['s01e02'],
        }),
        deleted_data: false,
        detached: '',
        left_behind: '',
        removed: true,
      })
    },
    '/api/v1/queue': () => Response.json(queuePage(rows)),
  })

  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, { initialPath: '/queue' })

  await userEvent.click(
    await screen.findByRole('checkbox', { name: 'Select every entry on this page' }),
  )
  expect(await screen.findByText('2 entries selected')).toBeInTheDocument()

  // The row goes on its own — cleared here, but a finished transfer or another
  // tab would do the same thing to the queue under a held selection.
  await chooseRowAction('Babylon 5 — S01E02', 'Remove')
  await userEvent.click(await screen.findByRole('button', { name: 'Remove it' }))

  // The selection is resolved against the page the host just answered, so the
  // count follows the queue down rather than holding an id that is gone.
  expect(await screen.findByText('1 entry selected')).toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: 'Remove them' }))
  const question = await screen.findByRole('dialog', { name: /Remove 1 entry from the queue/ })
  expect(question).not.toHaveTextContent('S01E02')
  await userEvent.click(within(question).getByRole('button', { name: 'Remove them' }))

  await waitFor(() =>
    expect(sent(requests, 'DELETE', '/api/v1/acquisitions/acq-1')).toHaveLength(1),
  )
  // The stale id was never asked for a second time.
  expect(sent(requests, 'DELETE', '/api/v1/acquisitions/acq-2')).toHaveLength(1)
  expect(await screen.findByText('1 of 1 entries were removed.')).toBeInTheDocument()
})

test('a failed acquisition is diagnosed and recovered without leaving the queue', async () => {
  const refused = (title: string, reason: string, category: string) => ({
    category,
    indexer: 'controlled',
    reason,
    title,
  })
  const failed = queueRow({
    download_client: null,
    import_failures: [],
    id: 'acq-9',
    message: 'no candidate release was accepted',
    quality: null,
    rejections: [
      refused('Babylon.5.S01E01.CAM-GRP', "quality CAM is not allowed by profile 'Any'", 'quality'),
      refused('Babylon.5.S01E01.TS-GRP', "quality TS is not allowed by profile 'Any'", 'quality'),
      // The reason's words name a blocklist; the category says otherwise, and
      // the summary follows the category, never the English.
      refused('Babylon.5.S01E01.720p-GRP', 'release is blocklisted? no: wrong items', 'mismatch'),
      // The same release from the same indexer, refused a second time (seen
      // on the deployed host): both refusals are listed, each its own row.
      refused('Babylon.5.S01E01.CAM-GRP', "quality CAM is not allowed by profile 'Any'", 'quality'),
    ],
    release: null,
    state: 'failed',
  })
  const { requests } = stubHost({
    '/api/v1/acquisitions/acq-9/retry': json(
      queueRow({ id: 'acq-10', message: 'transfer started', state: 'grabbed' }),
      201,
    ),
    '/api/v1/queue': json(queuePage([failed])),
    '/api/v1/releases': json([]),
  })

  const consoleError = vi.spyOn(console, 'error')
  const { container } = renderApp(
    <QueuePage onSearch={vi.fn()} search={{ ...acquisitionSearch, state: 'failed' }} />,
    { initialPath: '/queue' },
  )

  // The Detail cell is the host's message and one line of reasons, most
  // common first, each count once; the setting behind them and every
  // release are in the row's details dialog, never in the row.
  expect(await screen.findByText('no candidate release was accepted')).toBeInTheDocument()
  const summary = screen.getByTestId('queue-rejection-summary-acq-9')
  expect(summary).toHaveTextContent('3 quality not in the profile · 1 not what was asked for')
  expect(screen.queryByTestId('queue-rejections-acq-9')).not.toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Review quality profiles' })).not.toBeInTheDocument()
  // Searching by hand is a row action, never a button in the Detail cell.
  expect(screen.queryByRole('button', { name: /Search by hand/ })).not.toBeInTheDocument()
  // Every release and the setting behind them are behind the Detail cell's
  // info button, grouped by reason.
  const info = screen.getByRole('button', { name: 'Details for Babylon 5 — S01E01' })
  await userEvent.click(info)
  const refusals = await screen.findByRole('dialog', { name: 'Download details' })
  const reasons = within(refusals).getByTestId('queue-rejections-acq-9')
  expect(within(refusals).getByRole('link', { name: 'Review quality profiles' })).toHaveAttribute(
    'href',
    '/settings/profiles',
  )
  expect(screen.queryByRole('link', { name: 'Open the blocklist' })).not.toBeInTheDocument()
  expect(reasons).toHaveTextContent("quality CAM is not allowed by profile 'Any'")
  expect(within(reasons).getAllByText('Babylon.5.S01E01.CAM-GRP')).toHaveLength(2)
  expect(within(reasons).getAllByText("quality CAM is not allowed by profile 'Any'")).toHaveLength(
    1,
  )
  expect(
    consoleError.mock.calls.filter((call) => call.map(String).join(' ').includes('same key')),
  ).toEqual([])
  consoleError.mockRestore()
  await expectNoAccessibilityViolations(container)
  await userEvent.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  await waitFor(() => expect(info).toHaveFocus())

  // Searching by hand, from the row's overflow, asks for the same items, where
  // any refused release can still be grabbed.
  const more = screen.getByRole('button', { name: 'More actions for Babylon 5 — S01E01' })
  await userEvent.click(more)
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Search by hand' }))
  expect(
    await screen.findByRole('dialog', { name: 'Search by hand for Babylon 5 — S01E01' }),
  ).toBeInTheDocument()
  await waitFor(() => expect(sent(requests, 'GET', '/api/v1/releases')).toHaveLength(1))
  const asked = new URL(sent(requests, 'GET', '/api/v1/releases')[0]?.url ?? '')
  expect(asked.searchParams.get('target')).toBe('tv/babylon-5')
  expect(asked.searchParams.getAll('items')).toEqual(['s01e01'])
  await userEvent.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  await waitFor(() => expect(more).toHaveFocus())

  // And the recovery is the same row.
  await userEvent.click(screen.getByRole('button', { name: 'Retry Babylon 5 — S01E01' }))
  await waitFor(() =>
    expect(sent(requests, 'POST', '/api/v1/acquisitions/acq-9/retry')).toHaveLength(1),
  )
  expect(
    await screen.findByText('Started again as a new download (Downloading).'),
  ).toBeInTheDocument()
})

test('a download refused mostly as blocklisted points at its blocklist entries', async () => {
  const blocked = (title: string) => ({
    category: 'blocklisted',
    indexer: 'controlled',
    reason: 'release is blocklisted since 2026-10-01: fake',
    title,
  })
  stubHost({
    '/api/v1/queue': json(
      queuePage([
        queueRow({
          id: 'acq-9',
          rejections: [blocked('One-GRP'), blocked('Two-GRP')],
          release: null,
          state: 'failed',
        }),
      ]),
    ),
  })

  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, { initialPath: '/queue' })

  expect(await screen.findByTestId('queue-rejection-summary-acq-9')).toHaveTextContent(
    '2 blocklisted',
  )
  await userEvent.click(screen.getByRole('button', { name: /^Details for / }))
  expect(await screen.findByRole('link', { name: 'Open the blocklist' })).toHaveAttribute(
    'href',
    `/blocklist?page=1&target=${encodeURIComponent('tv/babylon-5')}`,
  )
  expect(screen.queryByRole('link', { name: 'Review quality profiles' })).not.toBeInTheDocument()
})

test('a queue action that fails carries the host reason and can be dismissed', async () => {
  stubHost({
    '/api/v1/acquisitions/acq-1/retry': json({ detail: 'unknown acquisition' }, 404),
    '/api/v1/queue': json(queuePage([queueRow()])),
  })

  const { container } = renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
  })

  await chooseRowAction('Babylon 5 — S01E01', 'Retry')

  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent('The retry did not run')
  expect(alert).toHaveTextContent('unknown acquisition')
  await expectNoAccessibilityViolations(container)
  await userEvent.click(screen.getByRole('button', { name: /^Dismiss/ }))
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

test('every action label survives the pseudo-locale', async () => {
  stubHost({ '/api/v1/queue': json(queuePage([queueRow()])) })

  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, {
    initialPath: '/queue',
    locale: 'en-XA',
  })

  // Bracketed, lengthened, and the title placeholder still filled in.
  const controls = await screen.findAllByRole('button', { name: /⟦.+⟧\s*Babylon 5 — S01E01/ })
  // The details button, the visible Import and the overflow trigger carry the
  // entry their placeholder named; the overflow's retry, block and remove are
  // translated.
  expect(controls).toHaveLength(3)
  await userEvent.click(controls[2] as HTMLElement)
  const items = within(await screen.findByRole('menu')).getAllByRole('menuitem')
  expect(items).toHaveLength(3)
  for (const item of items) expect(item.textContent).toMatch(/^⟦.+⟧$/)
})

test('a row keeps its next step visible and the rest one keyboard menu away', async () => {
  const { requests } = stubHost({ '/api/v1/queue': json(queuePage([queueRow()])) })

  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, { initialPath: '/queue' })

  // A grabbed entry's next step is importing it: an icon button named for the
  // entry, the only action outside the overflow.
  expect(
    await screen.findByRole('button', { name: 'Import Babylon 5 — S01E01' }),
  ).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /^(Retry|Remove|Block)/ })).not.toBeInTheDocument()

  const more = screen.getByRole('button', { name: 'More actions for Babylon 5 — S01E01' })
  more.focus()
  await userEvent.keyboard('{Enter}')
  const menu = await screen.findByRole('menu', { name: 'More actions for Babylon 5 — S01E01' })
  expect(
    within(menu)
      .getAllByRole('menuitem')
      .map((item) => item.textContent),
  ).toEqual(['Retry', 'Block release', 'Remove'])
  await waitFor(() => expect(within(menu).getByRole('menuitem', { name: 'Retry' })).toHaveFocus())
  await userEvent.keyboard('{ArrowDown}')
  expect(within(menu).getByRole('menuitem', { name: 'Block release' })).toHaveFocus()
  await userEvent.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('menu')).not.toBeInTheDocument())
  await waitFor(() => expect(more).toHaveFocus())

  // A destructive item opens its named confirmation, and cancelling it
  // returns to the overflow trigger with nothing sent.
  await userEvent.keyboard('{Enter}')
  await screen.findByRole('menu')
  await userEvent.keyboard('{ArrowDown}{ArrowDown}{Enter}')
  expect(
    await screen.findByRole('dialog', { name: /Remove Babylon 5 — S01E01/ }),
  ).toBeInTheDocument()
  await userEvent.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  await waitFor(() => expect(more).toHaveFocus())
  expect(sent(requests, 'DELETE', '/api/v1/acquisitions/acq-1')).toHaveLength(0)
})

test('cancelling single-row or bulk removal resets delete-data checkbox', async () => {
  const { requests } = stubHost({
    '/api/v1/acquisitions/acq-1': json({
      acquisition: queueRow(),
      deleted_data: true,
      detached: '',
      left_behind: '',
      removed: true,
    }),
    '/api/v1/queue': json(queuePage([queueRow()])),
  })

  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, { initialPath: '/queue' })

  // Single-row remove: check delete data, cancel, reopen -> unchecked.
  await chooseRowAction('Babylon 5 — S01E01', 'Remove')
  let dialog = await screen.findByRole('dialog', { name: /Remove Babylon 5 — S01E01/ })
  let checkbox = within(dialog).getByRole('checkbox', {
    name: 'Delete the downloaded data as well',
  })
  await userEvent.click(checkbox)
  expect(checkbox).toBeChecked()
  await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

  await chooseRowAction('Babylon 5 — S01E01', 'Remove')
  dialog = await screen.findByRole('dialog', { name: /Remove Babylon 5 — S01E01/ })
  checkbox = within(dialog).getByRole('checkbox', { name: 'Delete the downloaded data as well' })
  expect(checkbox).not.toBeChecked()
  await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

  // Bulk remove: check delete data, cancel, reopen -> unchecked, then check and confirm.
  await userEvent.click(screen.getByRole('checkbox', { name: 'Select every entry on this page' }))
  await userEvent.click(screen.getByRole('button', { name: 'Remove them' }))
  dialog = await screen.findByRole('dialog', { name: /Remove 1 entry from the queue/ })
  checkbox = within(dialog).getByRole('checkbox', { name: 'Delete the downloaded data as well' })
  await userEvent.click(checkbox)
  expect(checkbox).toBeChecked()
  await userEvent.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

  await userEvent.click(screen.getByRole('button', { name: 'Remove them' }))
  dialog = await screen.findByRole('dialog', { name: /Remove 1 entry from the queue/ })
  checkbox = within(dialog).getByRole('checkbox', { name: 'Delete the downloaded data as well' })
  expect(checkbox).not.toBeChecked()
  await userEvent.click(checkbox)
  await userEvent.click(within(dialog).getByRole('button', { name: 'Remove them' }))

  await waitFor(() =>
    expect(sent(requests, 'DELETE', '/api/v1/acquisitions/acq-1')).toHaveLength(1),
  )
  const sentUrl = new URL(sent(requests, 'DELETE', '/api/v1/acquisitions/acq-1')[0]?.url ?? '')
  expect(sentUrl.searchParams.get('delete_data')).toBe('true')
})

test('bulk removing the last queue row preserves the outcome and detached warning', async () => {
  let queueReads = 0
  stubHost({
    '/api/v1/acquisitions/acq-1': json({
      acquisition: queueRow(),
      deleted_data: false,
      detached: "download removal failed for plugin instance 'client': unreachable",
      left_behind: '',
      removed: true,
    }),
    '/api/v1/queue': () => {
      queueReads += 1
      return Response.json(queuePage(queueReads === 1 ? [queueRow()] : []))
    },
  })

  renderApp(<QueuePage onSearch={vi.fn()} search={acquisitionSearch} />, { initialPath: '/queue' })

  await userEvent.click(
    await screen.findByRole('checkbox', { name: 'Select every entry on this page' }),
  )
  await userEvent.click(screen.getByRole('button', { name: 'Remove them' }))
  const dialog = await screen.findByRole('dialog', { name: /Remove 1 entry from the queue/ })
  await userEvent.click(within(dialog).getByRole('button', { name: 'Remove them' }))

  expect(await screen.findByText('Nothing is downloading.')).toBeInTheDocument()
  expect(screen.getByText('1 of 1 entries were removed.')).toBeInTheDocument()
  expect(
    screen.getByText(
      "Babylon 5 — S01E01: the download client was not told: download removal failed for plugin instance 'client': unreachable",
    ),
  ).toBeInTheDocument()
})
