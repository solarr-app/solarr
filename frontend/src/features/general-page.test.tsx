import { QueryClient } from '@tanstack/react-query'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { mediaKinds, mediaKindsWithoutAudiobooks } from '../test/media-kinds'
import { renderApp, sessionFor } from '../test/render'
import { GeneralPage } from './general-page'

/**
 * Settings → General (ADR-0066): an administrator reads the host's API key,
 * masked until asked for, copies it, and regenerates it only after a
 * confirmation that says connected apps lose access. A key set by
 * SOLARR_API_KEY is shown but cannot be regenerated here.
 */

afterEach(() => {
  vi.unstubAllGlobals()
})

const OLD = '0123456789abcdef0123456789abcdef'
const NEW = 'fedcba9876543210fedcba9876543210'

type Answer = (request: Request) => Response | Promise<Response>

function stubHost(answers: Readonly<Record<string, Answer>>): Request[] {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      requests.push(request.clone())
      const key = `${request.method} ${new URL(request.url).pathname}`
      const answer = answers[key]
      if (answer === undefined && key === 'GET /api/v1/requests/enabled') {
        return Promise.resolve(Response.json({ enabled: true }))
      }
      if (answer === undefined) return Promise.resolve(Response.json({}, { status: 404 }))
      return Promise.resolve(answer(request))
    }),
  )
  return requests
}

function regenerations(requests: readonly Request[]): Request[] {
  return requests.filter(
    (request) =>
      request.method === 'POST' &&
      new URL(request.url).pathname === '/api/v1/settings/api-key/regenerate',
  )
}

function renderGeneral(role: 'admin' | 'editor' = 'admin') {
  return renderApp(<GeneralPage />, {
    initialPath: '/settings/general',
    session: sessionFor(role, 'ada'),
  })
}

test('shows the key masked, reveals it on request and copies it without showing it', async () => {
  stubHost({
    'GET /api/v1/settings/api-key': () => Response.json({ api_key: OLD, source: 'generated' }),
  })
  const user = userEvent.setup()
  const writeText = vi.fn(() => Promise.resolve())
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } })
  const { container } = renderGeneral()

  const value = await screen.findByTestId('api-key-value')
  expect(value).not.toHaveTextContent(OLD)
  expect(value).toHaveTextContent('Hidden. Show the key to read it.')
  expect(screen.getByText(/kept in config\.toml/)).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)

  await user.click(screen.getByRole('button', { name: 'Copy key' }))
  expect(writeText).toHaveBeenCalledWith(OLD)
  expect(await screen.findByText('API key copied.')).toBeInTheDocument()
  expect(value).not.toHaveTextContent(OLD)

  const show = screen.getByRole('button', { name: 'Show key' })
  expect(show).toHaveAttribute('aria-pressed', 'false')
  await user.click(show)
  expect(value).toHaveTextContent(OLD)
  expect(show).toHaveAttribute('aria-pressed', 'true')
  await user.click(show)
  expect(value).not.toHaveTextContent(OLD)
})

test('a failed copy says so and how to get the key instead', async () => {
  stubHost({
    'GET /api/v1/settings/api-key': () => Response.json({ api_key: OLD, source: 'generated' }),
  })
  // After setup: user-event installs its own clipboard, which this replaces.
  const user = userEvent.setup()
  const writeText = vi.fn(() => Promise.reject(new Error('denied')))
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } })
  renderGeneral()

  await user.click(await screen.findByRole('button', { name: 'Copy key' }))

  expect(
    await screen.findByText('Could not copy the key. Show it and copy it by hand.'),
  ).toBeInTheDocument()
})

test('regenerating asks first, warns connected apps lose access, and shows the new key', async () => {
  const requests = stubHost({
    'GET /api/v1/settings/api-key': () => Response.json({ api_key: OLD, source: 'generated' }),
    'POST /api/v1/settings/api-key/regenerate': () =>
      Response.json({ api_key: NEW, source: 'generated' }),
  })
  const user = userEvent.setup()
  renderGeneral()

  const trigger = await screen.findByRole('button', { name: 'Regenerate key' })
  await user.click(trigger)
  const dialog = await screen.findByRole('dialog', { name: 'Regenerate the API key?' })
  expect(dialog).toHaveTextContent(
    'The current key stops working at once. Prowlarr, Seerr and every other app connected with it lose access until you give them the new key.',
  )
  await expectNoAccessibilityViolations(dialog)

  // Cancelling writes nothing and hands focus back.
  await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(trigger).toHaveFocus()
  expect(regenerations(requests)).toHaveLength(0)

  await user.click(trigger)
  await user.click(
    within(await screen.findByRole('dialog')).getByRole('button', { name: 'Regenerate key' }),
  )

  expect(
    await screen.findByText('New API key in force. Update every connected app.'),
  ).toBeInTheDocument()
  expect(regenerations(requests)).toHaveLength(1)
  await user.click(screen.getByRole('button', { name: 'Show key' }))
  expect(screen.getByTestId('api-key-value')).toHaveTextContent(NEW)
})

