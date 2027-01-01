import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { LibrarySearch } from '../routing/state'
import {
  mediaKinds,
  mediaKindsWithoutAudiobookSearch,
  mediaKindsWithoutAudiobooks,
} from '../test/media-kinds'
import { renderApp } from '../test/render'
import { AddPage } from './add-page'
import { CalendarPage } from './calendar-page'
import { FormatsPage } from './formats-page'
import { LibraryPage } from './library-page'
import { useAcquisition } from './media-kinds'
import { ProfilesPage } from './profiles-page'
import { ProvidersPage } from './providers-page'
import { SetupChecklist } from './setup-readiness'
import { WantedPage } from './wanted-page'

/**
 * A media kind the host has switched off is missing from every page but
 * General, and what is stored for it is sent back untouched.
 */

afterEach(() => vi.unstubAllGlobals())

type Answer = (request: Request) => Response | Promise<Response>

function stubHost(routes: Readonly<Record<string, unknown>>): Request[] {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      requests.push(request.clone())
      const answer = routes[new URL(request.url).pathname]
      if (answer === undefined) return Promise.resolve(Response.json({}, { status: 404 }))
      return Promise.resolve(
        typeof answer === 'function' ? (answer as Answer)(request) : Response.json(answer),
      )
    }),
  )
  return requests
}

const sent = (requests: readonly Request[], method: string, path: string) =>
  requests.filter((request) => request.method === method && new URL(request.url).pathname === path)

const searches = (requests: readonly Request[], path: string) =>
  sent(requests, 'GET', path).map((request) => new URL(request.url).searchParams.get('kind'))

const definition = (domain: string, id: string, name: string) => ({
  domain,
  id,
  modifier: 'none',
  name,
  resolutions: [],
  source: 'unknown',
})

const definitions = [
  definition('video', 'webdl-1080p', 'WEBDL-1080p'),
  definition('audiobook', 'm4b-high', 'M4B High'),
]

const profile = {
  cutoff: null,
  cutoff_format_score: 0,
  domain: 'video',
  format_scores: {},
  groups: [['webdl-1080p']],
  id: 1,
  key: 'web',
  language: null,
  min_format_score: 0,
  min_upgrade_format_score: 1,
  name: 'Web',
  upgrade_allowed: false,
}
const spoken = {
  ...profile,
  domain: 'audiobook',
  groups: [['m4b-high']],
  id: 2,
  key: 'spoken',
  name: 'Spoken',
}

const profileRoutes = {
  '/api/v1/custom-formats': [],
  '/api/v1/quality-definitions': definitions,
  '/api/v1/quality-profiles': [profile, spoken],
}

test('profiles of a kind that is off are not listed, offered or started', async () => {
  stubHost({ ...profileRoutes, '/api/v1/media-kinds': mediaKindsWithoutAudiobooks })
  const user = userEvent.setup()
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await screen.findByText('Web')
  expect(screen.queryByText('Spoken')).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: /Qualities this host knows/ }))
  expect(screen.getByRole('table', { name: 'Quality definitions' })).toBeInTheDocument()
  expect(screen.queryByText('M4B High')).not.toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Add a profile' }))
  const dialog = within(await screen.findByRole('dialog', { name: 'New profile' }))
  expect(dialog.queryByRole('button', { name: /Quality type/ })).not.toBeInTheDocument()
  expect(dialog.queryByRole('button', { name: 'M4B' })).not.toBeInTheDocument()
})

test('profiles of a kind that is on are listed with a type picker', async () => {
  stubHost({ ...profileRoutes, '/api/v1/media-kinds': mediaKinds })
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  expect(await screen.findByText('Spoken')).toBeInTheDocument()
  await userEvent.click(
    within(screen.getByRole('region', { name: 'Video profiles' })).getByRole('button', {
      name: /Add a profile/,
    }),
  )
  const dialog = within(await screen.findByRole('dialog', { name: 'New profile' }))
  expect(dialog.getByRole('button', { name: /Quality type/ })).toBeInTheDocument()
})

test('a profile of a kind that is off does not finish the setup', async () => {
  stubHost({
    '/api/v1/media-kinds': mediaKindsWithoutAudiobooks,
    '/api/v1/quality-profiles': [spoken],
    '/api/v1/root-folders': [],
    '/api/v1/indexers': [],
    '/api/v1/download-clients': [],
    '/api/v1/metadata-providers': [],
  })
  renderApp(<SetupChecklist />)

  const list = await screen.findByTestId('setup-checklist')
  expect(within(list).getByRole('link', { name: /quality profile/i })).toBeInTheDocument()
})

