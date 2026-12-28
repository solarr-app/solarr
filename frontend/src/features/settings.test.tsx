import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  useLocation,
} from '@tanstack/react-router'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { rootFolderUrl } from '../api/mutations'
import { sessionKey, type Role } from '../api/queries'
import { renderApp, sessionFor } from '../test/render'
import { mediaKinds } from '../test/media-kinds'
import { ProfilesPage } from './profiles-page'
import { Route as SettingsRoute } from '../routes/settings'
import { I18nProvider } from '../i18n/i18n-context'
import {
  PageTitleProvider,
  useDocumentTitle,
  usePageTitleInPage,
  usePageTitleOverride,
} from '../shell/page-title'
import { NotFoundPage } from './not-found-page'
import { RootFoldersPage } from './root-folders-page'
import { SettingsPage } from './settings-page'
import { settingsGroups, visibleSettingsGroups, type SettingsGroup } from './settings-sections'
import { Route as IndexersRoute } from '../routes/settings.indexers.lazy'
import { Route as MediaManagementRoute } from '../routes/settings.media-management.lazy'

/**
 * Route-level coverage of the Phase 3.4 configuration surfaces this file owns:
 * the settings landing page, root folders and quality profiles.
 *
 * Each test drives a real write and asserts the exact body sent to the host, so
 * a page that renders a form but sends the wrong document fails here rather
 * than the first time somebody configures a host with it. Every rendered state
 * is checked for serious or critical accessibility violations.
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

const definitions = [
  {
    domain: 'video',
    id: 'webdl-720p',
    modifier: 'none',
    name: 'WEBDL-720p',
    resolutions: [720],
    source: 'webdl',
  },
  {
    domain: 'video',
    id: 'webdl-1080p',
    modifier: 'none',
    name: 'WEBDL-1080p',
    resolutions: [1080],
    source: 'webdl',
  },
  {
    domain: 'video',
    id: 'webrip-1080p',
    modifier: 'none',
    name: 'WEBRip-1080p',
    resolutions: [1080],
    source: 'webrip',
  },
  {
    domain: 'video',
    id: 'hdtv-720p',
    modifier: 'none',
    name: 'HDTV-720p',
    resolutions: [720],
    source: 'tv',
  },
]

const profile = {
  cutoff: 'webdl-1080p',
  cutoff_format_score: 0,
  domain: 'video',
  format_scores: { hevc: 120 },
  groups: [['webdl-720p'], ['webdl-1080p']],
  id: 1,
  key: 'web',
  language: null,
  min_format_score: 0,
  min_upgrade_format_score: 1,
  name: 'Web',
  upgrade_allowed: true,
}

const hevc = {
  enabled: true,
  id: 1,
  include_when_renaming: false,
  key: 'hevc',
  media_kinds: ['movie', 'tv'],
  name: 'HEVC',
  specifications: [
    {
      kind: 'release-title',
      label: 'x265',
      negate: false,
      parameters: { pattern: 'x265' },
      required: false,
    },
  ],
}

afterEach(() => {
  vi.unstubAllGlobals()
})

function SettingsLocation() {
  const pathname = useLocation({ select: (location) => location.pathname })
  return <output data-testid="settings-route">{pathname}</output>
}

function renderSettingsJourney(role: Role = 'admin', initialPath = '/settings') {
  const component = SettingsRoute.options.component
  if (component === undefined) throw new Error('settings route has no component')
  const root = createRootRoute({ component: Outlet })
  const section = createRoute({
    component,
    getParentRoute: () => root,
    path: '/settings',
  })
  const index = createRoute({ component: SettingsPage, getParentRoute: () => section, path: '/' })
  const children = settingsGroups
    .flatMap((group) => group.sections)
    .map((one) =>
      createRoute({
        component: SettingsLocation,
        getParentRoute: () => section,
        path: one.to.replace('/settings/', ''),
        staticData: { titleKey: one.titleKey },
      }),
    )
  const router = createRouter({
    history: createMemoryHistory({ initialEntries: [initialPath] }),
    routeTree: root.addChildren([section.addChildren([index, ...children])]),
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  queryClient.setQueryData(sessionKey, sessionFor(role))
  return render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

/** A host with everything the setup checklist asks for, or with nothing yet. */
function stubSetup(complete: boolean) {
  const instance = {
    config_schema_version: 1,
    configuration: {},
    enabled: true,
    id: 1,
    key: 'one',
    message: 'adapter available',
    name: 'One',
    plugin_id: 'one',
    provenance: null,
    status: 'available',
  }
  const enabled = complete ? [instance] : []
  return stubHost({
    '/api/v1/download-clients': json(enabled),
    '/api/v1/indexers': json(enabled),
    '/api/v1/metadata-providers': json(enabled),
    '/api/v1/quality-profiles': json(complete ? [profile] : []),
    '/api/v1/root-folders': json(complete ? [{ id: 1, name: null, path: '/library' }] : []),
  })
}

