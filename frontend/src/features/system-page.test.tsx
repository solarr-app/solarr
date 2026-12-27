import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { SystemEventsPage, SystemStatusPage } from './system-page'

/**
 * Diagnosis (ADR-0049): problems first with recovery guidance, stale and
 * unknown kept apart from healthy, one entry per distinct fault, every check
 * one disclosure away, and the bounded diagnostic log with its loading, empty
 * and unavailable states.
 */

type Handler = (request: Request, url: URL) => Response | Promise<Response>

// Status reads the host facts beside health, and Events the log files beside
// the log; a test about one leaves the other be.
const defaults: Readonly<Record<string, Handler>> = {
  'GET /api/v1/diagnostics/logging': () => Response.json({ files: [], level: 'info' }),
  'GET /api/v1/diagnostics/status': () => Response.json(hostStatus()),
  'GET /api/v1/diagnostics/updates': () =>
    Response.json({
      checked_at: null,
      current_version: '0.0.1',
      development: false,
      failed: false,
      latest_published_at: null,
      latest_version: null,
      releases: [],
      status: 'off',
    }),
}

function stubHost(handlers: Readonly<Record<string, Handler>>): { requests: Request[] } {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      requests.push(request.clone())
      const url = new URL(request.url)
      const handler = { ...defaults, ...handlers }[`${request.method} ${url.pathname}`]
      if (handler === undefined)
        return Promise.resolve(Response.json({ detail: 'no route' }, { status: 404 }))
      return Promise.resolve(handler(request, url))
    }),
  )
  return { requests }
}

afterEach(() => vi.unstubAllGlobals())

function check(extra: Readonly<Record<string, unknown>>) {
  return {
    category: 'host',
    checked_at: '2026-09-25T10:00:00Z',
    component: 'Database',
    duration_ms: 3,
    guidance: null,
    id: 'host:database',
    key: null,
    kind: null,
    message: 'The database answers',
    stale: false,
    status: 'ok',
    ...extra,
  }
}

function report(extra: Readonly<Record<string, unknown>> = {}) {
  return {
    checked_at: '2026-09-25T10:00:00Z',
    checks: [
      check({}),
      check({
        category: 'storage',
        component: '/mnt/media',
        guidance: 'storage-missing',
        id: 'storage:media',
        key: 'media',
        kind: 'root-folder',
        message: 'Root folder does not exist: /mnt/media',
        status: 'error',
      }),
      check({
        category: 'provider',
        component: 'Local indexer',
        guidance: 'provider-unreachable',
        id: 'indexer:local',
        key: 'local',
        kind: 'indexer',
        message: 'connection refused (removed)',
        status: 'error',
      }),
      check({
        category: 'provider',
        component: 'SABnzbd',
        id: 'download-client:sab',
        key: 'sab',
        kind: 'download-client',
        message: 'Connected',
        stale: true,
      }),
      check({
        category: 'provider',
        checked_at: null,
        component: 'TMDB',
        duration_ms: null,
        id: 'metadata-provider:tmdb',
        key: 'tmdb',
        kind: 'metadata-provider',
        message: '',
        status: 'unknown',
      }),
    ],
    run: {
      created: '2026-09-25T09:59:58Z',
      ended: '2026-09-25T10:00:00Z',
      id: '4',
      message: '',
      started: '2026-09-25T09:59:58Z',
      state: 'completed',
    },
    running: false,
    stale_after_seconds: 43200,
    ...extra,
  }
}

function entries(items: readonly Record<string, unknown>[], extra: Record<string, unknown> = {}) {
  return {
    capacity: 1000,
    components: ['acquisition', 'diagnostics'],
    items,
    page: 1,
    page_size: 50,
    pages: 1,
    total: items.length,
    ...extra,
  }
}

function hostStatus(extra: Readonly<Record<string, unknown>> = {}) {
  return {
    data_directory: '/config',
    disks: [
      {
        free_bytes: 5 * 1024 ** 4,
        locations: [
          { key: null, kind: 'data-directory', path: '/config' },
          { key: 'films', kind: 'root-folder', path: '/data/films' },
          { key: 'shows', kind: 'root-folder', path: '/data/shows' },
        ],
        total_bytes: 8 * 1024 ** 4,
      },
      {
        free_bytes: null,
        locations: [{ key: 'nas', kind: 'root-folder', path: '/mnt/nas' }],
        total_bytes: null,
      },
    ],
    python_version: '3.12.12',
    sqlite_version: '3.50.4',
    started_at: '2020-01-01T00:00:00Z',
    uptime_seconds: (2 * 24 + 3) * 3600 + 60,
    version: '0.0.1',
    ...extra,
  }
}

