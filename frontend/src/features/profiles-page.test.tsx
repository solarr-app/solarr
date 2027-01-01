import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { mediaKinds, mediaKindsWithoutAudiobooks } from '../test/media-kinds'
import { renderApp } from '../test/render'
import { ProfilesPage } from './profiles-page'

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

const videoDefinitions = [
  {
    domain: 'video',
    id: 'webdl-1080p',
    modifier: 'none',
    name: 'WEBDL-1080p',
    resolutions: [1080],
    source: 'webdl',
  },
]

const audioDefinitions = [
  {
    domain: 'audiobook',
    id: 'm4b-high',
    modifier: 'none',
    name: 'M4B High',
    resolutions: [],
    source: 'unknown',
  },
]

const videoProfile = {
  cutoff: 'webdl-1080p',
  cutoff_format_score: 0,
  domain: 'video',
  format_scores: {},
  groups: [['webdl-1080p']],
  id: 1,
  key: 'web',
  language: null,
  min_format_score: 0,
  min_upgrade_format_score: 1,
  name: 'Web HD',
  upgrade_allowed: true,
}

const audioProfile = {
  cutoff: 'm4b-high',
  cutoff_format_score: 0,
  domain: 'audiobook',
  format_scores: {},
  groups: [['m4b-high']],
  id: 2,
  key: 'spoken',
  language: null,
  min_format_score: 0,
  min_upgrade_format_score: 1,
  name: 'Spoken',
  upgrade_allowed: true,
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('renders flat profiles panel when only video domain is enabled', async () => {
  stubHost({
    '/api/v1/custom-formats': json([]),
    '/api/v1/media-kinds': json(mediaKindsWithoutAudiobooks),
    '/api/v1/quality-definitions': json([...videoDefinitions, ...audioDefinitions]),
    '/api/v1/quality-profiles': json([videoProfile, audioProfile]),
  })

  renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  expect(await screen.findByTestId('profile-web')).toBeInTheDocument()
  const panel = screen.getByRole('region', { name: 'Quality profiles' })
  expect(within(panel).getByTestId('profile-web')).toBeInTheDocument()
  expect(within(panel).queryByTestId('profile-spoken')).not.toBeInTheDocument()
  expect(screen.queryByRole('region', { name: 'Video profiles' })).not.toBeInTheDocument()
  expect(screen.queryByRole('region', { name: 'Audio profiles' })).not.toBeInTheDocument()
})

test('renders separate Video profiles and Audio profiles panels when audiobooks is enabled', async () => {
  stubHost({
    '/api/v1/custom-formats': json([]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-definitions': json([...videoDefinitions, ...audioDefinitions]),
    '/api/v1/quality-profiles': json([videoProfile, audioProfile]),
  })
  const user = userEvent.setup()

  const { container } = renderApp(<ProfilesPage />, { initialPath: '/settings/profiles' })

  const videoPanel = await screen.findByRole('region', { name: 'Video profiles' })
  const audioPanel = screen.getByRole('region', { name: 'Audio profiles' })

  expect(within(videoPanel).getByTestId('profile-web')).toBeInTheDocument()
  expect(within(videoPanel).queryByTestId('profile-spoken')).not.toBeInTheDocument()

  expect(within(audioPanel).getByTestId('profile-spoken')).toBeInTheDocument()
  expect(within(audioPanel).queryByTestId('profile-web')).not.toBeInTheDocument()

  // Each domain panel's Add action pre-selects that domain.
  await user.click(within(audioPanel).getByRole('button', { name: /Add a profile/i }))
  const dialog = within(await screen.findByRole('dialog', { name: 'New profile' }))
  expect(dialog.getByRole('button', { name: /Quality type/ })).toHaveTextContent('Audiobook')
  expect(dialog.getByRole('checkbox', { name: 'M4B High' })).toBeInTheDocument()
  expect(dialog.queryByRole('checkbox', { name: 'WEBDL-1080p' })).not.toBeInTheDocument()

  await user.click(dialog.getByRole('button', { name: 'Cancel' }))
  await expectNoAccessibilityViolations(container)
})