test('root folders are listed, added and forgotten from the UI', async () => {
  const folders = [
    { id: 1, name: 'Films', path: '/library/films' },
    { id: 2, name: null, path: '/library/shows' },
  ]
  const { requests } = stubHost({
    '/api/v1/root-folders': (request) =>
      request.method === 'POST'
        ? Response.json({ id: 3, name: 'Kids', path: '/library/kids' }, { status: 201 })
        : Response.json(folders),
    '/api/v1/root-folders//library/shows': json({ key: '/library/shows', removed: true }),
  })
  const { container } = renderApp(<RootFoldersPage />, {
    initialPath: '/settings/media-management',
  })

  // A named folder shows its name with the path beside it; an unnamed one is
  // its path alone.
  const named = (await screen.findByText('/library/films')).closest('td')
  expect(named?.textContent).toBe('Films/library/films')
  expect(within(named as HTMLElement).getByText('Films')).toBeInTheDocument()
  expect(screen.getByText('/library/shows').closest('td')?.textContent).toBe('/library/shows')
  await expectNoAccessibilityViolations(container)

  // The path is asked for first; the name is optional.
  expect(screen.getAllByRole('textbox')).toHaveLength(2)
  const path = screen.getByRole('textbox', { name: 'Path' })
  const name = screen.getByRole('textbox', { name: 'Name' })
  expect(path.compareDocumentPosition(name) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(name).not.toBeRequired()
  await userEvent.type(path, '/library/kids')
  await userEvent.type(name, ' Kids ')
  await userEvent.click(screen.getByRole('button', { name: 'Add' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/root-folders')).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'POST', '/api/v1/root-folders')[0])).toEqual({
    name: 'Kids',
    path: '/library/kids',
  })
  expect(await screen.findByText('/library/kids is now a root folder.')).toBeInTheDocument()
  // Add is disabled again by the cleared path; focus starts the next folder.
  expect(path).toHaveFocus()

  // Forgetting sits in the row's overflow, asks first, and says the files stay.
  await userEvent.click(screen.getByRole('button', { name: 'More actions for /library/shows' }))
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Forget' }))
  expect(
    screen.getByText('Forget /library/shows? The files stay where they are.'),
  ).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Forget it' }))

  // The path travels encoded as one segment, which is how the host addresses it.
  await waitFor(() =>
    expect(sent(requests, 'DELETE', '/api/v1/root-folders//library/shows')).toHaveLength(1),
  )
  expect(await screen.findByText('/library/shows is no longer a root folder.')).toBeInTheDocument()
})

test('forgetting a root folder keeps focus on the list, then on Path', async () => {
  // The ⋮ that forgot a folder goes with its row.
  let folders = [
    { id: 1, name: 'Films', path: '/library/films' },
    { id: 2, name: null, path: '/library/shows' },
  ]
  const forget = (path: string) => () => {
    folders = folders.filter((folder) => folder.path !== path)
    return Response.json({ key: path, removed: true })
  }
  stubHost({
    '/api/v1/root-folders': () => Response.json(folders),
    '/api/v1/root-folders//library/films': forget('/library/films'),
    '/api/v1/root-folders//library/shows': forget('/library/shows'),
  })
  const user = userEvent.setup()
  renderApp(<RootFoldersPage />, { initialPath: '/settings/media-management' })

  await user.click(
    await screen.findByRole('button', { name: 'More actions for Films — /library/films' }),
  )
  await user.click(await screen.findByRole('menuitem', { name: 'Forget' }))
  await user.click(screen.getByRole('button', { name: 'Forget it' }))
  await waitFor(() => expect(screen.queryByText('/library/films')).toBeNull())
  // The next row's everyday action holds focus, not the page body.
  await waitFor(() =>
    expect(screen.getByRole('button', { name: 'Rename /library/shows' })).toHaveFocus(),
  )

  await user.click(screen.getByRole('button', { name: 'More actions for /library/shows' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Forget' }))
  await user.click(screen.getByRole('button', { name: 'Forget it' }))
  expect(await screen.findByText('No root folder yet')).toBeInTheDocument()
  // With no row left, the next folder starts at Path.
  await waitFor(() => expect(screen.getByRole('textbox', { name: 'Path' })).toHaveFocus())
})

test('adding a folder already on the list is said in the page’s words', async () => {
  stubHost({
    '/api/v1/root-folders': (request) =>
      request.method === 'POST'
        ? Response.json({ detail: "root folder already exists: '/library/films'" }, { status: 409 })
        : Response.json([{ id: 1, name: null, path: '/library/films' }]),
  })
  renderApp(<RootFoldersPage />, { initialPath: '/settings/media-management' })

  await userEvent.type(await screen.findByRole('textbox', { name: 'Path' }), '/library/films')
  await userEvent.click(screen.getByRole('button', { name: 'Add' }))

  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent('That folder is already a root folder.')
  expect(alert).not.toHaveTextContent('already exists')
})

test('a root folder is renamed from its row without touching its path', async () => {
  const { requests } = stubHost({
    '/api/v1/root-folders': json([{ id: 1, name: 'Films', path: '/library/films' }]),
    '/api/v1/root-folders//library/films': async (request) => {
      const { name } = (await request.clone().json()) as { name: string | null }
      return Response.json({ id: 1, name, path: '/library/films' })
    },
  })
  const { container } = renderApp(<RootFoldersPage />, {
    initialPath: '/settings/media-management',
  })

  await userEvent.click(
    await screen.findByRole('button', { name: 'Rename Films — /library/films' }),
  )
  let dialog = await screen.findByRole('dialog', { name: 'Rename Films — /library/films' })
  const path = within(dialog).getByRole('textbox', { name: 'Path' })
  expect(path).toHaveValue('/library/films')
  expect(path).toHaveAttribute('readonly')
  const name = within(dialog).getByRole('textbox', { name: 'Name' })
  expect(name).toHaveValue('Films')
  await expectNoAccessibilityViolations(container)
  await userEvent.clear(name)
  await userEvent.type(name, 'Movies')
  await userEvent.click(within(dialog).getByRole('button', { name: 'Save name' }))

  await waitFor(() =>
    expect(sent(requests, 'PUT', '/api/v1/root-folders//library/films')).toHaveLength(1),
  )
  expect(await bodyOf(sent(requests, 'PUT', '/api/v1/root-folders//library/films')[0])).toEqual({
    name: 'Movies',
  })
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

  // Clearing the name sends null: the folder goes back to its path alone.
  await userEvent.click(screen.getByRole('button', { name: 'Rename Films — /library/films' }))
  dialog = await screen.findByRole('dialog', { name: 'Rename Films — /library/films' })
  await userEvent.clear(within(dialog).getByRole('textbox', { name: 'Name' }))
  await userEvent.click(within(dialog).getByRole('button', { name: 'Save name' }))
  await waitFor(() =>
    expect(sent(requests, 'PUT', '/api/v1/root-folders//library/films')).toHaveLength(2),
  )
  expect(await bodyOf(sent(requests, 'PUT', '/api/v1/root-folders//library/films')[1])).toEqual({
    name: null,
  })
})

test('a root folder is addressed with its separators raw and each name encoded', () => {
  // An encoded `%2F` is refused by Apache in front of a shared-hosting deployment.
  expect(rootFolderUrl('/media/My Shows #1')).toBe('/api/v1/root-folders//media/My%20Shows%20%231')
})

test('a root folder the host refuses reports the host’s own words', async () => {
  stubHost({
    '/api/v1/root-folders': (request) =>
      request.method === 'POST'
        ? Response.json({ detail: '/nowhere is not a directory' }, { status: 422 })
        : Response.json([]),
  })
  const { container } = renderApp(<RootFoldersPage />, {
    initialPath: '/settings/media-management',
  })

  expect(await screen.findByText('No root folder yet')).toBeInTheDocument()
  await userEvent.type(screen.getByRole('textbox', { name: 'Path' }), '/nowhere')
  await userEvent.click(screen.getByRole('button', { name: 'Add' }))

  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent('/nowhere is not a directory')
  await expectNoAccessibilityViolations(container)
})

test('quality profiles are read with the definitions that name them', async () => {
  stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': json([profile]),
  })
  const { container } = renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  // The profile reads as what it accepts, best first, with the quality
  // upgrading stops at marked on its chip and said in words below.
  const accepted = await screen.findByRole('list', { name: 'Qualities Web accepts, best first' })
  expect(
    within(accepted)
      .getAllByRole('listitem')
      .map((item) => item.textContent),
  ).toEqual(['WEBDL-1080p(upgrades stop here)', 'WEBDL-720p'])
  expect(screen.getByText('Upgrades until WEBDL-1080p')).toBeInTheDocument()
  expect(screen.getByText('1 custom format scored')).toBeInTheDocument()
  // The host's key is its own handle and is not shown.
  expect(screen.queryByText('web')).not.toBeInTheDocument()
  // The fixed vocabulary is readable beside the profiles that use it.
  await userEvent.click(
    screen.getByRole('button', {
      name: /Qualities this host knows The fixed vocabulary profiles are built from/,
    }),
  )
  expect(screen.getByRole('table', { name: 'Quality definitions' })).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('a profile is created with the qualities, cutoff and format scores chosen', async () => {
  const { requests } = stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': (request) =>
      request.method === 'POST'
        ? Response.json({ ...profile, key: 'anime', name: 'Anime' }, { status: 201 })
        : Response.json([]),
  })
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'Add a profile' }))
  // A name is all that is asked for: the host derives the key from it.
  expect(screen.queryByRole('textbox', { name: /Key/ })).not.toBeInTheDocument()
  await userEvent.type(screen.getByRole('textbox', { name: 'Name' }), 'Anime')

  // Nothing is accepted yet, so the qualities to tick are already open.
  await userEvent.click(screen.getByRole('checkbox', { name: 'WEBDL-1080p' }))
  // A score field is a number input, so it is a spinbutton rather than a textbox.
  const score = screen.getByRole('spinbutton', { name: 'HEVC' })
  await userEvent.clear(score)
  await userEvent.type(score, '50')

  // Upgrades are on, so where they stop is a decision this editor makes the
  // person state rather than inherit from whatever happens to be selected.
  await userEvent.click(screen.getByRole('button', { name: /Upgrade until/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'Nothing — keep upgrading' }))

  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/quality-profiles')).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'POST', '/api/v1/quality-profiles')[0])).toEqual({
    cutoff: null,
    cutoff_format_score: 0,
    domain: 'video',
    format_scores: { hevc: 50 },
    groups: [['webdl-1080p']],
    key: null,
    language: null,
    min_format_score: 0,
    min_upgrade_format_score: 1,
    name: 'Anime',
    upgrade_allowed: true,
  })
})

