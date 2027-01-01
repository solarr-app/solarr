import { QueryClient } from '@tanstack/react-query'
import { isRedirect } from '@tanstack/react-router'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { Route as GeneralRoute } from '../routes/settings.general'
import { expectNoAccessibilityViolations } from '../test/axe'
import { mediaKinds, mediaKindsWithoutAudiobooks } from '../test/media-kinds'
import { renderApp, sessionFor } from '../test/render'
import { RequestsSettingsPage } from './requests-settings-page'

/**
 * Settings → Household → Requests (ADR-0102): the Household requests toggle,
 * host-wide default request limits inherited by Requesters, and default add
 * destinations shared with Discover.
 */

afterEach(() => {
  vi.unstubAllGlobals()
})

type Answer = (request: Request) => Response | Promise<Response>

function stubHost(answers: Readonly<Record<string, Answer>>): Request[] {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      requests.push(request.clone())
      const key = `${request.method} ${new URL(request.url).pathname}`
      const answer = answers[key]
      if (answer === undefined) return Promise.resolve(Response.json({}, { status: 404 }))
      return Promise.resolve(answer(request))
    }),
  )
  return requests
}

function renderRequestsSettings(session = sessionFor('admin', 'ada'), queryClient?: QueryClient) {
  return renderApp(<RequestsSettingsPage />, {
    initialPath: '/settings/requests',
    ...(queryClient === undefined ? {} : { queryClient }),
    session,
  })
}

const rootFolders = [
  { id: 1, name: 'Movies', path: '/media/movies' },
  { id: 2, name: 'TV', path: '/media/tv' },
  { id: 3, name: 'Books', path: '/media/books' },
]

const qualityProfiles = [
  {
    cutoff: 'bluray-1080p',
    cutoff_format_score: 0,
    domain: 'video',
    format_scores: {},
    groups: [['bluray-1080p']],
    key: 'hd-1080p',
    language: null,
    min_format_score: 0,
    min_upgrade_format_score: 1,
    name: 'HD-1080p',
    upgrade_allowed: true,
  },
  {
    cutoff: 'm4b',
    cutoff_format_score: 0,
    domain: 'audiobook',
    format_scores: {},
    groups: [['m4b']],
    key: 'audiobook-hq',
    language: null,
    min_format_score: 0,
    min_upgrade_format_score: 1,
    name: 'Audiobook HQ',
    upgrade_allowed: true,
  },
]

const REQUESTS_HINT =
  'Controls Requester accounts, automatic external Requester sign-in, and weekly limits. Linked external Editors and Viewers keep signing in; Admins, Editors, and Viewers can always use Discover.'

test('a role without settings.manage is refused and makes no requests', async () => {
  const requests = stubHost({})
  renderRequestsSettings(sessionFor('editor', 'ed'))

  expect(await screen.findByText("Your role can't do this")).toBeInTheDocument()
  expect(requests).toHaveLength(0)
})