test('an audiobook profile alone does not finish the setup, and one of each type does', async () => {
  const host = {
    '/api/v1/media-kinds': mediaKinds,
    '/api/v1/root-folders': [],
    '/api/v1/indexers': [],
    '/api/v1/download-clients': [],
    '/api/v1/metadata-providers': [],
  }
  stubHost({ ...host, '/api/v1/quality-profiles': [spoken] })
  const { unmount } = renderApp(<SetupChecklist />)
  const list = await screen.findByTestId('setup-checklist')
  expect(within(list).getByRole('link', { name: /quality profile/i })).toBeInTheDocument()
  unmount()

  stubHost({ ...host, '/api/v1/quality-profiles': [profile, spoken] })
  renderApp(<SetupChecklist />)
  const ready = await screen.findByTestId('setup-checklist')
  expect(within(ready).queryByRole('link', { name: /quality profile/i })).not.toBeInTheDocument()
})

const format = (id: number, key: string, name: string, kinds: readonly string[]) => ({
  enabled: true,
  id,
  include_when_renaming: false,
  key,
  media_kinds: kinds,
  name,
  specifications: [
    {
      kind: 'release-title',
      label: 'x',
      negate: false,
      parameters: { pattern: 'x' },
      required: false,
    },
  ],
})

const formatRoutes = {
  '/api/v1/custom-formats': [
    format(1, 'all', 'Everywhere', ['movie', 'tv', 'audiobook']),
    format(2, 'spoken', 'Unabridged', ['audiobook']),
  ],
  '/api/v1/custom-formats/all': format(1, 'all', 'Everywhere', ['movie', 'audiobook']),
  '/api/v1/quality-profiles': [profile, spoken],
  '/api/v1/media-kinds': mediaKindsWithoutAudiobooks,
}

test('formats say and offer nothing of a kind that is off, and keep its scope', async () => {
  const requests = stubHost(formatRoutes)
  const user = userEvent.setup()
  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  const everywhere = await screen.findByTestId('format-all')
  await waitFor(() => expect(sent(requests, 'GET', '/api/v1/media-kinds')).not.toHaveLength(0))
  expect(everywhere).not.toHaveTextContent('Only')
  expect(screen.queryByTestId('format-spoken')).not.toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Edit Everywhere' }))
  const fields = within(await screen.findByTestId('format-media-kinds'))
  expect(fields.queryByRole('checkbox', { name: 'Audiobooks' })).not.toBeInTheDocument()
  await user.click(fields.getByRole('checkbox', { name: 'Series' }))
  await user.click(screen.getByRole('button', { name: 'Save the format' }))

  await waitFor(() => expect(sent(requests, 'PUT', '/api/v1/custom-formats/all')).toHaveLength(1))
  expect(await sent(requests, 'PUT', '/api/v1/custom-formats/all')[0]?.json()).toMatchObject({
    media_kinds: ['movie', 'audiobook'],
  })
})

test('replacing a format keeps what it judges for a kind that is off', async () => {
  const requests = stubHost({
    ...formatRoutes,
    '/api/v1/custom-formats/translate': {
      formats: [
        {
          conflict: true,
          enabled: true,
          include_when_renaming: false,
          key: 'all',
          losses: [],
          name: 'Everywhere',
          specifications: format(1, 'all', 'Everywhere', []).specifications,
        },
      ],
    },
    '/api/v1/custom-formats/import': {
      formats: [
        {
          enabled: true,
          key: 'all-2',
          losses: [],
          name: 'Everywhere',
          refusal: '',
          replaced: true,
          specifications: 1,
          stored: true,
        },
      ],
    },
  })
  const user = userEvent.setup()
  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await screen.findByTestId('format-all')
  fireEvent.change(screen.getByLabelText('Document'), {
    target: { value: JSON.stringify([{ name: 'Everywhere' }]) },
  })
  await user.click(
    screen.getByRole('checkbox', { name: 'Overwrite a stored format whose key matches' }),
  )
  await user.click(screen.getByRole('button', { name: /^Import/ }))

  // The host gives films and series their own copy; the original is not rewritten.
  await screen.findByTestId('format-import-report')
  expect(sent(requests, 'POST', '/api/v1/custom-formats/import')).toHaveLength(1)
  expect(sent(requests, 'PUT', '/api/v1/custom-formats/all')).toHaveLength(0)
})

const titles = {
  items: [],
  page: 1,
  page_size: 50,
  pages: 0,
  total: 0,
}

const librarySearch: LibrarySearch = {
  descending: false,
  kind: 'audiobook',
  monitored: undefined,
  query: undefined,
  sort: 'title',
}