test('a host with no profile saves one from a ready-made starting point', async () => {
  const { requests } = stubHost({
    '/api/v1/custom-formats': json([]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': (request) =>
      request.method === 'POST'
        ? Response.json({ ...profile, key: 'hd-1080p', name: 'HD-1080p' }, { status: 201 })
        : Response.json([]),
  })
  const { container } = renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  expect(await screen.findByText('No quality profile yet')).toBeInTheDocument()
  // This host knows no 2160p quality, so nothing offers it.
  expect(screen.queryByRole('button', { name: 'Ultra-HD' })).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'HD-720p/1080p' }))
  const dialog = await screen.findByRole('dialog', { name: 'New profile' })
  expect(within(dialog).getByRole('textbox', { name: 'Name' })).toHaveValue('HD-720p/1080p')
  expect(within(dialog).getByRole('button', { name: 'HD-720p/1080p' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  await expectNoAccessibilityViolations(container)

  // Choosing again, the same one or another, replaces what the form holds.
  await userEvent.type(within(dialog).getByRole('textbox', { name: 'Name' }), ' mine')
  await userEvent.click(within(dialog).getByRole('button', { name: 'HD-720p/1080p' }))
  expect(within(dialog).getByRole('textbox', { name: 'Name' })).toHaveValue('HD-720p/1080p')
  await userEvent.click(within(dialog).getByRole('button', { name: 'HD-1080p' }))
  expect(within(dialog).getByRole('textbox', { name: 'Name' })).toHaveValue('HD-1080p')
  await userEvent.click(within(dialog).getByRole('button', { name: 'Save profile' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/quality-profiles')).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'POST', '/api/v1/quality-profiles')[0])).toMatchObject({
    cutoff: 'webdl-1080p',
    groups: [['webdl-1080p', 'webrip-1080p']],
    key: null,
    name: 'HD-1080p',
    upgrade_allowed: false,
  })
})

test('editing a profile keeps its key and preserves the groups it arrived with', async () => {
  const { requests } = stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': json([profile]),
    '/api/v1/quality-profiles/web': json({ ...profile, name: 'Web 1080p' }),
  })
  const { container } = renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'Edit Web' }))
  // The stored identity is not offered at all: a rename keeps the key.
  expect(screen.queryByRole('textbox', { name: /Key/ })).not.toBeInTheDocument()
  await expectNoAccessibilityViolations(container)

  await userEvent.clear(screen.getByRole('textbox', { name: 'Name' }))
  await userEvent.type(screen.getByRole('textbox', { name: 'Name' }), 'Web 1080p')
  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))

  await waitFor(() => expect(sent(requests, 'PUT', '/api/v1/quality-profiles/web')).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'PUT', '/api/v1/quality-profiles/web')[0])).toEqual({
    cutoff: 'webdl-1080p',
    cutoff_format_score: 0,
    domain: 'video',
    format_scores: { hevc: 120 },
    groups: [['webdl-720p'], ['webdl-1080p']],
    key: 'web',
    language: null,
    min_format_score: 0,
    min_upgrade_format_score: 1,
    name: 'Web 1080p',
    upgrade_allowed: true,
  })
})

test('a profile in use cannot be removed, and the host says why', async () => {
  stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': json([profile]),
    '/api/v1/quality-profiles/web': json(
      { detail: "quality profile 'web' is assigned to movie/blade-runner" },
      409,
    ),
  })
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'More actions for Web' }))
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Remove' }))
  await userEvent.click(await screen.findByRole('button', { name: 'Remove it' }))

  expect(await screen.findByRole('alert')).toHaveTextContent(
    "quality profile 'web' is assigned to movie/blade-runner",
  )
})

test('a profile cannot silently commit to the cutoff it happens to be showing', async () => {
  const { requests } = stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': json([]),
  })
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'Add a profile' }))
  await userEvent.type(screen.getByRole('textbox', { name: 'Name' }), 'Anime')
  await userEvent.click(screen.getByRole('checkbox', { name: 'WEBDL-720p' }))

  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))

  // The live run found this trap the other way round: the cutoff rendered
  // preselected as the worst quality present, so ticking upgrades and saving
  // committed the profile to cutting off at SDTV without anyone choosing it.
  expect(await screen.findByRole('alert')).toHaveTextContent('Choose where upgrading stops')
  expect(sent(requests, 'POST', '/api/v1/quality-profiles')).toHaveLength(0)
})