test('a key set by SOLARR_API_KEY is shown but cannot be regenerated here', async () => {
  stubHost({
    'GET /api/v1/settings/api-key': () =>
      Response.json({ api_key: 'from-environment', source: 'environment' }),
  })
  const { container } = renderGeneral()

  expect(await screen.findByText(/Set by SOLARR_API_KEY/)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Copy key' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Regenerate key' })).toBeNull()
  await expectNoAccessibilityViolations(container)
})

test('a role without settings.manage is told why and never asks for the key', async () => {
  const requests = stubHost({})
  renderGeneral('editor')

  expect(await screen.findByText("Your role can't do this")).toBeInTheDocument()
  expect(requests).toHaveLength(0)
})

test('by keyboard, regenerating opens on Cancel and keeps focus on its trigger while out', async () => {
  let answer: () => void = () => undefined
  const requests = stubHost({
    'GET /api/v1/settings/api-key': () => Response.json({ api_key: OLD, source: 'generated' }),
    'POST /api/v1/settings/api-key/regenerate': () =>
      new Promise((resolve) => {
        answer = () => resolve(Response.json({ api_key: NEW, source: 'generated' }))
      }),
  })
  const user = userEvent.setup()
  renderGeneral()

  const trigger = await screen.findByRole('button', { name: 'Regenerate key' })
  trigger.focus()
  await user.keyboard('{Enter}')
  const dialog = await screen.findByRole('dialog', { name: 'Regenerate the API key?' })
  // Destructive: Cancel has focus, so Enter right away changes nothing,
  // and the confirming button reads in the critical tone.
  const confirm = within(dialog).getByRole('button', { name: 'Regenerate key' })
  expect(within(dialog).getByRole('button', { name: 'Cancel' })).toHaveFocus()
  expect(confirm).toHaveClass('bg-status-critical')
  expect(confirm).not.toHaveClass('bg-accent')

  await user.tab()
  expect(confirm).toHaveFocus()
  await user.keyboard('{Enter}')
  await waitFor(() => expect(regenerations(requests)).toHaveLength(1))

  // Pending, not disabled: focus is back on the trigger and stays.
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(trigger).toHaveFocus()
  expect(trigger).toHaveAttribute('aria-disabled', 'true')
  await user.keyboard('{Enter}')
  expect(screen.queryByRole('dialog')).toBeNull()

  answer()
  expect(
    await screen.findByText('New API key in force. Update every connected app.'),
  ).toBeInTheDocument()
  expect(trigger).toHaveFocus()
  expect(trigger).not.toHaveAttribute('aria-disabled')
  expect(regenerations(requests)).toHaveLength(1)
})

const HINT =
  'Find, download and organize audiobooks. Turning this off hides them and deletes nothing.'

const apiKey = () => Response.json({ api_key: OLD, source: 'generated' })

test('each optional kind has a switch, saved on request', async () => {
  let kinds = mediaKindsWithoutAudiobooks
  const requests = stubHost({
    'GET /api/v1/settings/api-key': apiKey,
    'GET /api/v1/media-kinds': () => Response.json(kinds),
    'PUT /api/v1/media-kinds/audiobook': () => {
      kinds = mediaKinds
      return Response.json(mediaKinds[2])
    },
  })
  const user = userEvent.setup()
  const { container } = renderGeneral()

  const audiobooks = await screen.findByRole('checkbox', { name: 'Audiobooks (beta)' })
  expect(audiobooks).not.toBeChecked()
  expect(audiobooks).toHaveAccessibleDescription(HINT)
  // Only what can be switched off has a switch: Audiobooks (beta) and Household requests.
  expect(screen.getAllByRole('checkbox')).toHaveLength(2)
  const save = screen.getByRole('button', { name: 'Save' })
  expect(save).toBeDisabled()
  await expectNoAccessibilityViolations(container)

  await user.click(audiobooks)
  await user.click(save)

  expect(await screen.findByText('Setting saved.')).toBeInTheDocument()
  expect(audiobooks).toBeChecked()
  const writes = requests.filter((request) => request.method === 'PUT')
  expect(writes).toHaveLength(1)
  expect(await writes[0]?.json()).toEqual({ enabled: true })
  // What depends on kinds is read again without a reload.
  await waitFor(() =>
    expect(
      requests.filter((request) => new URL(request.url).pathname === '/api/v1/media-kinds'),
    ).toHaveLength(2),
  )
})