const entry = {
  component: 'diagnostics',
  id: 12,
  level: 'error',
  message: 'provider check failed for Local indexer: connection refused (removed)',
  time: '2026-09-25T10:00:00Z',
}

test('failing indexers from one Prowlarr suggest checking it first, with a link to the steps', async () => {
  const message = 'Indexers unavailable due to failures: One, Two'
  const availability = {
    component: 'Indexer availability',
    id: 'host:indexer-status',
    message,
    status: 'warning',
  }
  let guidance = 'indexers-shared-source'
  stubHost({
    'GET /api/v1/diagnostics/health': () =>
      Response.json(report({ checks: [check({ ...availability, guidance })] })),
  })
  const shared = renderApp(<SystemStatusPage />)

  const problems = within(await screen.findByTestId('health-problems'))
  expect(problems.getByText(message)).toBeInTheDocument()
  expect(problems.getByText(/comes from the same Prowlarr, so check it first/)).toBeInTheDocument()
  expect(problems.getByRole('link', { name: 'What to check in Prowlarr' })).toHaveAttribute(
    'href',
    'https://github.com/solarr-app/solarr/blob/main/docs/setup.md#prowlarr-indexers-fail-together',
  )
  shared.unmount()

  // Unrelated indexers keep the ordinary advice.
  guidance = 'provider-unreachable'
  renderApp(<SystemStatusPage />)
  const unrelated = within(await screen.findByTestId('health-problems'))
  expect(unrelated.getByText(/Check the provider’s address, credentials/)).toBeInTheDocument()
  expect(unrelated.queryByText(/Prowlarr/)).not.toBeInTheDocument()
})