test('Default request limits show host defaults, validate inputs, save changed kinds, and show Requester inheritance summary', async () => {
  let savedDefaults = [
    {
      kind: 'movie',
      new_requester: { allowed: true, weekly_limit: 5 as number | null },
      profile_key: 'hd-1080p',
      root_folder_key: '/media/movies',
      set_up: true,
      variants: [],
    },
    {
      kind: 'series',
      new_requester: { allowed: true, weekly_limit: 3 as number | null },
      profile_key: 'hd-1080p',
      root_folder_key: '/media/tv',
      set_up: true,
      variants: [],
    },
  ]
  const requests = stubHost({
    'GET /api/v1/media-kinds': () => Response.json(mediaKindsWithoutAudiobooks),
    'GET /api/v1/quality-profiles': () => Response.json(qualityProfiles),
    'GET /api/v1/requests/defaults': () => Response.json(savedDefaults),
    'GET /api/v1/requests/enabled': () => Response.json({ enabled: true }),
    'GET /api/v1/root-folders': () => Response.json(rootFolders),
    'GET /api/v1/users': () =>
      Response.json([
        {
          created_at: '2026-10-01T09:00:00Z',
          id: 1,
          role: 'admin',
          updated_at: '2026-10-01T09:00:00Z',
          username: 'ada',
        },
        {
          created_at: '2026-10-01T09:00:00Z',
          id: 2,
          role: 'requester',
          updated_at: '2026-10-01T09:00:00Z',
          username: 'alex',
          uses_default_requests: true,
        },
        {
          created_at: '2026-10-01T09:00:00Z',
          id: 3,
          role: 'requester',
          updated_at: '2026-10-01T09:00:00Z',
          username: 'maya',
          uses_default_requests: true,
        },
        {
          created_at: '2026-10-01T09:00:00Z',
          id: 4,
          role: 'requester',
          updated_at: '2026-10-01T09:00:00Z',
          username: 'sam',
          uses_default_requests: false,
        },
      ]),
    'GET /api/v1/users/external-sign-in': () => Response.json({ auto_create: false }),
    'GET /api/v1/users/import-sources': () => Response.json([]),
    'PUT /api/v1/requests/default-allowances': async (request) => {
      const body = (await request.json()) as {
        allowances: { allowed: boolean; kind: string; weekly_limit: number | null }[]
      }
      for (const patch of body.allowances) {
        savedDefaults = savedDefaults.map((entry) =>
          entry.kind === patch.kind
            ? {
                ...entry,
                new_requester: { allowed: patch.allowed, weekly_limit: patch.weekly_limit },
              }
            : entry,
        )
      }
      return Response.json(savedDefaults)
    },
  })
  const user = userEvent.setup()
  const { container } = renderRequestsSettings()

  const region = await screen.findByRole('region', { name: 'Default request limits' })
  const moviesLimit = await within(region).findByRole('spinbutton', { name: /Movies/i })
  const tvNoLimit = within(region).getByRole('checkbox', { name: /No limit.*TV/i })
  const save = within(region).getByRole('button', { name: 'Save defaults' })
  expect(moviesLimit).toHaveValue(5)
  expect(save).toBeDisabled()
  expect(
    within(region).getByText(/2 Requesters use host defaults · 1 has custom limits\./),
  ).toBeInTheDocument()
  expect(within(region).getByRole('link', { name: 'Manage in Users' })).toHaveAttribute(
    'href',
    '/settings/users',
  )
  await expectNoAccessibilityViolations(container)

  // Invalid limit is refused client-side without writing.
  await user.clear(moviesLimit)
  await user.type(moviesLimit, '0')
  await user.click(save)
  expect(
    within(region).getByText('Enter a whole number from 1 to 2147483647, or tick No limit.'),
  ).toBeInTheDocument()
  expect(requests.filter((request) => request.method === 'PUT')).toHaveLength(0)

  // Fix Movies to 10 and make TV unlimited; only changed kinds are sent.
  await user.clear(moviesLimit)
  await user.type(moviesLimit, '10')
  await user.click(tvNoLimit)
  await user.click(save)

  expect(await screen.findByText('Saved default request limits.')).toBeInTheDocument()
  const writes = requests.filter(
    (request) =>
      request.method === 'PUT' &&
      new URL(request.url).pathname === '/api/v1/requests/default-allowances',
  )
  expect(writes).toHaveLength(1)
  expect(await writes[0]?.json()).toEqual({
    allowances: [
      { allowed: true, kind: 'movie', weekly_limit: 10 },
      { allowed: true, kind: 'series', weekly_limit: null },
    ],
  })
  await waitFor(() => expect(save).toHaveAttribute('aria-disabled', 'true'))
})

test('settings.manage without users.manage skips user queries and hides the Requester count summary', async () => {
  const requests = stubHost({
    'GET /api/v1/media-kinds': () => Response.json(mediaKindsWithoutAudiobooks),
    'GET /api/v1/quality-profiles': () => Response.json(qualityProfiles),
    'GET /api/v1/requests/defaults': () =>
      Response.json([
        {
          kind: 'movie',
          new_requester: { allowed: true, weekly_limit: 5 },
          profile_key: null,
          root_folder_key: null,
          set_up: false,
          variants: [],
        },
      ]),
    'GET /api/v1/requests/enabled': () => Response.json({ enabled: true }),
    'GET /api/v1/root-folders': () => Response.json(rootFolders),
  })
  const base = sessionFor('admin', 'ada')
  renderRequestsSettings({
    ...base,
    permissions: base.permissions.filter((permission) => permission !== 'users.manage'),
  })

  await screen.findByRole('region', { name: 'Default request limits' })
  await screen.findByRole('spinbutton', { name: /Movies/i })
  expect(screen.queryByRole('link', { name: 'Manage in Users' })).toBeNull()
  expect(
    requests.filter((request) => new URL(request.url).pathname.startsWith('/api/v1/users')),
  ).toHaveLength(0)
})

