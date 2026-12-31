import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp } from '../test/render'
import { LoginPage } from './login-page'

/**
 * The sign-in page's own contract (ADR-0054, ADR-0066): the host's session
 * answer picks the step — the first administrator while no account exists,
 * behind the setup code from the host's log, and otherwise a username and
 * password — and
 * each refusal is said as what it is, without taking the form away.
 */

afterEach(() => {
  vi.unstubAllGlobals()
})

const signedOut = {
  authenticated: false,
  permissions: [],
  principal: null,
  setup_required: false,
  user: null,
  preferences: null,
}
const admin = {
  authenticated: true,
  permissions: ['library.manage', 'library.read', 'settings.manage', 'users.manage'],
  principal: 'user',
  setup_required: false,
  user: { id: 1, role: 'admin', username: 'ada' },
  preferences: {
    library: {
      default_layout: null,
      views: {
        list: { facts: null },
        poster: { facts: null, size: null },
        table: { columns: null },
      },
    },
    notices: { muted: [] },
    version: 1,
  },
}

type Answer = (request: Request) => Response | Promise<Response>

/** A host whose answers are keyed by method and path; everything is recorded. */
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

function posted(requests: readonly Request[], path: string): Request[] {
  return requests.filter(
    (request) => request.method === 'POST' && new URL(request.url).pathname === path,
  )
}

test('signs in by keyboard with a username and password and hands control back', async () => {
  const requests = stubHost({
    'GET /api/v1/session': () => Response.json(signedOut),
    'POST /api/v1/session': () => Response.json(admin),
  })
  const onAuthenticated = vi.fn()
  const user = userEvent.setup()

  const { container } = renderApp(<LoginPage onAuthenticated={onAuthenticated} />, {
    session: null,
  })

  const name = await screen.findByLabelText('Username')
  expect(screen.queryByLabelText('API key')).not.toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
  await user.tab()
  expect(name).toHaveFocus()
  await user.keyboard('ada{Tab}correct horse{Tab}{Enter}')

  await vi.waitFor(() => expect(onAuthenticated).toHaveBeenCalledTimes(1))
  const sent = posted(requests, '/api/v1/session')
  expect(sent).toHaveLength(1)
  expect(await sent[0]?.json()).toEqual({ password: 'correct horse', username: 'ada' })
})

test('wrong credentials are announced as such and the form stays usable', async () => {
  stubHost({
    'GET /api/v1/session': () => Response.json(signedOut),
    'POST /api/v1/session': () =>
      Response.json({ detail: 'invalid username or password' }, { status: 401 }),
  })
  const onAuthenticated = vi.fn()
  const user = userEvent.setup()
  renderApp(<LoginPage onAuthenticated={onAuthenticated} />, { session: null })

  await user.type(await screen.findByLabelText('Username'), 'ada')
  await user.type(screen.getByLabelText('Password'), 'wrong-password')
  await user.click(screen.getByRole('button', { name: 'Sign in' }))

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'That username and password did not match an account.',
  )
  expect(screen.getByLabelText('Username')).toHaveValue('ada')
  expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument()
  expect(onAuthenticated).not.toHaveBeenCalled()
})

test('a throttled sign-in says how long to wait, from the host’s Retry-After', async () => {
  stubHost({
    'GET /api/v1/session': () => Response.json(signedOut),
    'POST /api/v1/session': () =>
      Response.json(
        { detail: 'too many failed sign-in attempts; try again later' },
        { headers: { 'Retry-After': '90' }, status: 429 },
      ),
  })
  const user = userEvent.setup()
  renderApp(<LoginPage onAuthenticated={vi.fn()} />, { session: null })

  await user.type(await screen.findByLabelText('Username'), 'ada')
  await user.type(screen.getByLabelText('Password'), 'anything-at-all')
  await user.click(screen.getByRole('button', { name: 'Sign in' }))

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Too many failed attempts. Try again in 2 minutes.',
  )
})

test('an unreachable host is not reported as wrong credentials', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) =>
      request.method === 'GET'
        ? Promise.resolve(Response.json(signedOut))
        : Promise.reject(new TypeError('Failed to fetch')),
    ),
  )
  const user = userEvent.setup()
  renderApp(<LoginPage onAuthenticated={vi.fn()} />, { session: null })

  await user.type(await screen.findByLabelText('Username'), 'ada')
  await user.type(screen.getByLabelText('Password'), 'correct horse')
  await user.click(screen.getByRole('button', { name: 'Sign in' }))

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'This host did not answer. Check your connection and try again.',
  )
})