test('problems come first with recovery guidance, and stale or unknown are not healthy', async () => {
  stubHost({
    'GET /api/v1/diagnostics/entries': () => Response.json(entries([entry])),
    'GET /api/v1/diagnostics/health': () => Response.json(report()),
  })
  const { container } = renderApp(<SystemStatusPage />)

  const problems = within(await screen.findByTestId('health-problems'))
  // Healthy components wait behind the disclosure; failures lead, then the
  // observations too old or too new to trust.
  expect(problems.queryByText('Database')).not.toBeInTheDocument()
  expect(
    problems
      .getAllByRole('row')
      .slice(1)
      .map((row) => within(row).getAllByRole('cell')[0]?.textContent),
  ).toEqual([
    expect.stringContaining('/mnt/media'),
    expect.stringContaining('Local indexer'),
    expect.stringContaining('SABnzbd'),
    expect.stringContaining('TMDB'),
  ])
  expect(
    within(screen.getByTestId('health-summary')).getByText('4 problems need attention'),
  ).toBeInTheDocument()
  expect(
    within(screen.getByTestId('health-summary')).getByText('1 check passed'),
  ).toBeInTheDocument()

  const failing = problems.getByText('Local indexer').closest('tr')
  expect(failing).not.toBeNull()
  const row = within(failing as HTMLElement)
  expect(row.getByText('Failing')).toBeInTheDocument()
  expect(row.getByText('Indexer')).toBeInTheDocument()
  expect(row.getByText('connection refused (removed)')).toBeInTheDocument()
  expect(row.getByText(/Check the provider’s address, credentials/)).toBeInTheDocument()
  // Each kind has its own Settings section; the fix link opens it.
  expect(row.getByRole('link', { name: 'Open settings for Local indexer' })).toHaveAttribute(
    'href',
    '/settings/indexers',
  )

  const stale = within(problems.getByText('SABnzbd').closest('tr') as HTMLElement)
  expect(stale.getByText('Stale')).toBeInTheDocument()
  expect(stale.getByText('Last result: Healthy')).toBeInTheDocument()
  expect(stale.queryByText('Healthy')).not.toBeInTheDocument()
  expect(stale.getByText(/Run the checks to refresh it/)).toBeInTheDocument()

  const unknown = within(problems.getByText('TMDB').closest('tr') as HTMLElement)
  expect(unknown.getByText('Not checked')).toBeInTheDocument()
  expect(unknown.getByText(/Not checked yet. Run the checks/)).toBeInTheDocument()
  expect(unknown.getByRole('link', { name: 'Open settings for TMDB' })).toHaveAttribute(
    'href',
    '/settings/metadata-sources',
  )
  // Every result is the run's, which the "Last checked" line already dates.
  expect(problems.queryByText((_, node) => node?.tagName === 'TIME')).not.toBeInTheDocument()

  const storage = within(problems.getByText('/mnt/media').closest('tr') as HTMLElement)
  expect(storage.getByText('Storage')).toBeInTheDocument()
  expect(storage.getByText(/The folder is missing or its disk is not mounted/)).toBeInTheDocument()
  expect(storage.getByRole('link', { name: 'Open root folders' })).toHaveAttribute(
    'href',
    '/settings/media-management#root-folders',
  )
  expect(screen.getByText('Problems found')).toBeInTheDocument()
  expect(screen.getByText(/Last checked/)).toBeInTheDocument()
  expect(screen.queryByRole('columnheader', { name: 'Checked' })).not.toBeInTheDocument()
  // Status is health, disk space and host facts; the log is Events' page.
  expect(screen.queryByTestId('diagnostic-entries')).not.toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('a healthy host states that every check passed and keeps each check one disclosure away', async () => {
  const indexer = {
    category: 'provider',
    component: 'Torrent Downloads (Prowlarr)',
    kind: 'indexer',
    message: 'indexer responded',
  }
  stubHost({
    'GET /api/v1/diagnostics/entries': () => Response.json(entries([])),
    'GET /api/v1/diagnostics/health': () =>
      Response.json(
        report({
          checks: [
            check({}),
            check({
              category: 'storage',
              component: '/mnt/media',
              id: 'storage:media',
              key: 'media',
              kind: 'root-folder',
              message: '12 GB free',
            }),
            check({ ...indexer, id: 'indexer:td-sonarr', key: 'td-sonarr' }),
            check({
              ...indexer,
              checked_at: '2026-09-25T10:00:00.4Z',
              id: 'indexer:td-radarr',
              key: 'td-radarr',
            }),
            check({
              category: 'provider',
              component: 'Old client',
              id: 'download-client:old',
              key: 'old',
              kind: 'download-client',
              message: 'instance disabled',
              status: 'disabled',
            }),
          ],
        }),
      ),
  })
  const user = userEvent.setup()
  const { container } = renderApp(<SystemStatusPage />)

  const summary = within(await screen.findByTestId('health-summary'))
  // Counts are the host's checks; the two Prowlarr copies are both counted.
  expect(summary.getByText('All 4 checks passed')).toBeInTheDocument()
  expect(summary.getByText('1 disabled')).toBeInTheDocument()
  expect(screen.getByText('Healthy', { selector: '[data-tone="ok"]' })).toBeInTheDocument()
  expect(screen.queryByTestId('health-problems')).not.toBeInTheDocument()
  expect(screen.queryByText('Torrent Downloads (Prowlarr)')).not.toBeInTheDocument()

  // By keyboard: the disclosure is a real button that reaches every check.
  const toggle = screen.getByRole('button', { name: 'All checks 5 checks' })
  expect(toggle).toHaveAttribute('aria-expanded', 'false')
  toggle.focus()
  await user.keyboard('{Enter}')
  expect(toggle).toHaveAttribute('aria-expanded', 'true')
  expect(within(screen.getByTestId('health-host')).getByText('Database')).toBeInTheDocument()
  expect(within(screen.getByTestId('health-storage')).getByText('/mnt/media')).toBeInTheDocument()
  const providers = within(screen.getByTestId('health-provider'))
  expect(providers.getAllByText('Torrent Downloads (Prowlarr)')).toHaveLength(1)
  expect(providers.getByText('2 instances: td-sonarr, td-radarr')).toBeInTheDocument()
  expect(providers.getByText('Disabled')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('failing indexers share one row that opens to each fault, while a lone failure keeps its own', async () => {
  const failing = {
    category: 'provider',
    component: 'Torrent Downloads (Prowlarr)',
    guidance: 'provider-unreachable',
    kind: 'indexer',
    message: 'HTTP 502 from http://prowlarr:9696/12/api',
    status: 'error',
  }
  stubHost({
    'GET /api/v1/diagnostics/entries': () => Response.json(entries([])),
    'GET /api/v1/diagnostics/health': () =>
      Response.json(
        report({
          checks: [
            check({}),
            check({ ...failing, id: 'indexer:td-sonarr', key: 'td-sonarr' }),
            check({ ...failing, id: 'indexer:td-radarr', key: 'td-radarr' }),
            check({
              ...failing,
              id: 'indexer:td-old',
              key: 'td-old',
              message: 'No answer within 10 seconds',
              guidance: 'provider-timeout',
            }),
            // An unactivated provider is reported live, stamped at read time.
            check({
              category: 'provider',
              checked_at: '2026-09-25T10:05:00Z',
              component: 'Jellyfin',
              guidance: 'provider-unavailable',
              id: 'media-server:jellyfin',
              key: 'jellyfin',
              kind: 'media-server',
              message: 'activation failed',
              status: 'error',
            }),
          ],
        }),
      ),
  })
  const user = userEvent.setup()
  const { container } = renderApp(<SystemStatusPage />)

  const problems = within(await screen.findByTestId('health-problems'))
  // The two indexer faults share one row; the lone media-server failure keeps its own.
  const rows = problems.getAllByRole('row').slice(1)
  expect(rows.map((row) => within(row).getAllByRole('cell')[0]?.textContent)).toEqual([
    '2 indexers failing',
    expect.stringContaining('Jellyfin'),
  ])
  const grouped = within(rows[0] as HTMLElement)
  expect(grouped.getByText('Failing')).toBeInTheDocument()
  expect(grouped.queryByText(failing.message)).not.toBeInTheDocument()

  // By keyboard: the row's disclosure names each indexer and opens to its fault.
  const toggle = grouped.getByRole('button', {
    name: 'Details Torrent Downloads (Prowlarr)',
  })
  expect(toggle).toHaveAttribute('aria-expanded', 'false')
  toggle.focus()
  await user.keyboard('{Enter}')
  expect(toggle).toHaveAttribute('aria-expanded', 'true')
  const members = grouped.getAllByRole('listitem')
  expect(members).toHaveLength(2)
  const shared = within(members[0] as HTMLElement)
  expect(shared.getByText('2 instances: td-sonarr, td-radarr')).toBeInTheDocument()
  expect(shared.getByText(failing.message)).toBeInTheDocument()
  expect(shared.getByText(/Check the provider’s address, credentials/)).toBeInTheDocument()
  expect(
    shared.getAllByRole('link', { name: 'Open settings for Torrent Downloads (Prowlarr)' }),
  ).toHaveLength(1)
  const timeout = within(members[1] as HTMLElement)
  expect(timeout.getByText('No answer within 10 seconds')).toBeInTheDocument()
  expect(timeout.queryByText(/instances/)).not.toBeInTheDocument()
  // Distinct faults are still counted once each.
  expect(
    within(screen.getByTestId('health-summary')).getByText('3 problems need attention'),
  ).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
  expect(problems.queryByText((_, node) => node?.tagName === 'TIME')).not.toBeInTheDocument()
  expect(
    within(screen.getByTestId('health-summary')).getByText('1 check passed'),
  ).toBeInTheDocument()
})

test('failing providers that share advice give it once, above their faults', async () => {
  const failing = {
    category: 'provider',
    guidance: 'provider-unreachable',
    kind: 'indexer',
    status: 'error',
  }
  stubHost({
    'GET /api/v1/diagnostics/entries': () => Response.json(entries([])),
    'GET /api/v1/diagnostics/health': () =>
      Response.json(
        report({
          checks: [
            check({}),
            check({
              ...failing,
              component: 'Nyaa',
              id: 'indexer:nyaa',
              key: 'nyaa',
              message: 'connection refused',
            }),
            check({
              ...failing,
              component: 'Old tracker',
              id: 'indexer:old',
              key: 'old',
              message: 'HTTP 502',
            }),
          ],
        }),
      ),
  })
  const user = userEvent.setup()
  renderApp(<SystemStatusPage />)

  const problems = within(await screen.findByTestId('health-problems'))
  await user.click(problems.getByRole('button', { name: 'Details Nyaa, Old tracker' }))
  // The same sentence under each indexer was the noise; each keeps
  // its own fault and its own settings link.
  expect(problems.getAllByText(/Check the provider’s address, credentials/)).toHaveLength(1)
  expect(problems.getByText('connection refused')).toBeInTheDocument()
  expect(problems.getByText('HTTP 502')).toBeInTheDocument()
  expect(problems.getByRole('link', { name: 'Open settings for Nyaa' })).toBeInTheDocument()
})

test('a kind row shows its worst status, and stale or unchecked providers are not counted as failing', async () => {
  const client = { category: 'provider', kind: 'download-client', guidance: 'provider-timeout' }
  const indexer = { category: 'provider', kind: 'indexer', message: '' }
  stubHost({
    'GET /api/v1/diagnostics/entries': () => Response.json(entries([])),
    'GET /api/v1/diagnostics/health': () =>
      Response.json(
        report({
          checks: [
            check({
              ...client,
              component: 'SABnzbd',
              id: 'download-client:sab',
              key: 'sab',
              message: 'Slow answer',
              status: 'warning',
            }),
            check({
              ...client,
              component: 'qBittorrent',
              id: 'download-client:qbit',
              key: 'qbit',
              message: 'No answer within 10 seconds',
              status: 'error',
            }),
            check({ ...indexer, component: 'Old', id: 'indexer:old', key: 'old', stale: true }),
            check({
              ...indexer,
              component: 'New',
              id: 'indexer:new',
              key: 'new',
              status: 'unknown',
            }),
          ],
        }),
      ),
  })
  renderApp(<SystemStatusPage />)

  const problems = within(await screen.findByTestId('health-problems'))
  const rows = problems.getAllByRole('row').slice(1)
  expect(rows.map((row) => within(row).getAllByRole('cell')[0]?.textContent)).toEqual([
    '2 download clients failing',
    expect.stringContaining('Old'),
    expect.stringContaining('New'),
  ])
  const grouped = within(rows[0] as HTMLElement)
  expect(grouped.getByText('Failing')).toBeInTheDocument()
  expect(grouped.queryByText('Warning')).not.toBeInTheDocument()
  expect(grouped.getByRole('button', { name: 'Details qBittorrent, SABnzbd' })).toBeInTheDocument()
})

test('an all-healthy host still reads as needing attention while one check is stale', async () => {
  stubHost({
    'GET /api/v1/diagnostics/entries': () => Response.json(entries([])),
    'GET /api/v1/diagnostics/health': () =>
      Response.json(report({ checks: [check({}), check({ id: 'host:plugins', stale: true })] })),
  })
  renderApp(<SystemStatusPage />)

  expect(await screen.findByText('Needs attention')).toBeInTheDocument()
  const problems = within(screen.getByTestId('health-problems'))
  expect(problems.getByText('Stale')).toBeInTheDocument()
  expect(problems.getByText('Last result: Healthy')).toBeInTheDocument()
  expect(
    within(screen.getByTestId('health-summary')).getByText('1 problem needs attention'),
  ).toBeInTheDocument()
  // Nothing configured to check is a setup gap, stated outside the disclosure.
  expect(screen.getByText('No root folders to check')).toBeInTheDocument()
  expect(screen.getByText('No providers to check')).toBeInTheDocument()
  // An indexer is where a household starts, so the setup gap opens that section.
  expect(screen.getByRole('link', { name: 'Open indexer settings' })).toHaveAttribute(
    'href',
    '/settings/indexers',
  )
})

test('before the first run every check is listed as not checked, without counts', async () => {
  const unchecked = { checked_at: null, duration_ms: null, message: '', status: 'unknown' }
  stubHost({
    'GET /api/v1/diagnostics/entries': () => Response.json(entries([])),
    'GET /api/v1/diagnostics/health': () =>
      Response.json(
        report({
          checked_at: null,
          checks: [
            check(unchecked),
            check({ ...unchecked, component: 'Plugins', id: 'host:plugins' }),
          ],
          run: null,
        }),
      ),
  })
  renderApp(<SystemStatusPage />)

  expect(await screen.findByText(/Checks have not run yet/)).toBeInTheDocument()
  const problems = within(screen.getByTestId('health-problems'))
  expect(problems.getAllByText('Not checked')).toHaveLength(2)
  expect(screen.queryByTestId('health-summary')).not.toBeInTheDocument()
})

test('running checks disables the action, polls, and shows the finished results', async () => {
  let running = false
  const { requests } = stubHost({
    'GET /api/v1/diagnostics/entries': () => Response.json(entries([])),
    'GET /api/v1/diagnostics/health': () => {
      if (!running) return Response.json(report({ checked_at: null, checks: [], run: null }))
      running = false
      return Response.json(report())
    },
    'POST /api/v1/diagnostics/health': () => {
      running = true
      return Response.json(report({ checks: [], running: true }), { status: 202 })
    },
  })
  const user = userEvent.setup()
  // Events beside Status, as a cached Events page would be after a visit.
  renderApp(
    <>
      <SystemStatusPage />
      <SystemEventsPage
        onSearch={vi.fn()}
        search={{ component: undefined, level: 'info', page: 1 }}
      />
    </>,
  )

  expect(await screen.findByText(/Checks have not run yet/)).toBeInTheDocument()
  // By keyboard: the action is a real button in the tab order.
  screen.getByRole('button', { name: 'Run checks' }).focus()
  await user.keyboard('{Enter}')

  // Pending, not disabled: focus stays on it and Enter again runs nothing.
  const checking = await screen.findByRole('button', { name: 'Checking…' })
  expect(checking).toHaveAttribute('aria-disabled', 'true')
  expect(checking).toHaveFocus()
  await user.keyboard('{Enter}')
  expect(screen.getByText(/Checks are running/)).toBeInTheDocument()
  expect(await screen.findByText('Local indexer', {}, { timeout: 4000 })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Run checks' })).toBeEnabled()
  expect(requests.filter((request) => request.method === 'POST')).toHaveLength(1)
  // The finished run's log lines are read at once, not at the next 15-second
  // tick: once on the mount, once when the POST settled, once when it ended.
  await waitFor(() =>
    expect(
      requests.filter((request) => request.url.includes('/api/v1/diagnostics/entries')).length,
    ).toBe(3),
  )
})

test('a refused run says so, and an unavailable health read offers a retry', async () => {
  let healthFails = true
  stubHost({
    'GET /api/v1/diagnostics/entries': () => Response.json(entries([])),
    'GET /api/v1/diagnostics/health': () =>
      healthFails
        ? Response.json({ detail: 'host is not running' }, { status: 500 })
        : Response.json(report({ checks: [check({})] })),
    'POST /api/v1/diagnostics/health': () =>
      Response.json({ detail: 'job service is shut down' }, { status: 503 }),
  })
  const user = userEvent.setup()
  renderApp(<SystemStatusPage />)

  expect(await screen.findByRole('alert')).toHaveTextContent('host is not running')
  // A failed read must not stop a person from asking for a fresh run.
  expect(screen.getByRole('button', { name: 'Run checks' })).toBeEnabled()
  healthFails = false
  await user.click(screen.getByRole('button', { name: 'Try again' }))
  await user.click(await screen.findByRole('button', { name: 'Run checks' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('job service is shut down')
})

test('the log filters by level and component through URL state and pages the host answer', async () => {
  const { requests } = stubHost({
    'GET /api/v1/diagnostics/entries': () =>
      Response.json(entries([entry], { page: 2, pages: 3, total: 101 })),
    'GET /api/v1/diagnostics/health': () => Response.json(report()),
  })
  const onSearch = vi.fn()
  const user = userEvent.setup()
  renderApp(
    <SystemEventsPage
      onSearch={onSearch}
      search={{ component: 'diagnostics', level: 'warning', page: 2 }}
    />,
  )

  const log = within(await screen.findByTestId('diagnostic-entries'))
  expect(log.getByText(entry.message)).toBeInTheDocument()
  expect(log.getByText('Error')).toBeInTheDocument()
  expect(screen.getByText(/101 messages · newest 1000 kept/)).toBeInTheDocument()
  const read = requests.find((request) => request.url.includes('/diagnostics/entries'))
  const query = new URL(read?.url ?? 'http://x').searchParams
  expect(query.get('level')).toBe('warning')
  expect(query.get('component')).toBe('diagnostics')
  expect(query.get('page')).toBe('2')

  await user.click(screen.getByRole('button', { name: /Level/ }))
  await user.click(await screen.findByRole('option', { name: 'Errors only' }))
  expect(onSearch).toHaveBeenLastCalledWith({ level: 'error', page: 1 })

  await user.click(screen.getByRole('button', { name: /Component/ }))
  await user.click(await screen.findByRole('option', { name: 'Any component' }))
  expect(onSearch).toHaveBeenLastCalledWith({ component: undefined, page: 1 })

  await user.click(screen.getByRole('button', { name: 'Next page' }))
  expect(onSearch).toHaveBeenLastCalledWith({ page: 3 })
})

test('a filtered empty log and an unavailable log are told apart from each other', async () => {
  let fails = false
  stubHost({
    'GET /api/v1/diagnostics/entries': () =>
      fails
        ? Response.json({ detail: 'diagnostic log unavailable' }, { status: 500 })
        : Response.json(entries([])),
    'GET /api/v1/diagnostics/health': () => Response.json(report()),
  })
  const user = userEvent.setup()
  renderApp(
    <SystemEventsPage
      onSearch={vi.fn()}
      search={{ component: undefined, level: 'error', page: 1 }}
    />,
  )

  expect(await screen.findByText('No messages match these filters')).toBeInTheDocument()
  fails = true
  await user.click(screen.getByRole('button', { name: 'Refresh log' }))
  const alert = await screen.findByText('diagnostic log unavailable')
  expect(alert.closest('[role="alert"]')).not.toBeNull()
})

test('Status lists disk space once per filesystem and states what the host is', async () => {
  stubHost({ 'GET /api/v1/diagnostics/health': () => Response.json(report()) })
  const { container } = renderApp(<SystemStatusPage />)

  const disks = within(await screen.findByTestId('disk-space'))
  const [shared, unread] = disks.getAllByRole('row').slice(1)
  const row = within(shared as HTMLElement)
  // One filesystem, one row, naming every configured location on it.
  expect(row.getByText('/config')).toBeInTheDocument()
  expect(row.getByText('(data directory)')).toBeInTheDocument()
  expect(row.getByText('/data/films')).toBeInTheDocument()
  expect(row.getByText('/data/shows')).toBeInTheDocument()
  expect(row.getByText('5TB free of 8TB')).toBeInTheDocument()
  // A location the host could not read shows no guessed figures.
  const missing = within(unread as HTMLElement)
  expect(missing.getByText('/mnt/nas')).toBeInTheDocument()
  expect(missing.getByText('Could not be read')).toBeInTheDocument()
  expect(missing.queryByText(/free of/)).not.toBeInTheDocument()

  const facts = within(screen.getByTestId('host-facts'))
  const fact = (label: string) => facts.getByText(label).nextElementSibling?.textContent
  expect(fact('Version')).toBe('0.0.1')
  expect(fact('Uptime')).toMatch(/^2 days, 3 hours \(since /)
  expect(fact('Data directory')).toBe('/config')
  expect(fact('Python')).toBe('3.12.12')
  expect(fact('SQLite')).toBe('3.50.4')
  await expectNoAccessibilityViolations(container)
})

test('an unreadable host status offers a retry while health still answers', async () => {
  let fails = true
  stubHost({
    'GET /api/v1/diagnostics/health': () => Response.json(report()),
    'GET /api/v1/diagnostics/status': () =>
      fails
        ? Response.json({ detail: 'host status unavailable' }, { status: 500 })
        : Response.json(hostStatus({ uptime_seconds: 30 })),
  })
  const user = userEvent.setup()
  renderApp(<SystemStatusPage />)

  expect(await screen.findByTestId('health-problems')).toBeInTheDocument()
  const alerts = await screen.findAllByText('host status unavailable')
  // Disk space and the host facts each say so in their own panel.
  expect(alerts).toHaveLength(2)
  expect(screen.queryByTestId('disk-space')).not.toBeInTheDocument()
  fails = false
  await user.click(screen.getAllByRole('button', { name: 'Try again' })[0] as HTMLElement)
  expect(await screen.findByTestId('disk-space')).toBeInTheDocument()
  expect(within(screen.getByTestId('host-facts')).getByText(/^0 minutes/)).toBeInTheDocument()
})

test('Events re-reads the log on its own while it is open', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  try {
    const { requests } = stubHost({
      'GET /api/v1/diagnostics/entries': () => Response.json(entries([entry])),
    })
    renderApp(
      <SystemEventsPage
        onSearch={vi.fn()}
        search={{ component: undefined, level: 'info', page: 1 }}
      />,
    )
    await screen.findByTestId('diagnostic-entries')
    const reads = () =>
      requests.filter((request) => request.url.includes('/api/v1/diagnostics/entries')).length
    expect(reads()).toBe(1)
    expect(screen.getByText(/first page refreshes every 15 seconds/)).toBeInTheDocument()
    await vi.advanceTimersByTimeAsync(15_000)
    await waitFor(() => expect(reads()).toBe(2))
  } finally {
    vi.useRealTimers()
  }
})

test('an older page of the log stays put instead of refreshing under its reader', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  try {
    const { requests } = stubHost({
      'GET /api/v1/diagnostics/entries': () =>
        Response.json(entries([entry], { page: 2, pages: 2, total: 51 })),
    })
    renderApp(
      <SystemEventsPage
        onSearch={vi.fn()}
        search={{ component: undefined, level: 'info', page: 2 }}
      />,
    )
    await screen.findByTestId('diagnostic-entries')
    await vi.advanceTimersByTimeAsync(31_000)
    expect(
      requests.filter((request) => request.url.includes('/api/v1/diagnostics/entries')),
    ).toHaveLength(1)
  } finally {
    vi.useRealTimers()
  }
})

test('a role that cannot change settings is shown the problems but not sent to fix them', async () => {
  stubHost({
    'GET /api/v1/diagnostics/entries': () => Response.json(entries([entry])),
    'GET /api/v1/diagnostics/health': () => Response.json(report()),
  })
  renderApp(<SystemStatusPage />, { session: sessionFor('viewer') })

  const problems = within(await screen.findByTestId('health-problems'))
  expect(problems.getByText('Local indexer')).toBeInTheDocument()
  expect(problems.queryByRole('link', { name: /Open settings for/ })).toBeNull()
  expect(problems.queryByRole('link', { name: 'Open root folders' })).toBeNull()
})

test('Events lists the log files to download and saves the log level', async () => {
  let level = 'info'
  const { requests } = stubHost({
    'GET /api/v1/diagnostics/entries': () => Response.json(entries([])),
    'GET /api/v1/diagnostics/logging': () =>
      Response.json({
        files: [
          { modified: '2026-10-10T09:30:00Z', name: 'solarr.txt', size: 2048 },
          { modified: '2026-10-09T22:00:00Z', name: 'solarr.txt.1', size: 1_048_576 },
        ],
        level,
      }),
    'PUT /api/v1/diagnostics/logging': async (request) => {
      level = ((await request.json()) as { level: string }).level
      return Response.json({ files: [], level })
    },
  })
  const user = userEvent.setup()
  renderApp(
    <SystemEventsPage
      onSearch={vi.fn()}
      search={{ component: undefined, level: 'info', page: 1 }}
    />,
  )

  const files = within(await screen.findByTestId('log-files'))
  const current = files.getByRole('link', { name: 'solarr.txt' })
  expect(current).toHaveAttribute('download', 'solarr.txt')
  expect(current.getAttribute('href')).toMatch(/\/api\/v1\/diagnostics\/log-files\/solarr\.txt$/)
  expect(files.getByRole('link', { name: 'solarr.txt.1' })).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: /Log level/ }))
  await user.click(await screen.findByRole('option', { name: 'Debug' }))

  await waitFor(() =>
    expect(screen.getByRole('button', { name: /Log level/ })).toHaveTextContent('Debug'),
  )
  const saved = requests.filter((request) => request.method === 'PUT')
  expect(saved).toHaveLength(1)
  expect(await saved[0]?.json()).toEqual({ level: 'debug' })
  await expectNoAccessibilityViolations(document.body)
})

test('a refused log level says so, and a host without a log folder says it has no files', async () => {
  stubHost({
    'GET /api/v1/diagnostics/entries': () => Response.json(entries([])),
    'PUT /api/v1/diagnostics/logging': () =>
      Response.json({ detail: 'settings are read-only' }, { status: 409 }),
  })
  const user = userEvent.setup()
  renderApp(
    <SystemEventsPage
      onSearch={vi.fn()}
      search={{ component: undefined, level: 'info', page: 1 }}
    />,
  )

  expect(await screen.findByText('No log files')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: /Log level/ }))
  await user.click(await screen.findByRole('option', { name: 'Debug' }))

  const alert = await screen.findByText('settings are read-only')
  expect(alert.closest('[role="alert"]')).not.toBeNull()
  expect(screen.getByRole('button', { name: /Log level/ })).toHaveTextContent('Info')
})

test('a role that cannot change settings reads the log level and downloads files', async () => {
  stubHost({
    'GET /api/v1/diagnostics/entries': () => Response.json(entries([])),
    'GET /api/v1/diagnostics/logging': () =>
      Response.json({
        files: [{ modified: '2026-10-10T09:30:00Z', name: 'solarr.txt', size: 2048 }],
        level: 'debug',
      }),
  })
  renderApp(
    <SystemEventsPage
      onSearch={vi.fn()}
      search={{ component: undefined, level: 'info', page: 1 }}
    />,
    { session: sessionFor('viewer') },
  )

  const files = within(await screen.findByTestId('log-files'))
  expect(files.getByRole('link', { name: 'solarr.txt' })).toBeInTheDocument()
  expect(screen.getByText('Log level: Debug')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Log level/ })).toBeNull()
})

test('credits each metadata service the way its terms ask', async () => {
  stubHost({ 'GET /api/v1/diagnostics/health': () => Response.json(report()) })
  renderApp(<SystemStatusPage />)

  const credits = await screen.findByRole('region', { name: 'Credits' })
  expect(within(credits).getByRole('img', { name: 'TMDB' })).toHaveAttribute(
    'src',
    expect.stringContaining('/tmdb-logo.svg'),
  )
  expect(credits).toHaveTextContent('is not endorsed, certified, or otherwise approved by TMDB')
  expect(within(credits).getByRole('link', { name: 'TheTVDB.com' })).toHaveAttribute(
    'href',
    'https://thetvdb.com',
  )
  expect(within(credits).getByRole('link', { name: 'TVmaze' })).toHaveAttribute(
    'href',
    'https://www.tvmaze.com',
  )
  expect(within(credits).getByRole('link', { name: 'TheXEM' })).toHaveAttribute(
    'href',
    'https://thexem.info',
  )
})