test('Requests defaults show folder and domain-filtered profile per enabled type, unset at first, and save', async () => {
  let savedDefaults: {
    kind: string
    profile_key: string | null
    root_folder_key: string | null
    set_up: boolean
    new_requester: { allowed: boolean; weekly_limit: number }
    variants: never[]
  }[] = [
    {
      kind: 'movie',
      new_requester: { allowed: true, weekly_limit: 5 },
      profile_key: null,
      root_folder_key: null,
      set_up: false,
      variants: [],
    },
    {
      kind: 'series',
      new_requester: { allowed: true, weekly_limit: 5 },
      profile_key: null,
      root_folder_key: null,
      set_up: false,
      variants: [],
    },
    {
      kind: 'audiobook',
      new_requester: { allowed: false, weekly_limit: 5 },
      profile_key: null,
      root_folder_key: null,
      set_up: false,
      variants: [],
    },
  ]
  const requests = stubHost({
    'GET /api/v1/media-kinds': () => Response.json(mediaKinds),
    'GET /api/v1/quality-profiles': () => Response.json(qualityProfiles),
    'GET /api/v1/requests/defaults': () => Response.json(savedDefaults),
    'GET /api/v1/requests/enabled': () => Response.json({ enabled: true }),
    'GET /api/v1/root-folders': () => Response.json(rootFolders),
    'GET /api/v1/users': () => Response.json([]),
    'GET /api/v1/users/external-sign-in': () => Response.json({ auto_create: false }),
    'GET /api/v1/users/import-sources': () => Response.json([]),
    'PUT /api/v1/requests/defaults': async (request) => {
      const body = (await request.json()) as {
        kind: string
        profile_key: string | null
        root_folder_key: string | null
      }
      savedDefaults = savedDefaults.map((entry) =>
        entry.kind === body.kind
          ? {
              ...entry,
              ...body,
              set_up: body.profile_key !== null && body.root_folder_key !== null,
            }
          : entry,
      )
      return Response.json(savedDefaults)
    },
  })
  const user = userEvent.setup()
  const { container } = renderRequestsSettings()

  const region = await screen.findByRole('region', { name: 'Default add destinations' })
  const movieFolder = await within(region).findByRole('button', {
    name: /Root folder for Movies/i,
  })
  const movieProfile = within(region).getByRole('button', { name: /Quality profile for Movies/i })
  const bookProfile = within(region).getByRole('button', {
    name: /Quality profile for Audiobooks/i,
  })
  expect(movieFolder).toHaveTextContent('Not set')
  expect(movieProfile).toHaveTextContent('Not set')
  expect(bookProfile).toHaveTextContent('Not set')

  await user.click(movieProfile)
  expect(await screen.findByRole('option', { name: 'HD-1080p' })).toBeInTheDocument()
  expect(screen.queryByRole('option', { name: 'Audiobook HQ' })).toBeNull()
  await user.click(screen.getByRole('option', { name: 'HD-1080p' }))

  await user.click(bookProfile)
  expect(await screen.findByRole('option', { name: 'Audiobook HQ' })).toBeInTheDocument()
  expect(screen.queryByRole('option', { name: 'HD-1080p' })).toBeNull()
  await user.keyboard('{Escape}')

  await user.click(movieFolder)
  await user.click(await screen.findByRole('option', { name: /\/media\/movies/ }))

  await user.click(within(region).getByRole('button', { name: 'Save request defaults' }))
  expect(await screen.findByText('Request defaults saved.')).toBeInTheDocument()

  const writes = requests.filter(
    (request) =>
      request.method === 'PUT' && new URL(request.url).pathname === '/api/v1/requests/defaults',
  )
  expect(writes).toHaveLength(1)
  expect(await writes[0]?.json()).toEqual({
    kind: 'movie',
    profile_key: 'hd-1080p',
    root_folder_key: '/media/movies',
  })
  await expectNoAccessibilityViolations(container)
})