test('a new host asks for the setup code and the administrator, then lets them in', async () => {
  let session: object = { ...signedOut, setup_required: true }
  const requests = stubHost({
    'GET /api/v1/session': () => Response.json(session),
    'POST /api/v1/users': () => {
      session = admin
      return Response.json(
        {
          created_at: '2026-10-10T12:00:00Z',
          id: 1,
          role: 'admin',
          updated_at: '2026-10-10T12:00:00Z',
          username: 'ada',
        },
        { status: 201 },
      )
    },
  })
  const onAuthenticated = vi.fn()
  const user = userEvent.setup()
  const { container } = renderApp(<LoginPage onAuthenticated={onAuthenticated} />, {
    session: null,
  })

  // No key is asked for: the setup code from the log, then the administrator.
  expect(await screen.findByRole('heading', { name: 'Create administrator' })).toBeInTheDocument()
  const code = screen.getByLabelText('Setup code')
  expect(screen.getAllByRole('textbox')[0]).toBe(code)
  expect(code).toHaveAccessibleDescription(
    "Printed in Solarr's log when it starts without an administrator.",
  )
  // And says why it is urgent: until then anyone with the code can.
  expect(
    screen.getByText(/Create the administrator now: until one exists, anyone with the setup code/),
  ).toBeInTheDocument()
  expect(screen.queryByLabelText('API key')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Sign in' })).toBeNull()
  expect(onAuthenticated).not.toHaveBeenCalled()
  await expectNoAccessibilityViolations(container)

  await user.type(screen.getByLabelText('Username'), 'ada')
  await user.type(screen.getByLabelText('Password'), 'correct horse')
  await user.type(screen.getByLabelText('Confirm password'), 'correct hose')
  await user.click(screen.getByRole('button', { name: 'Create administrator' }))
  expect(await screen.findByText('The passwords do not match.')).toBeInTheDocument()
  expect(screen.getByLabelText('Setup code')).toHaveAccessibleDescription(
    /Enter the setup code from Solarr's log\./,
  )
  expect(posted(requests, '/api/v1/users')).toHaveLength(0)

  await user.type(screen.getByLabelText('Setup code'), ' abcd-efgh-jkmn ')

  await user.clear(screen.getByLabelText('Confirm password'))
  await user.type(screen.getByLabelText('Confirm password'), 'correct horse')
  await user.click(screen.getByRole('button', { name: 'Create administrator' }))

  await vi.waitFor(() => expect(onAuthenticated).toHaveBeenCalledTimes(1))
  const created = posted(requests, '/api/v1/users')
  expect(created).toHaveLength(1)
  expect(await created[0]?.json()).toEqual({
    password: 'correct horse',
    role: 'admin',
    setup_code: 'abcd-efgh-jkmn',
    username: 'ada',
  })
  expect(posted(requests, '/api/v1/session')).toHaveLength(0)
})

test('setup refused because someone else created the first account says so, over the password form', async () => {
  let session: object = { ...signedOut, setup_required: true }
  stubHost({
    'GET /api/v1/session': () => Response.json(session),
    'POST /api/v1/users': () => {
      // The other visitor won the race inside the host's write.
      session = signedOut
      return Response.json({ detail: 'this host already has an account' }, { status: 403 })
    },
  })
  const user = userEvent.setup()
  renderApp(<LoginPage onAuthenticated={vi.fn()} />, { session: null })

  expect(await screen.findByRole('heading', { name: 'Create administrator' })).toBeInTheDocument()
  await user.type(screen.getByLabelText('Setup code'), 'ABCD-EFGH-JKMN')
  await user.type(screen.getByLabelText('Username'), 'ada')
  await user.type(screen.getByLabelText('Password'), 'correct horse')
  await user.type(screen.getByLabelText('Confirm password'), 'correct horse')
  await user.click(screen.getByRole('button', { name: 'Create administrator' }))

  expect(
    await screen.findByText(
      'An account already exists on this host. Sign in with a username and password.',
    ),
  ).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument()
})

test('a wrong setup code is said on the code field, and the form stays', async () => {
  stubHost({
    'GET /api/v1/session': () => Response.json({ ...signedOut, setup_required: true }),
    'POST /api/v1/users': () =>
      Response.json(
        { detail: "the setup code is missing or wrong; copy it from Solarr's log" },
        { status: 403 },
      ),
  })
  const onAuthenticated = vi.fn()
  const user = userEvent.setup()
  const { container } = renderApp(<LoginPage onAuthenticated={onAuthenticated} />, {
    session: null,
  })

  expect(await screen.findByRole('heading', { name: 'Create administrator' })).toBeInTheDocument()
  await user.type(screen.getByLabelText('Setup code'), 'AAAA-AAAA-AAAA')
  await user.type(screen.getByLabelText('Username'), 'ada')
  await user.type(screen.getByLabelText('Password'), 'correct horse')
  await user.type(screen.getByLabelText('Confirm password'), 'correct horse')
  await user.click(screen.getByRole('button', { name: 'Create administrator' }))

  const code = screen.getByLabelText('Setup code')
  await vi.waitFor(() =>
    expect(code).toHaveAccessibleDescription(
      /That setup code is not right\. Copy it from Solarr's latest start in the log\./,
    ),
  )
  expect(code).toHaveAttribute('aria-invalid', 'true')
  expect(screen.queryByRole('alert')).toBeNull()
  expect(screen.getByLabelText('Username')).toHaveValue('ada')
  expect(onAuthenticated).not.toHaveBeenCalled()
  await expectNoAccessibilityViolations(container)

  // Typing a new code clears the complaint.
  await user.type(code, 'B')
  expect(code).not.toHaveAttribute('aria-invalid', 'true')
})

const externalOption = {
  name: 'Home Jellyfin',
  plugin_display_name: 'Jellyfin',
  server_key: 'jf',
  supports_quick_connect: true,
}

test('switches between Jellyfin and Solarr account sign-in and explains unreachable / collision errors', async () => {
  let mode: 'unreachable' | 'collision' | 'ok' = 'unreachable'
  const requests = stubHost({
    'GET /api/v1/session': () =>
      Response.json({ ...signedOut, external_sign_in: [externalOption] }),
    'POST /api/v1/session': () => {
      if (mode === 'unreachable') {
        return Response.json(
          {
            detail: { code: 'auth_server_unreachable', message: 'Could not reach Home Jellyfin.' },
          },
          { status: 503 },
        )
      }
      if (mode === 'collision') {
        return Response.json(
          { detail: { code: 'username_taken', message: 'Already exists.' } },
          { status: 409 },
        )
      }
      return Response.json({
        ...admin,
        user: {
          auth_server_name: 'Home Jellyfin',
          auth_source: 'external',
          id: 2,
          role: 'requester',
          username: 'alice',
        },
      })
    },
  })
  const onAuthenticated = vi.fn()
  const user = userEvent.setup()
  const { container } = renderApp(<LoginPage onAuthenticated={onAuthenticated} />, {
    session: null,
  })

  expect(await screen.findByRole('radio', { name: 'Jellyfin' })).toBeChecked()
  expect(screen.getByRole('radio', { name: 'Solarr account' })).not.toBeChecked()
  expect(screen.getByText('Sign in with your Home Jellyfin account.')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)

  await user.type(screen.getByLabelText('Username'), 'alice')
  await user.type(screen.getByLabelText('Password'), 'jf-pw')
  await user.click(screen.getByRole('button', { name: 'Sign in' }))

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Could not reach Home Jellyfin to check your sign-in. Try again later.',
  )
  expect(await posted(requests, '/api/v1/session')[0]?.json()).toEqual({
    password: 'jf-pw',
    server_key: 'jf',
    username: 'alice',
  })

  mode = 'collision'
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'An account with this name already exists in Solarr. Sign in with your Solarr account instead, or ask your admin.',
  )

  // Switching to Solarr account hides Quick Connect and sends no server_key.
  await user.click(screen.getByRole('radio', { name: 'Solarr account' }))
  expect(screen.getByText('Sign in with your Solarr account.')).toBeInTheDocument()
  expect(
    screen.queryByRole('button', { name: 'Sign in with Quick Connect' }),
  ).not.toBeInTheDocument()

  await user.click(screen.getByRole('radio', { name: 'Jellyfin' }))
  await user.type(screen.getByLabelText('Username'), 'alice')
  await user.type(screen.getByLabelText('Password'), 'jf-pw')
  mode = 'ok'
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  await vi.waitFor(() => expect(onAuthenticated).toHaveBeenCalledTimes(1))
})