test('the landing page groups every section in setup order, and carries no section nav', async () => {
  // Sixteen equal cards in no order became four groups, ordered the
  // way a host is set up; the cards are the navigation here.
  stubSetup(true)
  const { container } = renderSettingsJourney()

  const groups = [
    [
      'Essentials',
      [
        '/settings/media-management',
        '/settings/metadata-sources',
        '/settings/indexers',
        '/settings/download-clients',
      ],
    ],
    ['Quality', ['/settings/profiles', '/settings/formats', '/settings/quality-sizes']],
    ['Integrations', ['/settings/connect', '/settings/media-servers']],
    ['Host', ['/settings/tags', '/settings/general', '/settings/users']],
  ] as const
  expect(await screen.findByRole('region', { name: 'Essentials' })).toBeInTheDocument()
  expect(
    screen.getAllByRole('heading', { level: 2 }).map((heading) => heading.textContent),
  ).toEqual(groups.map(([name]) => name))
  for (const [name, hrefs] of groups) {
    const region = screen.getByRole('region', { name })
    expect(
      within(region)
        .getAllByRole('link')
        .map((link) => link.getAttribute('href')),
    ).toEqual(hrefs)
  }
  // Each card says what its section is for, the stalled policy included (R05).
  expect(screen.getByRole('link', { name: /^Download clients .*stalls\.$/u })).toBeInTheDocument()
  // Each plugin kind is its own section; no catch-all "Providers".
  expect(screen.queryByRole('link', { name: /^Providers /u })).not.toBeInTheDocument()
  expect(
    screen.queryByRole('navigation', { name: 'Configuration sections' }),
  ).not.toBeInTheDocument()

  await userEvent.click(screen.getByRole('link', { name: /^Quality profiles /u }))
  expect(await screen.findByTestId('settings-route')).toHaveTextContent('/settings/profiles')
  expect(screen.getByRole('navigation', { name: 'Configuration sections' })).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('a fresh host’s settings landing page leads with what setup still needs', async () => {
  // A first-run administrator comes here, not to the library.
  stubSetup(false)
  renderSettingsJourney()

  const checklist = await screen.findByTestId('setup-checklist')
  expect(screen.getAllByRole('heading', { level: 2 })[0]).toHaveTextContent('Finish setting up')
  expect(
    within(checklist).getByRole('link', { name: 'A root folder to file titles in' }),
  ).toHaveAttribute('href', '/settings/media-management')
  expect(
    within(checklist)
      .getAllByRole('link')
      .map((link) => link.getAttribute('href')),
  ).toEqual([
    '/settings/media-management',
    '/settings/profiles',
    '/settings/metadata-sources',
    '/settings/indexers',
    '/settings/download-clients',
  ])
})

test('a finished host’s settings landing page has no setup checklist', async () => {
  const { requests } = stubSetup(true)
  renderSettingsJourney()

  expect(await screen.findByRole('region', { name: 'Essentials' })).toBeInTheDocument()
  // Every read answered, and the answer was "finished".
  await waitFor(() => expect(requests).toHaveLength(5))
  await waitFor(() => expect(screen.queryByTestId('setup-checklist')).not.toBeInTheDocument())
  expect(screen.queryByRole('region', { name: 'Finish setting up' })).not.toBeInTheDocument()
})

test('without the sidebar’s list, a section page carries its own group’s row', async () => {
  // Folded to icons or below the shell breakpoint the sidebar cannot list
  // Settings' groups (no provider here says it can), so the row leads with
  // the way back to the index.
  stubSetup(true)
  const { container } = renderSettingsJourney('admin', '/settings/profiles')

  const nav = await screen.findByRole('navigation', { name: 'Configuration sections' })
  expect(
    within(nav)
      .getAllByRole('link')
      .map((link) => [link.textContent, link.getAttribute('href')]),
  ).toEqual([
    ['All settings', '/settings'],
    ['Quality profiles', '/settings/profiles'],
    ['Custom formats', '/settings/formats'],
    ['Quality sizes', '/settings/quality-sizes'],
  ])
  expect(within(nav).getByRole('link', { name: 'Quality profiles' })).toHaveAttribute(
    'aria-current',
    'page',
  )
  // The group is named by the heading, never as a label among the links.
  expect(within(nav).queryByText('Quality')).not.toBeInTheDocument()

  await userEvent.click(within(nav).getByRole('link', { name: 'Custom formats' }))
  expect(await screen.findByTestId('settings-route')).toHaveTextContent('/settings/formats')
  expect(within(nav).getByRole('link', { name: 'Custom formats' })).toHaveAttribute(
    'aria-current',
    'page',
  )
  await expectNoAccessibilityViolations(container)
})

function ShellTitle() {
  const stated = usePageTitleOverride()
  const inPage = usePageTitleInPage()
  const title = stated ?? 'Solarr'
  useDocumentTitle(stated ?? '', 'Solarr')
  return inPage ? null : <h1>{title}</h1>
}

test('a wrong address under settings is still named Not found, in the page and the tab', async () => {
  // The settings layout must never write the page title itself: a parent's
  // effect runs after its child's, and would wipe the not-found page's name.
  const component = SettingsRoute.options.component
  if (component === undefined) throw new Error('settings route has no component')
  const root = createRootRoute({
    component: () => (
      <I18nProvider locale="en">
        <PageTitleProvider>
          <ShellTitle />
          <Outlet />
        </PageTitleProvider>
      </I18nProvider>
    ),
  })
  const section = createRoute({ component, getParentRoute: () => root, path: '/settings' })
  const router = createRouter({
    defaultNotFoundComponent: NotFoundPage,
    history: createMemoryHistory({ initialEntries: ['/settings/nope'] }),
    // A section with pages, as the real one is, so the miss lands inside it.
    routeTree: root.addChildren([
      section.addChildren([
        createRoute({ component: SettingsLocation, getParentRoute: () => section, path: 'tags' }),
      ]),
    ]),
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  queryClient.setQueryData(sessionKey, sessionFor('admin'))
  render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )

  await waitFor(() =>
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Not found'),
  )
  expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
  await waitFor(() => expect(document.title).toMatch(/^Not found/u))
})

test('a role without settings.manage reads configuration, is told why, and never sees Users', async () => {
  stubSetup(true)
  renderSettingsJourney('editor')

  expect(await screen.findByRole('link', { name: /^Media management /u })).toBeInTheDocument()
  expect(
    screen.getByText('Your role can read these settings but not change them.'),
  ).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: /^Users /u })).not.toBeInTheDocument()
  // The API key is an administrator's: General is not offered either.
  expect(screen.queryByRole('link', { name: /^General /u })).not.toBeInTheDocument()
  // Tags is still theirs to read, so the Host group stays with only it.
  const host = screen.getByRole('region', { name: 'Host' })
  expect(
    within(host)
      .getAllByRole('link')
      .map((link) => link.getAttribute('href')),
  ).toEqual(['/settings/tags'])

  await userEvent.click(screen.getByRole('link', { name: /^Tags /u }))
  const nav = await screen.findByRole('navigation', { name: 'Configuration sections' })
  // A group of one section needs no row of siblings, only the way back.
  expect(
    within(nav)
      .getAllByRole('link')
      .map((link) => link.textContent),
  ).toEqual(['All settings'])
})

test('a group none of whose sections a role may open is not offered at all', () => {
  const groups = [
    {
      descriptionKey: 'settings.group.host.description',
      id: 'admin-only',
      sections: [
        {
          descriptionKey: 'settings.section.users.description',
          id: 'users',
          permission: 'users.manage',
          titleKey: 'settings.section.users',
          to: '/settings/users',
        },
      ],
      titleKey: 'settings.group.host',
    },
    {
      descriptionKey: 'settings.group.quality.description',
      id: 'open',
      sections: [
        {
          descriptionKey: 'settings.section.tags.description',
          id: 'tags',
          titleKey: 'settings.section.tags',
          to: '/settings/tags',
        },
      ],
      titleKey: 'settings.group.quality',
    },
  ] satisfies readonly SettingsGroup[]

  expect(visibleSettingsGroups(groups, ['library.read']).map((group) => group.id)).toEqual(['open'])
  expect(
    visibleSettingsGroups(groups, ['library.read', 'users.manage']).map((group) => group.id),
  ).toEqual(['admin-only', 'open'])
})

test.each([
  ['media management', MediaManagementRoute, ['Root folders', 'Media naming']],
  ['indexers', IndexersRoute, ['Automatic search']],
])('%s draws each of its panels under a visible heading', async (_, route, headings) => {
  stubHost({})
  const Page = route.options.component
  if (Page === undefined) throw new Error('the route lost its page')
  renderApp(<Page />)

  // A page that merged sections names each part, since its h1 is the page's.
  for (const name of headings)
    expect(await screen.findByRole('heading', { level: 2, name })).not.toHaveClass('sr-only')
})

test('a viewer reads root folders without the add form or removal', async () => {
  stubHost({ '/api/v1/root-folders': json([{ id: 1, name: null, path: '/library/films' }]) })
  renderApp(<RootFoldersPage />, {
    initialPath: '/settings/media-management',
    session: sessionFor('viewer'),
  })

  expect(await screen.findByText('/library/films')).toBeInTheDocument()
  expect(screen.queryByRole('textbox', { name: 'Name' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Add' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Forget/ })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Rename|More actions/ })).not.toBeInTheDocument()
  expect(screen.queryByRole('columnheader', { name: 'Actions' })).not.toBeInTheDocument()
})

test('removing the last root folder preserves the removal confirmation beside the empty state', async () => {
  let reads = 0
  stubHost({
    '/api/v1/root-folders': () => {
      reads += 1
      return Response.json(reads === 1 ? [{ id: 1, name: null, path: '/library/films' }] : [])
    },
    '/api/v1/root-folders//library/films': (request) =>
      request.method === 'DELETE'
        ? new Response(null, { status: 204 })
        : Response.json({ id: 1, name: null, path: '/library/films' }),
  })
  renderApp(<RootFoldersPage />, { initialPath: '/settings/media-management' })

  await userEvent.click(
    await screen.findByRole('button', { name: 'More actions for /library/films' }),
  )
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Forget' }))
  await userEvent.click(
    within(await screen.findByRole('dialog')).getByRole('button', { name: 'Forget it' }),
  )

  expect(await screen.findByText('No root folder yet')).toBeInTheDocument()
  expect(screen.getByText('/library/films is no longer a root folder.')).toBeInTheDocument()
})

test('a stored cutoff survives a save while upgrades are off', async () => {
  // The importers routinely pair a real cutoff with upgrades off, so this is
  // the ordinary imported profile rather than an edge. The editor used to open
  // it with no cutoff selected and send `cutoff: null` on a save that changed
  // nothing else, and core reads a null cutoff as the best allowed quality --
  // so pressing Save silently rewrote what the compat API answers.
  const archive = {
    ...profile,
    cutoff: 'webdl-720p',
    key: 'archive',
    name: 'Archive',
    upgrade_allowed: false,
  }
  const { requests } = stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': json([archive]),
    '/api/v1/quality-profiles/archive': json(archive),
  })
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'Edit Archive' }))
  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))

  await waitFor(() =>
    expect(sent(requests, 'PUT', '/api/v1/quality-profiles/archive')).toHaveLength(1),
  )
  expect(await bodyOf(sent(requests, 'PUT', '/api/v1/quality-profiles/archive')[0])).toEqual({
    cutoff: 'webdl-720p',
    cutoff_format_score: 0,
    domain: 'video',
    format_scores: { hevc: 120 },
    groups: [['webdl-720p'], ['webdl-1080p']],
    key: 'archive',
    language: null,
    min_format_score: 0,
    min_upgrade_format_score: 1,
    name: 'Archive',
    upgrade_allowed: false,
  })
})