test('a refused switch says so and keeps the choice', async () => {
  stubHost({
    'GET /api/v1/media-kinds': () => Response.json(mediaKinds),
    'GET /api/v1/quality-profiles': () => Response.json([]),
    'GET /api/v1/requests/defaults': () => Response.json([]),
    'GET /api/v1/root-folders': () => Response.json([]),
    'GET /api/v1/settings/api-key': apiKey,
    'PUT /api/v1/media-kinds/audiobook': () =>
      Response.json({ detail: 'the host said no' }, { status: 500 }),
  })
  const user = userEvent.setup()
  renderGeneral()

  const audiobooks = await screen.findByRole('checkbox', { name: 'Audiobooks (beta)' })
  await user.click(audiobooks)
  await user.click(screen.getByRole('button', { name: 'Save' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('the host said no')
  expect(audiobooks).not.toBeChecked()
})

test('an optional kind with no words of its own is still switchable', async () => {
  stubHost({
    'GET /api/v1/settings/api-key': apiKey,
    'GET /api/v1/media-kinds': () =>
      Response.json([{ ...mediaKinds[2], id: 'comic', presentation_kind: 'comic' }]),
  })
  renderGeneral()

  const comic = await screen.findByRole('checkbox', { name: 'comic' })
  expect(comic).toHaveAccessibleDescription('Turning this off hides it and deletes nothing.')
})

test('a role without settings.manage is offered no switch', async () => {
  const requests = stubHost({})
  renderGeneral('editor')

  expect(await screen.findByText("Your role can't do this")).toBeInTheDocument()
  expect(screen.queryByRole('checkbox')).toBeNull()
  expect(requests).toHaveLength(0)
})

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
      variants: [],
      profile_key: null,
      root_folder_key: null,
      set_up: false,
    },
    {
      kind: 'series',
      new_requester: { allowed: true, weekly_limit: 5 },
      variants: [],
      profile_key: null,
      root_folder_key: null,
      set_up: false,
    },
    {
      kind: 'audiobook',
      new_requester: { allowed: true, weekly_limit: 5 },
      variants: [],
      profile_key: null,
      root_folder_key: null,
      set_up: false,
    },
  ]
  const requests = stubHost({
    'GET /api/v1/media-kinds': () => Response.json(mediaKinds),
    'GET /api/v1/quality-profiles': () => Response.json(qualityProfiles),
    'GET /api/v1/requests/defaults': () => Response.json(savedDefaults),
    'GET /api/v1/root-folders': () => Response.json(rootFolders),
    'GET /api/v1/settings/api-key': apiKey,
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
  const { container } = renderGeneral()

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

  // Video profiles only for Movies; audiobook profile is not offered there.
  await user.click(movieProfile)
  expect(await screen.findByRole('option', { name: 'HD-1080p' })).toBeInTheDocument()
  expect(screen.queryByRole('option', { name: 'Audiobook HQ' })).toBeNull()
  await user.click(screen.getByRole('option', { name: 'HD-1080p' }))

  // Audiobook profiles only for Audiobooks; video profile is not offered there.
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
          variants: [],
          profile_key: 'deleted-profile',
          root_folder_key: '/deleted/folder',
          set_up: false,
        },
        {
          kind: 'series',
          new_requester: { allowed: true, weekly_limit: 3 },
          variants: [],
          profile_key: 'hd-1080p',
          root_folder_key: '/media/tv',
          set_up: true,
        },
      ]),
    'GET /api/v1/root-folders': () => Response.json(rootFolders),
    'GET /api/v1/settings/api-key': apiKey,
  })
  renderGeneral()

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
    variants: [],
    profile_key: null as string | null,
    root_folder_key: null as string | null,
    set_up: false,
  })
  let saved = [entry('movie'), entry('series')]
  stubHost({
    'GET /api/v1/media-kinds': () => Response.json(mediaKindsWithoutAudiobooks),
    'GET /api/v1/quality-profiles': () => Response.json(qualityProfiles),
    'GET /api/v1/requests/defaults': () => Response.json(saved),
    'GET /api/v1/root-folders': () => Response.json(rootFolders),
    'GET /api/v1/settings/api-key': apiKey,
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
  renderGeneral()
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
  // The stored folder was deleted since.
  let anime = {
    profile_key: 'hd-1080p' as string | null,
    root_folder_key: '/deleted/folder' as string | null,
    variant: 'anime',
  }
  const requests = stubHost({
    'GET /api/v1/media-kinds': () => Response.json(mediaKindsWithoutAudiobooks),
    'GET /api/v1/quality-profiles': () => Response.json(qualityProfiles),
    'GET /api/v1/requests/defaults': () => Response.json([{ ...entry, variants: [anime] }]),
    'GET /api/v1/root-folders': () => Response.json(rootFolders),
    'GET /api/v1/settings/api-key': apiKey,
    'PUT /api/v1/requests/defaults': async (request) => {
      const { kind: _, ...saved } = (await request.json()) as typeof anime & { kind: string }
      anime = saved
      return Response.json([{ ...entry, variants: [anime] }])
    },
  })
  const user = userEvent.setup()
  const { container } = renderGeneral()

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
    'GET /api/v1/root-folders': () => Response.json(rootFolders),
    'GET /api/v1/settings/api-key': apiKey,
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
  renderGeneral()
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

const REQUESTS_HINT =
  'Controls Requester accounts, automatic external Requester sign-in, and weekly limits. Linked external Editors and Viewers keep signing in; Admins, Editors, and Viewers can always use Discover.'

test('Household requests switch sits below Audiobooks (beta) and Default add destinations stay visible and cached when off', async () => {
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
    'GET /api/v1/settings/api-key': apiKey,
    'PUT /api/v1/requests/enabled': async (request) => {
      const body = (await request.json()) as { enabled: boolean }
      enabled = body.enabled
      return Response.json({ enabled })
    },
  })
  const user = userEvent.setup()
  const { container } = renderApp(<GeneralPage />, {
    initialPath: '/settings/general',
    queryClient,
    session: sessionFor('admin', 'ada'),
  })

  const audiobooks = await screen.findByRole('checkbox', { name: 'Audiobooks (beta)' })
  const toggle = await screen.findByRole('checkbox', { name: 'Household requests' })
  expect(audiobooks.compareDocumentPosition(toggle) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(toggle).not.toBeChecked()
  expect(toggle).toHaveAccessibleDescription(REQUESTS_HINT)

  // Default add destinations are visible even when Household requests is switched off.
  const defaultsRegion = await screen.findByRole('region', { name: 'Default add destinations' })
  expect(
    await within(defaultsRegion).findByRole('button', { name: /Root folder for Movies/i }),
  ).toHaveTextContent('/media/movies')
  expect(
    requests.filter((request) => new URL(request.url).pathname === '/api/v1/requests/defaults'),
  ).toHaveLength(1)
  await expectNoAccessibilityViolations(container)

  await user.click(toggle)
  await user.click(screen.getByRole('button', { name: 'Save' }))

  expect(await screen.findByText('Setting saved.')).toBeInTheDocument()
  expect(toggle).toBeChecked()
  expect(screen.getByRole('region', { name: 'Default add destinations' })).toBeInTheDocument()
  const writes = requests.filter(
    (request) =>
      request.method === 'PUT' && new URL(request.url).pathname === '/api/v1/requests/enabled',
  )
  expect(writes).toHaveLength(1)
  expect(await writes[0]?.json()).toEqual({ enabled: true })

  // Switching back off keeps the panel visible and preserves the cached defaults.
  await user.click(toggle)
  await user.click(screen.getByRole('button', { name: 'Save' }))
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
  let autoCreate = true
  stubHost({
    'GET /api/v1/media-kinds': () => Response.json(mediaKinds),
    'GET /api/v1/requests/enabled': () => Response.json({ enabled: false }),
    'GET /api/v1/settings/api-key': apiKey,
    'GET /api/v1/users/external-sign-in': () => Response.json({ auto_create: autoCreate }),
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
  renderGeneral()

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
    'GET /api/v1/requests/enabled': () => Response.json({ enabled: true }),
    'GET /api/v1/root-folders': () => Response.json(rootFolders),
    'GET /api/v1/quality-profiles': () => Response.json([]),
    'GET /api/v1/requests/defaults': () => Response.json([]),
    'GET /api/v1/settings/api-key': apiKey,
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
  renderGeneral()

  await screen.findByRole('checkbox', { name: 'Household requests' })
  expect(
    screen.queryByText(/users can sign in automatically as Requesters/),
  ).not.toBeInTheDocument()
})