test('a filter on a kind that is off falls back to an enabled tab', async () => {
  const requests = stubHost({
    '/api/v1/library': titles,
    '/api/v1/library/fields': [],
    '/api/v1/media-kinds': mediaKindsWithoutAudiobooks,
  })
  renderApp(<LibraryPage onSearch={vi.fn()} search={librarySearch} />)

  await waitFor(() => expect(searches(requests, '/api/v1/library').at(-1)).toBe('movie'))
  const tablist = await screen.findByRole('tablist', { name: 'Media type' })
  const tabs = within(tablist).getAllByRole('tab')
  expect(tabs.map((tab) => tab.textContent)).toEqual(['Movies', 'TV'])
  expect(tabs[0]).toHaveAttribute('aria-selected', 'true')
})

test('a filter on a kind that only lacks searching is kept', async () => {
  const requests = stubHost({
    '/api/v1/library': titles,
    '/api/v1/library/fields': [],
    '/api/v1/media-kinds': mediaKindsWithoutAudiobookSearch,
  })
  renderApp(<LibraryPage onSearch={vi.fn()} search={librarySearch} />)

  const tab = await screen.findByRole('tab', { name: 'Audiobooks' })
  expect(tab).toHaveAttribute('aria-selected', 'true')
  expect(searches(requests, '/api/v1/library')).toEqual(['audiobook'])
})

test('the add page searches every kind where the one asked for is off', async () => {
  const requests = stubHost({
    '/api/v1/media-kinds': mediaKindsWithoutAudiobooks,
    '/api/v1/metadata-providers': [{ ...instance, key: 'tmdb', name: 'TMDB' }],
    '/api/v1/metadata/search': { candidates: [], term: 'dune', unavailable: [] },
  })
  renderApp(<AddPage onSearch={vi.fn()} search={{ kind: 'audiobook', query: 'dune' }} />, {
    initialPath: '/add',
  })

  await waitFor(() => expect(searches(requests, '/api/v1/metadata/search').at(-1)).toBeNull())
  expect(screen.getByRole('button', { name: /Media type/ })).toHaveTextContent('All media')
})

const indexer = {
  capabilities: [],
  config_schema_version: 1,
  configuration_schema: {
    additionalProperties: false,
    properties: {
      url: { title: 'URL', type: 'string' },
      audiobook_categories: {
        media_kind: 'audiobook',
        title: 'Audiobook categories',
        type: 'string',
      },
    },
    required: ['url'],
    type: 'object',
  },
  contract_version: 1,
  display_name: 'Newznab',
  implementation_version: '1.0.0',
  kind: 'indexer',
  plugin_id: 'newznab',
}

const instance = {
  config_schema_version: 1,
  configuration: { audiobook_categories: '3030', url: 'https://nzb.example' },
  enabled: true,
  id: 1,
  key: 'nzb',
  message: 'adapter available',
  name: 'Books only',
  plugin_id: 'newznab',
  provenance: null,
  status: 'available',
  tag_ids: [],
}

function indexerRoutes(kinds: unknown) {
  return {
    '/api/v1/media-kinds': kinds,
    '/api/v1/indexers': [instance],
    '/api/v1/indexers/nzb': instance,
    '/api/v1/plugins': [indexer],
    '/api/v1/tags': [],
  }
}

test('a field for a kind that is off is not shown, and its value is saved unchanged', async () => {
  const requests = stubHost(indexerRoutes(mediaKindsWithoutAudiobooks))
  const user = userEvent.setup()
  renderApp(<ProvidersPage kind="indexer" />)

  await user.click(await screen.findByRole('button', { name: 'Edit Books only' }))
  const dialog = within(await screen.findByRole('dialog'))
  expect(dialog.getByLabelText('URL')).toBeInTheDocument()
  expect(dialog.queryByLabelText('Audiobook categories')).not.toBeInTheDocument()
  await user.click(dialog.getByRole('button', { name: /^Save/ }))

  await waitFor(() => expect(sent(requests, 'PUT', '/api/v1/indexers/nzb')).toHaveLength(1))
  expect(await sent(requests, 'PUT', '/api/v1/indexers/nzb')[0]?.json()).toMatchObject({
    configuration: { audiobook_categories: '3030', url: 'https://nzb.example' },
  })
})

test('a field for a kind that is on is shown', async () => {
  stubHost(indexerRoutes(mediaKinds))
  renderApp(<ProvidersPage kind="indexer" />)

  await userEvent.click(await screen.findByRole('button', { name: 'Edit Books only' }))
  expect(await screen.findByLabelText('Audiobook categories')).toHaveValue('3030')
})