test('enabling upgrades over an inherited cutoff will not save until one is chosen', async () => {
  // The defect the audit filed, in the shape it filed it: a stored profile
  // with upgrades off carries whatever cutoff it was saved with -- for an
  // imported profile, routinely the worst quality it accepts. With upgrades
  // off nothing stops there, so nobody chose it as a stopping point. Ticking
  // "Allow upgrades" makes it one, and saving on that inheritance commits the
  // profile to never improving past the worst quality it has.
  const archive = {
    ...profile,
    cutoff: 'webdl-720p',
    key: 'archive',
    name: 'Archive',
    upgrade_allowed: false,
  }
  const { requests } = stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': json([archive]),
    '/api/v1/quality-profiles/archive': json(archive),
  })
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'Edit Archive' }))
  await userEvent.click(screen.getByRole('checkbox', { name: /Allow upgrades/ }))
  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Choose where upgrading stops')
  expect(sent(requests, 'PUT', '/api/v1/quality-profiles/archive')).toHaveLength(0)

  // And the choice, once made, is the one that is stored.
  await userEvent.click(screen.getByRole('button', { name: /Upgrade until/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'WEBDL-1080p' }))
  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))

  await waitFor(() =>
    expect(sent(requests, 'PUT', '/api/v1/quality-profiles/archive')).toHaveLength(1),
  )
  const body = await bodyOf(sent(requests, 'PUT', '/api/v1/quality-profiles/archive')[0])
  expect(body).toMatchObject({ cutoff: 'webdl-1080p', upgrade_allowed: true })
})

test('thinking better of enabling upgrades leaves the stored cutoff alone', async () => {
  // Requiring a choice must not itself lose one: ticking "Allow upgrades" and
  // unticking it again is a no-op on screen, so it has to be a no-op in the
  // stored profile too. The first version of the requirement sent
  // `cutoff: null` here, which is the same silent rewrite by another route.
  const archive = {
    ...profile,
    cutoff: 'webdl-720p',
    key: 'archive',
    name: 'Archive',
    upgrade_allowed: false,
  }
  const { requests } = stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': json([archive]),
    '/api/v1/quality-profiles/archive': json(archive),
  })
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'Edit Archive' }))
  await userEvent.click(screen.getByRole('checkbox', { name: /Allow upgrades/ }))
  await userEvent.click(screen.getByRole('checkbox', { name: /Allow upgrades/ }))
  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))

  await waitFor(() =>
    expect(sent(requests, 'PUT', '/api/v1/quality-profiles/archive')).toHaveLength(1),
  )
  const body = await bodyOf(sent(requests, 'PUT', '/api/v1/quality-profiles/archive')[0])
  expect(body).toMatchObject({ cutoff: 'webdl-720p', upgrade_allowed: false })
})

/**
 * Quality-profile grouping and reordering (US-007, US-008).
 *
 * §0 of the parity report named grouping the substantive gap: a TRaSH-style
 * profile — WEB 1080p meaning WEBDL and WEBRip together — could be imported
 * and never authored. These tests drive that authoring end to end and assert
 * the document the host receives, because a group that renders correctly and
 * serialises as two separate steps is the failure worth catching.
 *
 * A rank entry has no name, and none of these tests looks for one:
 * `QualityGroup` carries only its definition ids, so an entry is addressed by
 * the qualities in it.
 */

/** A profile whose two 1080p sources already rank together. */
const grouped = {
  ...profile,
  cutoff: 'webdl-1080p',
  groups: [['webdl-720p'], ['webdl-1080p', 'webrip-1080p']],
  key: 'web',
  name: 'Web',
}

/** The text-only DataTransfer contract React Aria reads; jsdom supplies none. */
function transfer() {
  const values = new Map<string, string>()
  const items: Array<{ kind: 'string'; type: string }> & {
    add: (value: string, type: string) => void
  } = Object.assign([], {
    add(value: string, type: string) {
      values.set(type, value)
      items.push({ kind: 'string', type })
    },
  })
  return {
    dropEffect: '',
    effectAllowed: '',
    getData: (type: string) => values.get(type) ?? '',
    items,
    setData: (type: string, value: string) => {
      values.set(type, value)
    },
    get types() {
      return [...values.keys()]
    },
  }
}

/** Choose `item` from the overflow menu named `menu`, as the keyboard route does. */
async function chooseFrom(menu: string, item: string): Promise<void> {
  await userEvent.click(screen.getByRole('button', { name: menu }))
  await userEvent.click(await screen.findByRole('menuitem', { name: item }))
}

/** Drag the entry at `from` onto the entry at `to`, as a pointer would. */
function drag(from: number, to: number): void {
  const source = screen.getByTestId(`profile-quality-${from}`)
  const target = screen.getByTestId(`profile-quality-${to}`)
  const dataTransfer = transfer()
  fireEvent.dragStart(source, { dataTransfer })
  fireEvent.dragOver(target, { dataTransfer })
  fireEvent.drop(target, { dataTransfer })
  fireEvent.dragEnd(source, { dataTransfer })
}

test('a TRaSH-style profile is grouped in the browser and reads back the same', async () => {
  // The whole of §0: WEB 1080p is WEBDL and WEBRip treated as one step. It had
  // to be imported because the editor could only ever append single-member
  // entries, and nothing merged two of them.
  let stored: Record<string, unknown> | null = null
  const { requests } = stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': async (request) => {
      if (request.method !== 'POST') {
        return Response.json(stored === null ? [] : [{ ...stored, id: 2 }])
      }
      stored = (await request.json()) as Record<string, unknown>
      return Response.json({ ...stored, id: 2 }, { status: 201 })
    },
  })
  const { container } = renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'Add a profile' }))
  await userEvent.type(screen.getByRole('textbox', { name: 'Name' }), 'WEB 1080p')

  await userEvent.click(screen.getByRole('checkbox', { name: 'WEBDL-1080p' }))
  await userEvent.click(screen.getByRole('checkbox', { name: 'WEBRip-1080p' }))
  expect(screen.getByTestId('profile-qualities').children).toHaveLength(2)

  // The group is made by saying one entry ranks equally with its neighbour.
  // There is no "Edit Groups" mode to enter: the action sits in the entry's
  // own menu.
  await chooseFrom('Options for WEBRip-1080p', 'Rank equally with WEBDL-1080p')

  const entries = screen.getByTestId('profile-qualities')
  expect(entries.children).toHaveLength(1)
  expect(entries).toHaveTextContent('WEBDL-1080p / WEBRip-1080p')
  await expectNoAccessibilityViolations(container)

  await userEvent.click(screen.getByRole('button', { name: /Upgrade until/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'Nothing — keep upgrading' }))
  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/quality-profiles')).toHaveLength(1))
  // One step, holding both qualities — not two steps that happen to be adjacent.
  expect(stored).toMatchObject({
    groups: [['webdl-1080p', 'webrip-1080p']],
    key: null,
    name: 'WEB 1080p',
  })

  // Read back: the editor closed on save and the list refetched, so reopening
  // it is the reload. The group survives it as one entry.
  await userEvent.click(await screen.findByRole('button', { name: 'Edit WEB 1080p' }))
  const reloaded = screen.getByTestId('profile-qualities')
  expect(reloaded.children).toHaveLength(1)
  expect(reloaded).toHaveTextContent('WEBDL-1080p / WEBRip-1080p')
})

