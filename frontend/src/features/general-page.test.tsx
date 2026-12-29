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
      const answer = answers[`${request.method} ${new URL(request.url).pathname}`]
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
  // Only what can be switched off has a switch.
  expect(screen.getAllByRole('checkbox')).toHaveLength(1)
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
    'GET /api/v1/settings/api-key': apiKey,
    'GET /api/v1/media-kinds': () => Response.json(mediaKinds),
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