function Acquires() {
  const acquires = useAcquisition()
  return <p>{`film ${acquires('movie')}, book ${acquires('audiobook')}`}</p>
}

test('nothing is offered to search for a kind that is off', async () => {
  stubHost({ '/api/v1/media-kinds': mediaKindsWithoutAudiobooks })
  renderApp(<Acquires />)

  expect(await screen.findByText('film true, book false')).toBeInTheDocument()
})

test('the release tester offers no profile of a kind that is off', async () => {
  stubHost(formatRoutes)
  const user = userEvent.setup()
  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await user.click(await screen.findByRole('button', { name: /Quality profile/ }))
  await screen.findByRole('option', { name: 'Web' })
  expect(screen.queryByRole('option', { name: 'Spoken' })).not.toBeInTheDocument()
})

test('a format only of kinds that are off is not listed, counted or exported', async () => {
  const requests = stubHost({
    ...formatRoutes,
    '/api/v1/custom-formats/export': { documents: [], losses: [], surface: 'radarr' },
  })
  const user = userEvent.setup()
  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await screen.findByTestId('format-all')
  expect(screen.queryByTestId('format-spoken')).not.toBeInTheDocument()
  expect(screen.getByText('1 custom format')).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Select every format' }))
  await user.click(screen.getByRole('button', { name: 'Build the document' }))
  await waitFor(() =>
    expect(sent(requests, 'POST', '/api/v1/custom-formats/export')).toHaveLength(1),
  )
  expect(await sent(requests, 'POST', '/api/v1/custom-formats/export')[0]?.json()).toMatchObject({
    keys: ['all'],
  })
})

test('the release tester claims no format only of kinds that are off', async () => {
  const verdict = (key: string, name: string) => ({
    enabled: true,
    key,
    matched: true,
    name,
    score: 0,
    specifications: [],
  })
  stubHost({
    ...formatRoutes,
    '/api/v1/custom-formats/test': {
      assumed_language: null,
      formats: [verdict('all', 'Everywhere'), verdict('spoken', 'Unabridged')],
      profile: null,
      release: {
        edition: null,
        languages: [],
        modifier: 'none',
        release_group: '',
        resolution: 1080,
        source: 'webdl',
        subtitle_languages: [],
        title: 'Dune 1080p',
        year: null,
      },
      score: null,
      size: null,
      title: 'Dune 1080p',
    },
  })
  const user = userEvent.setup()
  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await screen.findByTestId('format-all')
  await user.type(screen.getByLabelText('Release title'), 'Dune 1080p')
  await user.click(screen.getByRole('button', { name: 'Test the release' }))

  const verdicts = await screen.findByTestId('format-verdicts')
  expect(verdicts).toHaveTextContent('Everywhere')
  expect(verdicts).not.toHaveTextContent('Unabridged')
})

test('an import never overwrites a format hidden with its kind', async () => {
  const requests = stubHost({
    ...formatRoutes,
    // A host that names the hidden format's own key.
    '/api/v1/custom-formats/translate': {
      formats: [
        {
          conflict: true,
          enabled: true,
          include_when_renaming: false,
          key: 'spoken',
          losses: [],
          name: 'Unabridged',
          specifications: format(2, 'spoken', 'Unabridged', []).specifications,
        },
      ],
    },
  })
  const user = userEvent.setup()
  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await screen.findByTestId('format-all')
  fireEvent.change(screen.getByLabelText('Document'), {
    target: { value: JSON.stringify([{ name: 'Unabridged' }]) },
  })
  await user.click(
    screen.getByRole('checkbox', { name: 'Overwrite a stored format whose key matches' }),
  )
  await user.click(screen.getByRole('button', { name: /^Import/ }))

  await screen.findByTestId('format-import-report')
  expect(
    requests.filter(
      (request) =>
        request.method !== 'GET' && !new URL(request.url).pathname.endsWith('/translate'),
    ),
  ).toHaveLength(0)
})