test('a quality joins a group, leaves it again, and never leaves the profile', async () => {
  const { requests } = stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': json([profile]),
    '/api/v1/quality-profiles/web': json(profile),
  })
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'Edit Web' }))
  expect(screen.getByTestId('profile-qualities').children).toHaveLength(2)

  await chooseFrom('Options for WEBDL-720p', 'Rank equally with WEBDL-1080p')
  expect(screen.getByTestId('profile-qualities').children).toHaveLength(1)

  // Splitting one member out is not the same as dropping it: it keeps its
  // place in the profile and stops sharing a rank.
  await chooseFrom('Options for WEBDL-720p in this group', 'Rank on its own')
  expect(screen.getByTestId('profile-qualities').children).toHaveLength(2)

  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))
  await waitFor(() => expect(sent(requests, 'PUT', '/api/v1/quality-profiles/web')).toHaveLength(1))
  const body = await bodyOf(sent(requests, 'PUT', '/api/v1/quality-profiles/web')[0])
  // The merge target kept its rank, so the split member now sits above it —
  // both qualities are still accepted, which is the point.
  expect(body).toMatchObject({ groups: [['webdl-1080p'], ['webdl-720p']] })
})

test('ungrouping ranks every member of a group separately, in place', async () => {
  const { requests } = stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': json([grouped]),
    '/api/v1/quality-profiles/web': json(grouped),
  })
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'Edit Web' }))
  expect(screen.getByTestId('profile-qualities').children).toHaveLength(2)

  await chooseFrom('Options for WEBDL-1080p / WEBRip-1080p', 'Ungroup')

  expect(screen.getByTestId('profile-qualities').children).toHaveLength(3)
  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))
  await waitFor(() => expect(sent(requests, 'PUT', '/api/v1/quality-profiles/web')).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'PUT', '/api/v1/quality-profiles/web')[0])).toMatchObject({
    groups: [['webdl-720p'], ['webdl-1080p'], ['webrip-1080p']],
  })
})

test('grouping and accepting are the same list, with the cutoff never off screen', async () => {
  // Upstream puts grouping behind an "Edit Groups" button that swaps the
  // enabled checkboxes for text inputs and two unlabelled icons, and hides the
  // cutoff when upgrades are off (§5.4.7). Everything here is one mode: there
  // is no control that changes what the other controls are.
  stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': json([grouped]),
  })
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'Edit Web' }))

  // Accepted and not-accepted qualities are the same kind of checkbox, and
  // grouping is in each entry's own menu: all reachable at once.
  expect(screen.getByRole('checkbox', { name: 'WEBDL-720p' })).toBeChecked()
  expect(screen.getByRole('button', { name: /Other qualities/ })).toBeInTheDocument()
  await userEvent.click(
    screen.getByRole('button', { name: 'Options for WEBDL-1080p / WEBRip-1080p' }),
  )
  expect(await screen.findByRole('menuitem', { name: 'Ungroup' })).toBeInTheDocument()
  await userEvent.keyboard('{Escape}')

  // And so is the cutoff, on both sides of the upgrade toggle.
  expect(screen.getByRole('button', { name: /Upgrade until/ })).toBeEnabled()
  await userEvent.click(screen.getByRole('checkbox', { name: /Allow upgrades/ }))
  expect(screen.getByRole('button', { name: /Upgrade until/ })).toBeDisabled()
  expect(screen.getByText(/Upgrades are off, so nothing is cut off/)).toBeInTheDocument()
})

test('ticking or unticking a quality keeps keyboard focus on that quality', async () => {
  // The checkbox pressed moves to the other list, so without this focus fell
  // back to the dialog and a keyboard user lost their place. It follows the
  // quality instead, where Space undoes the change.
  stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': json([profile]),
  })
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })
  await userEvent.click(await screen.findByRole('button', { name: 'Edit Web' }))
  const ranked = screen.getByTestId('profile-qualities')
  const others = screen.getByTestId('profile-qualities-other')
  // Closed, as an edited profile opens: unticking has to open it.
  expect(within(others).queryByRole('checkbox')).toBeNull()

  within(ranked).getByRole('checkbox', { name: 'WEBDL-720p' }).focus()
  await userEvent.keyboard(' ')
  const dropped = within(others).getByRole('checkbox', { name: 'WEBDL-720p' })
  expect(dropped).not.toBeChecked()
  expect(dropped).toHaveFocus()

  await userEvent.keyboard(' ')
  const restored = within(ranked).getByRole('checkbox', { name: 'WEBDL-720p' })
  expect(restored).toBeChecked()
  expect(restored).toHaveFocus()

  within(others).getByRole('checkbox', { name: 'HDTV-720p' }).focus()
  await userEvent.keyboard(' ')
  expect(within(ranked).getByRole('checkbox', { name: 'HDTV-720p' })).toHaveFocus()
})

test('dropping one member of a group keeps focus on that quality', async () => {
  // The member's menu leaves with it, so the menu cannot take focus back.
  stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': json([grouped]),
  })
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })
  await userEvent.click(await screen.findByRole('button', { name: 'Edit Web' }))

  await chooseFrom('Options for WEBRip-1080p in this group', 'Stop accepting')
  const others = screen.getByTestId('profile-qualities-other')
  await waitFor(() =>
    expect(within(others).getByRole('checkbox', { name: 'WEBRip-1080p' })).toHaveFocus(),
  )
})

test('keyboard and drag reordering move whole rank entries and announce where they land', async () => {
  const reorderable = {
    ...grouped,
    groups: [['webdl-720p'], ['webdl-1080p', 'webrip-1080p'], ['hdtv-720p']],
  }
  const { requests } = stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': json([reorderable]),
    '/api/v1/quality-profiles/web': json(reorderable),
  })
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'Edit Web' }))
  expect(screen.getByTestId('profile-qualities').children).toHaveLength(3)
  // Best first: the top of the list is the most preferred entry.
  expect(screen.getByTestId('profile-quality-0')).toHaveTextContent('HDTV-720p')

  // The menu is the accessible path, not a fallback for the drag, and a move
  // nobody can see happen is announced rather than left to be inferred.
  await chooseFrom('Options for WEBDL-1080p / WEBRip-1080p', 'Move up')

  expect(screen.getByTestId('profile-quality-0')).toHaveTextContent('WEBDL-1080p / WEBRip-1080p')
  expect(screen.getByTestId('profile-qualities-announcement')).toHaveTextContent(
    'WEBDL-1080p / WEBRip-1080p moved to position 1 of 3.',
  )

  // A whole group drags as one entry, because a group is one step in the rank.
  drag(0, 2)
  expect(screen.getByTestId('profile-quality-2')).toHaveTextContent('WEBDL-1080p / WEBRip-1080p')
  expect(screen.getByTestId('profile-qualities-announcement')).toHaveTextContent(
    'WEBDL-1080p / WEBRip-1080p moved to position 3 of 3.',
  )
  // The drag did not replace the keyboard route with itself.
  await userEvent.click(
    screen.getByRole('button', { name: 'Options for WEBDL-1080p / WEBRip-1080p' }),
  )
  expect(await screen.findByRole('menuitem', { name: 'Move up' })).not.toHaveAttribute(
    'aria-disabled',
  )
  await userEvent.keyboard('{Escape}')

  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))
  await waitFor(() => expect(sent(requests, 'PUT', '/api/v1/quality-profiles/web')).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'PUT', '/api/v1/quality-profiles/web')[0])).toMatchObject({
    groups: [['webdl-1080p', 'webrip-1080p'], ['webdl-720p'], ['hdtv-720p']],
  })
})