test('Quick Connect shows the code, polls until authenticated, and signs in', async () => {
  let polls = 0
  stubHost({
    'GET /api/v1/session': () =>
      Response.json({ ...signedOut, external_sign_in: [externalOption] }),
    'POST /api/v1/session/quick-connect': () =>
      Response.json({ challenge_id: 'ch-1', code: '482910', expires_in: 600 }),
    'POST /api/v1/session/quick-connect/poll': () => {
      polls += 1
      if (polls === 1) return Response.json({ session: null, status: 'pending' })
      return Response.json({
        session: {
          ...admin,
          user: {
            auth_server_name: 'Home Jellyfin',
            auth_source: 'external',
            id: 2,
            role: 'requester',
            username: 'alice',
          },
        },
        status: 'authenticated',
      })
    },
  })
  const onAuthenticated = vi.fn()
  const user = userEvent.setup()
  renderApp(<LoginPage onAuthenticated={onAuthenticated} />, { session: null })

  await user.click(await screen.findByRole('button', { name: 'Sign in with Quick Connect' }))
  expect(await screen.findByText('482910')).toBeInTheDocument()
  expect(screen.getByText('Waiting for approval…')).toBeInTheDocument()
  await vi.waitFor(() => expect(onAuthenticated).toHaveBeenCalledTimes(1), { timeout: 6000 })
  expect(polls).toBeGreaterThanOrEqual(2)
})