test('Requests defaults treat a deleted folder or profile as unset and omit disabled media types', async () => {
  stubHost({
    'GET /api/v1/media-kinds': () => Response.json(mediaKindsWithoutAudiobooks),
    'GET /api/v1/quality-profiles': () => Response.json(qualityProfiles),
    'GET /api/v1/requests/defaults': () =>
      Response.json([
        {
          kind: 'movie',
          new_requester: { allowed: true, weekly_limit: 5 },
          profile_key: 'deleted-profile',
          root_folder_key: '/deleted/folder',
          set_up: false,
          variants: [],
        },
        {
          kind: 'series',
          new_requester: { allowed: true, weekly_limit: 3 },
          profile_key: 'hd-1080p',
          root_folder_key: '/media/tv',
          set_up: true,
          variants: [],
        },
      ]),
    'GET /api/v1/requests/enabled': () => Response.json({ enabled: true }),
    'GET /api/v1/root-folders': () => Response.json(rootFolders),
    'GET /api/v1/users': () => Response.json([]),
    'GET /api/v1/users/external-sign-in': () => Response.json({ auto_create: false }),
    'GET /api/v1/users/import-sources': () => Response.json([]),
  })
  renderRequestsSettings()

  const region = await screen.findByRole('region', { name: 'Default add destinations' })
  expect(
    await within(region).findByRole('button', { name: /Root folder for Movies/i }),
  ).toHaveTextContent('Not set')
  expect(
    within(region).getByRole('button', { name: /Quality profile for Movies/i }),
  ).toHaveTextContent('Not set')
  expect(within(region).getByRole('button', { name: /Root folder for TV/i })).toHaveTextContent(
    '/media/tv',
  )
  expect(within(region).getByRole('button', { name: /Quality profile for TV/i })).toHaveTextContent(
    'HD-1080p',
  )
  expect(within(region).queryByRole('button', { name: /Root folder for Audiobooks/i })).toBeNull()
})

test('when a later media type fails to save, the message names it and keeps its choice', async () => {
  const entry = (kind: string) => ({
    kind,
    new_requester: { allowed: true, weekly_limit: 5 },
    profile_key: null as string | null,
    root_folder_key: null as string | null,
    set_up: false,
    variants: [],
  })
  let saved = [entry('movie'), entry('series')]
  stubHost({
    'GET /api/v1/media-kinds': () => Response.json(mediaKindsWithoutAudiobooks),
    'GET /api/v1/quality-profiles': () => Response.json(qualityProfiles),
    'GET /api/v1/requests/defaults': () => Response.json(saved),
    'GET /api/v1/requests/enabled': () => Response.json({ enabled: true }),
    'GET /api/v1/root-folders': () => Response.json(rootFolders),
    'GET /api/v1/users': () => Response.json([]),
    'GET /api/v1/users/external-sign-in': () => Response.json({ auto_create: false }),
    'GET /api/v1/users/import-sources': () => Response.json([]),
    'PUT /api/v1/requests/defaults': async (request) => {
      const body = (await request.json()) as { kind: string; root_folder_key: string | null }
      if (body.kind === 'series') {
        return Response.json({ detail: 'the host said no' }, { status: 500 })
      }
      saved = saved.map((one) => (one.kind === body.kind ? { ...one, ...body } : one))
      return Response.json(saved)
    },
  })
  const user = userEvent.setup()
  renderRequestsSettings()
  const region = await screen.findByRole('region', { name: 'Default add destinations' })
  for (const kind of ['Movies', 'TV']) {
    await user.click(
      await within(region).findByRole('button', { name: new RegExp(`Root folder for ${kind}`) }),
    )
    await user.click(await screen.findByRole('option', { name: /\/media\/tv/ }))
  }
  await user.click(within(region).getByRole('button', { name: 'Save request defaults' }))

  expect(await screen.findByText('Request defaults not saved for TV')).toBeInTheDocument()
  expect(screen.queryByText('Request defaults saved.')).not.toBeInTheDocument()
  for (const kind of ['Movies', 'TV']) {
    expect(
      within(region).getByRole('button', { name: new RegExp(`Root folder for ${kind}`) }),
    ).toHaveTextContent('/media/tv')
  }
})