test('a profile keeps, uncounted, the score of a format hidden with its kind', async () => {
  const scored = { ...profile, format_scores: { all: 5, spoken: 7 } }
  const requests = stubHost({
    ...profileRoutes,
    '/api/v1/custom-formats': formatRoutes['/api/v1/custom-formats'],
    '/api/v1/quality-profiles': [scored],
    '/api/v1/quality-profiles/web': scored,
    '/api/v1/media-kinds': mediaKindsWithoutAudiobooks,
  })
  const user = userEvent.setup()
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  expect(await screen.findByText('1 custom format scored')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Edit Web' }))
  const dialog = within(await screen.findByRole('dialog'))
  expect(dialog.getByLabelText('Everywhere')).toBeInTheDocument()
  expect(dialog.queryByLabelText('Unabridged')).not.toBeInTheDocument()
  await user.click(dialog.getByRole('button', { name: /^Save/ }))

  await waitFor(() => expect(sent(requests, 'PUT', '/api/v1/quality-profiles/web')).toHaveLength(1))
  expect(await sent(requests, 'PUT', '/api/v1/quality-profiles/web')[0]?.json()).toMatchObject({
    format_scores: { all: 5, spoken: 7 },
  })
})

test('wanted and the calendar ask about every kind where the one asked for is off', async () => {
  const requests = stubHost({
    '/api/v1/calendar': { end: '1994-01-14', entries: [], start: '1994-01-01' },
    '/api/v1/media-kinds': mediaKindsWithoutAudiobooks,
    '/api/v1/search-operations': [],
    '/api/v1/wanted-titles': titles,
  })
  const wanted = renderApp(
    <WantedPage
      onSearch={vi.fn()}
      search={{ cutoffUnmet: false, kind: 'audiobook', missingOnly: false, page: 1 }}
    />,
  )
  await waitFor(() => expect(searches(requests, '/api/v1/wanted-titles').at(-1)).toBeNull())
  wanted.unmount()

  renderApp(
    <CalendarPage
      firstDay={7}
      onSearch={vi.fn()}
      search={{
        anchor: '1994-01-01',
        days: 14,
        kind: 'audiobook',
        monitored: undefined,
        view: 'agenda',
      }}
    />,
  )
  await waitFor(() => expect(searches(requests, '/api/v1/calendar').at(-1)).toBeNull())
})

const plugin = (pluginId: string, displayName: string, capabilities: readonly string[]) => ({
  ...indexer,
  capabilities,
  display_name: displayName,
  kind: 'metadata-provider',
  plugin_id: pluginId,
})

const sources = [
  plugin('films', 'Films', ['probe', 'search', 'movie']),
  plugin('books', 'Books', ['probe', 'search', 'audiobook']),
  plugin('both', 'Both', ['probe', 'search', 'movie', 'audiobook']),
  plugin('other', 'Other', ['probe', 'search']),
]

async function offeredSources(kinds: unknown) {
  stubHost({
    '/api/v1/media-kinds': kinds,
    '/api/v1/metadata-providers': [],
    '/api/v1/plugins': sources,
  })
  renderApp(<ProvidersPage kind="metadata-provider" />)
  await userEvent.click(await screen.findByRole('button', { name: /^Add/ }))
  const picker = await within(await screen.findByRole('dialog')).findByRole('list')
  return within(picker)
    .getAllByRole('button')
    .map((button) => button.textContent)
}

test('a source for kinds that are all off is not offered', async () => {
  expect(await offeredSources(mediaKindsWithoutAudiobooks)).toEqual(['Films', 'Both', 'Other'])
})

test('a source for a kind that is on is offered', async () => {
  expect(await offeredSources(mediaKinds)).toEqual(['Films', 'Books', 'Both', 'Other'])
})

test('every source is offered, and stays so, where the kinds cannot be read', async () => {
  expect(await offeredSources(() => Response.json({}, { status: 500 }))).toEqual([
    'Films',
    'Books',
    'Both',
    'Other',
  ])
})

test('a new source of the only plugin opens its form where the kinds cannot be read', async () => {
  const requests = stubHost({
    '/api/v1/media-kinds': () => Response.json({}, { status: 500 }),
    '/api/v1/metadata-providers': [],
    '/api/v1/plugins': [sources[1]],
  })
  renderApp(<ProvidersPage kind="metadata-provider" />)

  await userEvent.click(await screen.findByRole('button', { name: /^Add/ }))
  expect(await within(await screen.findByRole('dialog')).findByLabelText('URL')).toBeVisible()
  // Asked a few times as readers mount, not over and over.
  expect(sent(requests, 'GET', '/api/v1/media-kinds').length).toBeLessThan(5)
})

test('a configured source of a kind that is off stays listed and editable', async () => {
  stubHost({
    '/api/v1/media-kinds': mediaKindsWithoutAudiobooks,
    '/api/v1/metadata-providers': [{ ...instance, name: 'Shelf', plugin_id: 'books' }],
    '/api/v1/plugins': sources,
  })
  renderApp(<ProvidersPage kind="metadata-provider" />)

  await userEvent.click(await screen.findByRole('button', { name: 'Edit Shelf' }))
  const dialog = within(await screen.findByRole('dialog'))
  expect(await dialog.findByLabelText('URL')).toHaveValue('https://nzb.example')
})