test('dropping the quality the cutoff named makes the cutoff a decision again', async () => {
  // The same rule L9 established, reached by another route: a cutoff naming a
  // quality the profile no longer accepts is not a stopping point anybody
  // chose, so the save refuses until somebody picks one that exists.
  const { requests } = stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': json([profile]),
    '/api/v1/quality-profiles/web': json(profile),
  })
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'Edit Web' }))
  await userEvent.click(screen.getByRole('checkbox', { name: 'WEBDL-1080p' }))

  expect(screen.getByText(/where it stops must be chosen again/)).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Choose where upgrading stops')
  expect(sent(requests, 'PUT', '/api/v1/quality-profiles/web')).toHaveLength(0)

  await userEvent.click(screen.getByRole('button', { name: /Upgrade until/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'WEBDL-720p' }))
  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))

  await waitFor(() => expect(sent(requests, 'PUT', '/api/v1/quality-profiles/web')).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'PUT', '/api/v1/quality-profiles/web')[0])).toMatchObject({
    cutoff: 'webdl-720p',
    groups: [['webdl-720p']],
  })
})

test('a cloned profile is created under a name of its own and leaves the source alone', async () => {
  const { requests } = stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': (request) =>
      request.method === 'POST'
        ? Response.json({ ...grouped, key: 'web-anime', name: 'Web copy' }, { status: 201 })
        : Response.json([grouped]),
  })
  const { container } = renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'More actions for Web' }))
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Clone' }))

  // The copy says whose terms it carries, and carries them: the ranking with
  // its group intact, the cutoff, the scores. What it does not carry is the
  // identity — no key is sent, so this is a create the host names.
  expect(screen.getByText('Copying the terms of Web.')).toBeInTheDocument()
  const name = screen.getByRole('textbox', { name: 'Name' })
  expect(name).toHaveValue('Web copy')
  expect(screen.getByTestId('profile-qualities')).toHaveTextContent('WEBDL-1080p / WEBRip-1080p')
  expect(screen.getByRole('spinbutton', { name: 'HEVC' })).toHaveValue(120)
  await expectNoAccessibilityViolations(container)

  // With the key out of sight the name is what tells profiles apart, so a
  // copy cannot take the name of the profile it came from.
  await userEvent.clear(name)
  await userEvent.type(name, 'WEB')
  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))
  expect(name).toHaveAccessibleDescription('Another profile is already called WEB.')
  // The refusal is heard where it is fixed.
  await waitFor(() => expect(name).toHaveFocus())
  expect(sent(requests, 'POST', '/api/v1/quality-profiles')).toHaveLength(0)

  await userEvent.clear(name)
  await userEvent.type(name, 'Web copy')
  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/quality-profiles')).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'POST', '/api/v1/quality-profiles')[0])).toMatchObject({
    cutoff: 'webdl-1080p',
    format_scores: { hevc: 120 },
    groups: [['webdl-720p'], ['webdl-1080p', 'webrip-1080p']],
    key: null,
    name: 'Web copy',
  })
  // The profile it was copied from was never written to, by any method.
  expect(
    requests.filter((request) => new URL(request.url).pathname.endsWith('/quality-profiles/web')),
  ).toHaveLength(0)
})

test('a newly accepted quality ranks where the host orders it, not where it was ticked', async () => {
  // Appending would rank WEBDL-720p above WEBDL-1080p just because it was
  // ticked last; the host's definition order says it is the lesser quality.
  const { requests } = stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': (request) =>
      request.method === 'POST'
        ? Response.json({ ...profile, key: 'web-2', name: 'Web 2' }, { status: 201 })
        : Response.json([]),
  })
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'Add a profile' }))
  await userEvent.type(screen.getByRole('textbox', { name: 'Name' }), 'Web 2')
  await userEvent.click(screen.getByRole('checkbox', { name: 'WEBDL-1080p' }))
  await userEvent.click(screen.getByRole('checkbox', { name: 'WEBDL-720p' }))

  // Best first on screen.
  expect(screen.getByTestId('profile-quality-0')).toHaveTextContent('WEBDL-1080p')
  expect(screen.getByTestId('profile-quality-1')).toHaveTextContent('WEBDL-720p')
  expect(screen.getByTestId('profile-qualities-announcement')).toHaveTextContent(
    'WEBDL-720p is now accepted.',
  )

  await userEvent.click(screen.getByRole('button', { name: /Upgrade until/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'WEBDL-1080p' }))
  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))
  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/quality-profiles')).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'POST', '/api/v1/quality-profiles')[0])).toMatchObject({
    cutoff: 'webdl-1080p',
    groups: [['webdl-720p'], ['webdl-1080p']],
  })
})

test('turning upgrades back off never restores a cutoff the profile stopped accepting', async () => {
  const archive = {
    ...profile,
    cutoff: 'webdl-720p',
    key: 'archive',
    name: 'Archive',
    upgrade_allowed: false,
  }
  const { requests } = stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': json([archive]),
    '/api/v1/quality-profiles/archive': json(archive),
  })
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'Edit Archive' }))
  await userEvent.click(screen.getByRole('checkbox', { name: 'WEBDL-720p' }))
  await userEvent.click(screen.getByRole('checkbox', { name: /Allow upgrades/ }))
  await userEvent.click(screen.getByRole('checkbox', { name: /Allow upgrades/ }))
  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))

  await waitFor(() =>
    expect(sent(requests, 'PUT', '/api/v1/quality-profiles/archive')).toHaveLength(1),
  )
  expect(await bodyOf(sent(requests, 'PUT', '/api/v1/quality-profiles/archive')[0])).toMatchObject({
    cutoff: null,
    groups: [['webdl-1080p']],
    upgrade_allowed: false,
  })
})