test('anime has a pair of its own under TV that saves, clears and falls back to TV', async () => {
  const entry = {
    kind: 'series',
    new_requester: { allowed: true, weekly_limit: 3 },
    profile_key: 'hd-1080p',
    root_folder_key: '/media/tv',
    set_up: true,
  }
  let anime = {
    profile_key: 'hd-1080p' as string | null,
    root_folder_key: '/deleted/folder' as string | null,
    variant: 'anime',
  }
  const requests = stubHost({
    'GET /api/v1/media-kinds': () => Response.json(mediaKindsWithoutAudiobooks),
    'GET /api/v1/quality-profiles': () => Response.json(qualityProfiles),
    'GET /api/v1/requests/defaults': () => Response.json([{ ...entry, variants: [anime] }]),
    'GET /api/v1/requests/enabled': () => Response.json({ enabled: true }),
    'GET /api/v1/root-folders': () => Response.json(rootFolders),
    'GET /api/v1/users': () => Response.json([]),
    'GET /api/v1/users/external-sign-in': () => Response.json({ auto_create: false }),
    'GET /api/v1/users/import-sources': () => Response.json([]),
    'PUT /api/v1/requests/defaults': async (request) => {
      const { kind: _, ...saved } = (await request.json()) as typeof anime & { kind: string }
      anime = saved
      return Response.json([{ ...entry, variants: [anime] }])
    },
  })
  const user = userEvent.setup()
  const { container } = renderRequestsSettings()

  const region = await screen.findByRole('region', { name: 'Default add destinations' })
  const group = await within(region).findByRole('group', { name: 'Anime (optional)' })
  const folder = within(group).getByRole('button', { name: /Root folder for anime/ })
  const profile = within(group).getByRole('button', { name: /Quality profile for anime/ })
  expect(folder).toHaveTextContent('Same as TV')
  expect(profile).toHaveTextContent('HD-1080p')
  await expectNoAccessibilityViolations(container)

  const save = within(region).getByRole('button', { name: 'Save request defaults' })
  const writes = () => requests.filter((request) => request.method === 'PUT')
  await user.click(folder)
  await user.click(await screen.findByRole('option', { name: /\/media\/movies/ }))
  await user.click(save)
  expect(await screen.findByText('Request defaults saved.')).toBeInTheDocument()
  expect(await writes()[0]?.json()).toEqual({
    kind: 'series',
    profile_key: 'hd-1080p',
    root_folder_key: '/media/movies',
    variant: 'anime',
  })

  await user.click(folder)
  await user.click(await screen.findByRole('option', { name: 'Same as TV' }))
  await user.click(profile)
  await user.click(await screen.findByRole('option', { name: 'Same as TV' }))
  await user.click(save)
  await waitFor(() => expect(writes()).toHaveLength(2))
  expect(await writes()[1]?.json()).toEqual({
    kind: 'series',
    profile_key: null,
    root_folder_key: null,
    variant: 'anime',
  })
  expect(folder).toHaveTextContent('Same as TV')
  expect(profile).toHaveTextContent('Same as TV')
})

test('when TV saves and anime fails, the anime choice stays and the message names it', async () => {
  const unset = { profile_key: null, root_folder_key: null }
  let series = {
    kind: 'series',
    new_requester: { allowed: true, weekly_limit: 3 },
    set_up: false,
    variants: [{ ...unset, variant: 'anime' }],
    ...(unset as { profile_key: string | null; root_folder_key: string | null }),
  }
  stubHost({
    'GET /api/v1/media-kinds': () => Response.json(mediaKindsWithoutAudiobooks),
    'GET /api/v1/quality-profiles': () => Response.json(qualityProfiles),
    'GET /api/v1/requests/defaults': () => Response.json([series]),
    'GET /api/v1/requests/enabled': () => Response.json({ enabled: true }),
    'GET /api/v1/root-folders': () => Response.json(rootFolders),
    'GET /api/v1/users': () => Response.json([]),
    'GET /api/v1/users/external-sign-in': () => Response.json({ auto_create: false }),
    'GET /api/v1/users/import-sources': () => Response.json([]),
    'PUT /api/v1/requests/defaults': async (request) => {
      const body = (await request.json()) as { root_folder_key: string | null; variant?: string }
      if (body.variant === 'anime') {
        return Response.json({ detail: 'the host said no' }, { status: 500 })
      }
      series = { ...series, root_folder_key: body.root_folder_key }
      return Response.json([series])
    },
  })
  const user = userEvent.setup()
  renderRequestsSettings()
  const region = await screen.findByRole('region', { name: 'Default add destinations' })
  const folders = [/Root folder for TV/, /Root folder for anime/] as const
  for (const [index, name] of folders.entries()) {
    await user.click(await within(region).findByRole('button', { name }))
    await user.click(
      await screen.findByRole('option', { name: index === 0 ? /media\/tv/ : /media\/movies/ }),
    )
  }
  await user.click(within(region).getByRole('button', { name: 'Save request defaults' }))

  expect(await screen.findByText('Request defaults not saved for anime')).toBeInTheDocument()
  expect(screen.queryByText('Request defaults saved.')).not.toBeInTheDocument()
  expect(within(region).getByRole('button', { name: folders[0] })).toHaveTextContent('/media/tv')
  expect(within(region).getByRole('button', { name: folders[1] })).toHaveTextContent(
    '/media/movies',
  )
})

test('Household requests switch toggles cleanly and Default add destinations stay visible and cached when off', async () => {
  let enabled = false
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const requests = stubHost({
    'GET /api/v1/media-kinds': () => Response.json(mediaKindsWithoutAudiobooks),
    'GET /api/v1/quality-profiles': () => Response.json(qualityProfiles),
    'GET /api/v1/requests/defaults': () =>
      Response.json([
        {
          kind: 'movie',
          new_requester: { allowed: true, weekly_limit: 5 },
          profile_key: 'hd-1080p',
          root_folder_key: '/media/movies',
          set_up: true,
          variants: [],
        },
      ]),
    'GET /api/v1/requests/enabled': () => Response.json({ enabled }),
    'GET /api/v1/root-folders': () => Response.json(rootFolders),
    'GET /api/v1/session': () =>
      Response.json({
        authenticated: true,
        permissions: [
          'discover.browse',
          'library.manage',
          'library.read',
          'requests.view',
          'settings.manage',
          'users.manage',
        ],
        preferences: null,
        principal: 'user',
        requests_enabled: enabled,
        setup_complete: true,
        setup_required: false,
        shows_requests: false,
        user: { id: 1, role: 'admin', username: 'admin' },
      }),
    'GET /api/v1/users': () => Response.json([]),
    'GET /api/v1/users/external-sign-in': () => Response.json({ auto_create: false }),
    'GET /api/v1/users/import-sources': () => Response.json([]),
    'PUT /api/v1/requests/enabled': async (request) => {
      const body = (await request.json()) as { enabled: boolean }
      enabled = body.enabled
      return Response.json({ enabled })
    },
  })
  const user = userEvent.setup()
  const { container } = renderRequestsSettings(sessionFor('admin', 'ada'), queryClient)

  const toggle = await screen.findByRole('checkbox', { name: 'Household requests' })
  expect(toggle).not.toBeChecked()
  expect(toggle).toHaveAccessibleDescription(REQUESTS_HINT)

  const defaultsRegion = await screen.findByRole('region', { name: 'Default add destinations' })
  expect(
    await within(defaultsRegion).findByRole('button', { name: /Root folder for Movies/i }),
  ).toHaveTextContent('/media/movies')
  expect(
    requests.filter((request) => new URL(request.url).pathname === '/api/v1/requests/defaults'),
  ).toHaveLength(1)
  await expectNoAccessibilityViolations(container)

  const switchRegion = screen.getByRole('region', { name: 'Household requests' })
  await user.click(toggle)
  await user.click(within(switchRegion).getByRole('button', { name: 'Save' }))

  expect(await screen.findByText('Setting saved.')).toBeInTheDocument()
  expect(toggle).toBeChecked()
  expect(screen.getByRole('region', { name: 'Default add destinations' })).toBeInTheDocument()
  const writes = requests.filter(
    (request) =>
      request.method === 'PUT' && new URL(request.url).pathname === '/api/v1/requests/enabled',
  )
  expect(writes).toHaveLength(1)
  expect(await writes[0]?.json()).toEqual({ enabled: true })

  await user.click(toggle)
  await user.click(within(switchRegion).getByRole('button', { name: 'Save' }))
  await waitFor(() => expect(toggle).not.toBeChecked())
  expect(screen.getByRole('region', { name: 'Default add destinations' })).toBeInTheDocument()
  expect(
    within(screen.getByRole('region', { name: 'Default add destinations' })).getByRole('button', {
      name: /Root folder for Movies/i,
    }),
  ).toHaveTextContent('/media/movies')
  expect(queryClient.getQueryData(['requests', 'defaults'])).toBeDefined()
})