test('deleting a profile keeps focus on the next profile card instead of document.body', async () => {
  const second = { ...profile, key: 'archive', name: 'Archive' }
  let current = [profile, second]
  stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json(definitions),
    '/api/v1/quality-profiles': () => Response.json(current),
    '/api/v1/quality-profiles/web': (request) => {
      if (request.method === 'DELETE') {
        current = [second]
        return new Response(null, { status: 204 })
      }
      return Response.json(profile)
    },
  })
  const user = userEvent.setup()
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await user.click(await screen.findByRole('button', { name: 'More actions for Web' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Remove' }))
  await user.click(await screen.findByRole('button', { name: 'Remove it' }))

  await waitFor(() => expect(screen.queryByTestId('profile-web')).not.toBeInTheDocument())
  await waitFor(() => {
    expect(document.activeElement).not.toBe(document.body)
    expect(screen.getByTestId('profile-archive')).toContainElement(
      document.activeElement as HTMLElement,
    )
  })
})

test('pressing Enter in Root Folders with a blank path sends no POST', async () => {
  const { requests } = stubHost({
    '/api/v1/root-folders': json([]),
  })
  const user = userEvent.setup()
  renderApp(<RootFoldersPage />, { initialPath: '/settings/media-management' })

  const path = await screen.findByRole('textbox', { name: 'Path' })
  await user.click(path)
  await user.type(path, '   {Enter}')

  expect(sent(requests, 'POST', '/api/v1/root-folders')).toHaveLength(0)
})

test('profiles page filters multi-domain definitions and avoids duplicate unknown keys', async () => {
  const multiDomainDefinitions = [
    {
      domain: 'video',
      id: 'unknown',
      modifier: 'none',
      name: 'Unknown',
      resolutions: [360, 480],
      source: 'unknown',
    },
    ...definitions,
    {
      domain: 'audiobook',
      id: 'unknown',
      modifier: 'none',
      name: 'Unknown',
      resolutions: [],
      source: 'unknown',
    },
    {
      domain: 'audiobook',
      id: 'm4b-high',
      modifier: 'none',
      name: 'M4B High (128+ kbps)',
      resolutions: [],
      source: 'unknown',
    },
    {
      domain: 'audiobook',
      id: 'flac',
      modifier: 'none',
      name: 'FLAC Lossless',
      resolutions: [],
      source: 'unknown',
    },
  ]
  const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {})
  try {
    stubHost({
      '/api/v1/custom-formats': json([hevc]),
      '/api/v1/media-kinds': json(mediaKinds),
      '/api/v1/quality-definitions': json(multiDomainDefinitions),
      '/api/v1/quality-profiles': json([profile]),
    })
    const user = userEvent.setup()
    renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

    await screen.findByText('Web')
    await user.click(
      screen.getByRole('button', {
        name: /Qualities this host knows The fixed vocabulary profiles are built from/,
      }),
    )
    const table = screen.getByRole('table', { name: 'Video qualities' })
    expect(within(table).getAllByText('Unknown')).toHaveLength(1)
    expect(within(table).getByText('WEBDL-1080p')).toBeInTheDocument()
    expect(within(table).queryByText('M4B High (128+ kbps)')).not.toBeInTheDocument()
    expect(within(table).queryByText('FLAC Lossless')).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Add a profile' }))
    expect(screen.getAllByRole('checkbox', { name: 'Unknown' })).toHaveLength(1)
    expect(screen.getByRole('checkbox', { name: 'WEBDL-1080p' })).toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: 'M4B High (128+ kbps)' })).not.toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: 'FLAC Lossless' })).not.toBeInTheDocument()

    const duplicateKeyWarnings = consoleError.mock.calls.filter((args) =>
      args.some((arg) => typeof arg === 'string' && arg.includes('same key')),
    )
    expect(duplicateKeyWarnings).toEqual([])
  } finally {
    consoleError.mockRestore()
  }
})

const audioDefinitions = ['unknown', 'mp3-standard', 'mp3-high', 'm4b-standard', 'm4b-high'].map(
  (id) => ({
    domain: 'audiobook',
    id,
    modifier: 'none',
    name: id.toUpperCase(),
    resolutions: [],
    source: 'unknown',
  }),
)

const spoken = {
  ...profile,
  cutoff: 'm4b-high',
  domain: 'audiobook',
  format_scores: {},
  groups: [['m4b-standard'], ['m4b-high']],
  key: 'spoken',
  name: 'Spoken',
}

function stubProfiles(stored: readonly unknown[]) {
  return stubHost({
    '/api/v1/custom-formats': json([hevc]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json([...definitions, ...audioDefinitions]),
    '/api/v1/quality-profiles': (request) =>
      request.method === 'POST' ? Response.json(spoken, { status: 201 }) : Response.json(stored),
    '/api/v1/quality-profiles/spoken': json(spoken),
  })
}

test('a new profile takes the qualities of the type chosen, and starts again on a switch', async () => {
  const { requests } = stubProfiles([])
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'Add a profile' }))
  const dialog = within(await screen.findByRole('dialog', { name: 'New profile' }))
  await userEvent.click(dialog.getByRole('button', { name: 'HD-1080p' }))
  await userEvent.click(dialog.getByRole('button', { name: /Quality type/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'Audiobook' }))

  // Nothing chosen for video carries over, and only audio starting points show.
  expect(dialog.getByRole('textbox', { name: 'Name' })).toHaveValue('')
  expect(dialog.queryByRole('button', { name: 'HD-1080p' })).not.toBeInTheDocument()
  expect(dialog.queryByRole('checkbox', { name: 'WEBDL-1080p' })).not.toBeInTheDocument()
  // A format that judges only video releases has no score to give an audiobook.
  expect(dialog.queryByRole('spinbutton', { name: 'HEVC' })).not.toBeInTheDocument()
  await userEvent.click(dialog.getByRole('button', { name: 'M4B' }))
  await userEvent.click(dialog.getByRole('button', { name: 'Save profile' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/quality-profiles')).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'POST', '/api/v1/quality-profiles')[0])).toMatchObject({
    domain: 'audiobook',
    groups: [['m4b-standard'], ['m4b-high']],
    name: 'M4B',
  })
})

test('a switch of type keeps the typed name and the upgrade choice', async () => {
  stubProfiles([])
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'Add a profile' }))
  const dialog = within(await screen.findByRole('dialog', { name: 'New profile' }))
  await userEvent.type(dialog.getByRole('textbox', { name: 'Name' }), 'Bedtime')
  await userEvent.click(dialog.getByRole('checkbox', { name: /Allow upgrades/ }))
  await userEvent.click(dialog.getByRole('button', { name: /Quality type/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'Audiobook' }))

  expect(dialog.getByRole('textbox', { name: 'Name' })).toHaveValue('Bedtime')
  expect(dialog.getByRole('checkbox', { name: /Allow upgrades/ })).not.toBeChecked()
})

test('a profile keeps its type through an edit and a clone', async () => {
  const { requests } = stubProfiles([spoken])
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: 'Edit Spoken' }))
  expect(screen.queryByRole('button', { name: /Quality type/ })).not.toBeInTheDocument()
  expect(screen.getByRole('dialog')).toHaveTextContent('Quality type: Audiobook')
  await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))

  await userEvent.click(screen.getByRole('button', { name: 'More actions for Spoken' }))
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Clone' }))
  expect(screen.queryByRole('button', { name: /Quality type/ })).not.toBeInTheDocument()
  expect(screen.getByRole('dialog')).toHaveTextContent('Quality type: Audiobook')
  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/quality-profiles')).toHaveLength(1))
  expect(await bodyOf(sent(requests, 'POST', '/api/v1/quality-profiles')[0])).toMatchObject({
    domain: 'audiobook',
    groups: [['m4b-standard'], ['m4b-high']],
  })
})

test('each quality domain lists its own definitions, resolutions only where there are any', async () => {
  stubProfiles([])
  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  await userEvent.click(await screen.findByRole('button', { name: /Qualities this host knows/ }))
  const video = await screen.findByRole('table', { name: 'Video qualities' })
  expect(within(video).getByRole('columnheader', { name: 'Resolutions' })).toBeInTheDocument()
  const audio = screen.getByRole('table', { name: 'Audiobook qualities' })
  expect(within(audio).getByText('M4B-HIGH')).toBeInTheDocument()
  expect(within(audio).queryByRole('columnheader', { name: 'Resolutions' })).not.toBeInTheDocument()
})