test('shows a Jellyfin auto-sign-in notice when Household requests is checked or enabled with auto-create on', async () => {
  stubHost({
    'GET /api/v1/media-kinds': () => Response.json(mediaKinds),
    'GET /api/v1/quality-profiles': () => Response.json([]),
    'GET /api/v1/requests/defaults': () => Response.json([]),
    'GET /api/v1/requests/enabled': () => Response.json({ enabled: false }),
    'GET /api/v1/root-folders': () => Response.json([]),
    'GET /api/v1/users': () => Response.json([]),
    'GET /api/v1/users/external-sign-in': () => Response.json({ auto_create: true }),
    'GET /api/v1/users/import-sources': () =>
      Response.json([
        {
          enabled: true,
          key: 'jf',
          name: 'Home Jellyfin',
          plugin_display_name: 'Jellyfin',
          plugin_id: 'org.solarr.jellyfin',
          status: 'available',
        },
      ]),
  })
  const user = userEvent.setup()
  renderRequestsSettings()

  const toggle = await screen.findByRole('checkbox', { name: 'Household requests' })
  expect(
    screen.queryByText(/Jellyfin users can sign in automatically as Requesters/),
  ).not.toBeInTheDocument()

  await user.click(toggle)
  expect(
    await screen.findByText(/Jellyfin users can sign in automatically as Requesters/),
  ).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Review or disable in Users' })).toHaveAttribute(
    'href',
    '/settings/users',
  )
})

test('hides the Jellyfin notice when auto-create is disabled or no server is connected', async () => {
  stubHost({
    'GET /api/v1/media-kinds': () => Response.json(mediaKinds),
    'GET /api/v1/quality-profiles': () => Response.json([]),
    'GET /api/v1/requests/defaults': () => Response.json([]),
    'GET /api/v1/requests/enabled': () => Response.json({ enabled: true }),
    'GET /api/v1/root-folders': () => Response.json(rootFolders),
    'GET /api/v1/users': () => Response.json([]),
    'GET /api/v1/users/external-sign-in': () => Response.json({ auto_create: false }),
    'GET /api/v1/users/import-sources': () =>
      Response.json([
        {
          enabled: true,
          key: 'jf',
          name: 'Home Jellyfin',
          plugin_display_name: 'Jellyfin',
          plugin_id: 'org.solarr.jellyfin',
          status: 'available',
        },
      ]),
  })
  renderRequestsSettings()

  await screen.findByRole('checkbox', { name: 'Household requests' })
  expect(
    screen.queryByText(/users can sign in automatically as Requesters/),
  ).not.toBeInTheDocument()
})

test('/settings/general#requests redirects to /settings/requests#destinations preserving search params', () => {
  const beforeLoad = GeneralRoute.options.beforeLoad
  if (beforeLoad === undefined) throw new Error('general route lost its beforeLoad')

  // Plain /settings/general does not redirect.
  expect(() =>
    beforeLoad({ location: { hash: '' }, search: {} } as unknown as Parameters<
      typeof beforeLoad
    >[0]),
  ).not.toThrow()

  // Legacy #requests hash redirects and preserves locale search param.
  let thrown: unknown
  try {
    beforeLoad({
      location: { hash: 'requests' },
      search: { locale: 'en-XA' },
    } as unknown as Parameters<typeof beforeLoad>[0])
  } catch (error) {
    thrown = error
  }
  expect(isRedirect(thrown)).toBe(true)
  expect(thrown).toMatchObject({
    options: {
      href: '/settings/requests?locale=en-XA#destinations',
      replace: true,
    },
  })
})
