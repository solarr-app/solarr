import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { UsersPage } from './users-page'

/**
 * Settings → Users (ADR-0054): an administrator lists, adds, re-roles, resets
 * and removes accounts, and the host's two rules a person can break here — a
 * taken username, the last administrator — come back as sentences saying what
 * to do, not as the host's own wording.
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
      const answer = answers[`${request.method} ${new URL(request.url).pathname}`]
      if (answer === undefined) return Promise.resolve(Response.json({}, { status: 404 }))
      return Promise.resolve(answer(request))
    }),
  )
  return requests
}

function sent(requests: readonly Request[], method: string, path: string): Request[] {
  return requests.filter(
    (request) => request.method === method && new URL(request.url).pathname === path,
  )
}

function account(id: number, username: string, role: string) {
  return {
    created_at: '2026-10-01T09:00:00Z',
    id,
    role,
    updated_at: '2026-10-01T09:00:00Z',
    username,
  }
}

const ada = account(1, 'ada', 'admin')
const bob = account(2, 'bob', 'viewer')
const adminSession = {
  authenticated: true,
  permissions: ['library.manage', 'library.read', 'settings.manage', 'users.manage'],
  principal: 'user',
  requests_enabled: true,
  setup_required: false,
  shows_requests: false,
  user: { id: 1, role: 'admin', username: 'ada' },
}

function renderUsers() {
  return renderApp(<UsersPage />, {
    initialPath: '/settings/users',
    session: sessionFor('admin', 'ada'),
  })
}

test('lists accounts with their roles and marks the reader’s own', async () => {
  stubHost({ 'GET /api/v1/users': () => Response.json([ada, bob]) })
  const { container } = renderUsers()

  const table = await screen.findByTestId('users')
  expect(table).toHaveTextContent('ada')
  expect(table).toHaveTextContent('bob')
  expect(screen.getByText('2 accounts')).toBeInTheDocument()
  const own = within(table).getByText('ada').closest('tr')
  expect(own).not.toBeNull()
  expect(within(own as HTMLElement).getByText('You')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('adds a viewer by default, and a taken username is said as such', async () => {
  let taken = false
  const requests = stubHost({
    'GET /api/v1/users': () => Response.json(taken ? [ada, account(3, 'cy', 'viewer')] : [ada]),
    'POST /api/v1/users': () => {
      if (taken) {
        return Response.json(
          { detail: 'an account with this username already exists' },
          { status: 409 },
        )
      }
      taken = true
      return Response.json(account(3, 'cy', 'viewer'), { status: 201 })
    },
  })
  const user = userEvent.setup()
  renderUsers()

  await screen.findByTestId('users')
  await user.click(screen.getByRole('button', { name: 'Add a user' }))
  let dialog = await screen.findByRole('dialog', { name: 'Add a user' })
  expect(within(dialog).getByRole('radio', { name: 'Viewer' })).toBeChecked()
  await expectNoAccessibilityViolations(dialog)

  await user.type(within(dialog).getByLabelText('Username'), 'cy')
  await user.type(within(dialog).getByLabelText('Password'), 'long enough')
  await user.type(within(dialog).getByLabelText('Confirm password'), 'long enough')
  await user.click(within(dialog).getByRole('button', { name: 'Add a user' }))

  expect(await screen.findByText('Added cy.')).toBeInTheDocument()
  expect(await sent(requests, 'POST', '/api/v1/users')[0]?.json()).toEqual({
    password: 'long enough',
    role: 'viewer',
    username: 'cy',
  })
  expect(await screen.findByText('2 accounts')).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Add a user' }))
  dialog = await screen.findByRole('dialog', { name: 'Add a user' })
  await user.type(within(dialog).getByLabelText('Username'), 'cy')
  await user.type(within(dialog).getByLabelText('Password'), 'long enough')
  await user.type(within(dialog).getByLabelText('Confirm password'), 'long enough')
  await user.click(within(dialog).getByRole('button', { name: 'Add a user' }))

  expect(
    await within(dialog).findByText('An account with that username already exists.'),
  ).toBeInTheDocument()
  expect(screen.getByRole('dialog', { name: 'Add a user' })).toBeInTheDocument()
})

test('a short or mismatched new password is refused before anything is sent', async () => {
  const requests = stubHost({ 'GET /api/v1/users': () => Response.json([ada]) })
  const user = userEvent.setup()
  renderUsers()

  await screen.findByTestId('users')
  await user.click(screen.getByRole('button', { name: 'Add a user' }))
  const dialog = await screen.findByRole('dialog', { name: 'Add a user' })
  await user.type(within(dialog).getByLabelText('Username'), 'cy')
  await user.type(within(dialog).getByLabelText('Password'), 'short')
  await user.type(within(dialog).getByLabelText('Confirm password'), 'shirt')
  await user.click(within(dialog).getByRole('button', { name: 'Add a user' }))

  expect(await within(dialog).findByText('Use at least 8 characters.')).toBeInTheDocument()
  expect(within(dialog).getByText('The passwords do not match.')).toBeInTheDocument()
  expect(sent(requests, 'POST', '/api/v1/users')).toHaveLength(0)
})

test('changing a role takes effect at once, and the last admin is explained', async () => {
  let users = [ada, bob]
  const requests = stubHost({
    'GET /api/v1/session': () => Response.json(adminSession),
    'GET /api/v1/users': () => Response.json(users),
    'PUT /api/v1/users/2': async (request) => {
      const body = (await request.json()) as { role: string }
      users = [ada, { ...bob, role: body.role }]
      return Response.json(users[1])
    },
    'PUT /api/v1/users/1': () =>
      Response.json({ detail: 'the last admin cannot be demoted' }, { status: 409 }),
  })
  const user = userEvent.setup()
  renderUsers()

  await screen.findByTestId('users')
  await user.click(screen.getByRole('button', { name: /Role for bob/ }))
  await user.click(await screen.findByRole('option', { name: 'Editor' }))
  expect(await screen.findByText('bob is now Editor.')).toBeInTheDocument()
  expect(await sent(requests, 'PUT', '/api/v1/users/2')[0]?.json()).toEqual({ role: 'editor' })

  await user.click(screen.getByRole('button', { name: /Role for ada/ }))
  await user.click(await screen.findByRole('option', { name: 'Viewer' }))
  expect(
    await screen.findByText('This is the last admin. Make another account an admin first.'),
  ).toBeInTheDocument()
  expect(screen.getByText('Role not changed for ada')).toBeInTheDocument()
})

test('a role picker is not disabled while its change is saved', async () => {
  // The choice returns focus to the picker; disabled, it would drop it.
  let release: () => void = () => undefined
  const requests = stubHost({
    'GET /api/v1/session': () => Response.json(adminSession),
    'GET /api/v1/users': () => Response.json([ada, bob]),
    'PUT /api/v1/users/2': async () => {
      await new Promise<void>((resolve) => {
        release = resolve
      })
      return Response.json({ ...bob, role: 'editor' })
    },
  })
  const user = userEvent.setup()
  renderUsers()

  await screen.findByTestId('users')
  await user.click(screen.getByRole('button', { name: /Role for bob/ }))
  await user.click(await screen.findByRole('option', { name: 'Editor' }))
  await waitFor(() => expect(screen.getByRole('button', { name: /Role for bob/ })).toHaveFocus())
  expect(screen.getByRole('button', { name: /Role for bob/ })).toBeEnabled()
  // A second choice while the first is out is not a second, racing write.
  await user.click(screen.getByRole('button', { name: /Role for bob/ }))
  await user.click(await screen.findByRole('option', { name: 'Admin' }))
  expect(sent(requests, 'PUT', '/api/v1/users/2')).toHaveLength(1)
  release()
  expect(await screen.findByText('bob is now Editor.')).toBeInTheDocument()
})

test('resetting a password sends only the password', async () => {
  const requests = stubHost({
    'GET /api/v1/session': () => Response.json(adminSession),
    'GET /api/v1/users': () => Response.json([ada, bob]),
    'PUT /api/v1/users/2': () => Response.json(bob),
  })
  const user = userEvent.setup()
  renderUsers()

  await user.click(await screen.findByRole('button', { name: 'Reset password for bob' }))
  const dialog = await screen.findByRole('dialog', { name: 'Reset password for bob' })
  await user.type(within(dialog).getByLabelText('New password'), 'fresh password')
  await user.type(within(dialog).getByLabelText('Confirm password'), 'fresh password')
  await user.click(within(dialog).getByRole('button', { name: 'Set password' }))

  expect(await screen.findByText('Password set for bob.')).toBeInTheDocument()
  expect(await sent(requests, 'PUT', '/api/v1/users/2')[0]?.json()).toEqual({
    password: 'fresh password',
  })
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
})

test('removal asks first, and the last admin cannot be removed', async () => {
  let users = [ada, bob]
  const requests = stubHost({
    'GET /api/v1/users': () => Response.json(users),
    'DELETE /api/v1/users/2': () => {
      users = [ada]
      return new Response(null, { status: 204 })
    },
    'DELETE /api/v1/users/1': () =>
      Response.json({ detail: 'the last admin cannot be removed' }, { status: 409 }),
  })
  const user = userEvent.setup()
  renderUsers()

  await user.click(await screen.findByRole('button', { name: 'More actions for bob' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Remove' }))
  let dialog = await screen.findByRole('dialog', { name: 'Remove bob?' })
  expect(sent(requests, 'DELETE', '/api/v1/users/2')).toHaveLength(0)
  await user.click(within(dialog).getByRole('button', { name: 'Remove user' }))

  expect(await screen.findByText('Removed bob.')).toBeInTheDocument()
  await waitFor(() => expect(screen.getByText('1 account')).toBeInTheDocument())

  await user.click(screen.getByRole('button', { name: 'More actions for ada' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Remove' }))
  dialog = await screen.findByRole('dialog', { name: 'Remove ada?' })
  expect(
    within(dialog).getByText('This is your own account. Removing it signs you out.'),
  ).toBeInTheDocument()
  await user.click(within(dialog).getByRole('button', { name: 'Remove user' }))

  expect(
    await screen.findByText('This is the last admin. Make another account an admin first.'),
  ).toBeInTheDocument()
})

test('a role without users.manage is told so and the accounts are never asked for', async () => {
  const requests = stubHost({ 'GET /api/v1/users': () => Response.json([ada]) })
  renderApp(<UsersPage />, { initialPath: '/settings/users', session: sessionFor('editor') })

  expect(await screen.findByText("Your role can't do this")).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Add a user' })).not.toBeInTheDocument()
  expect(sent(requests, 'GET', '/api/v1/users')).toHaveLength(0)
})

test('removing one’s own account reads the session again, not the list it can no longer read', async () => {
  const requests = stubHost({
    'DELETE /api/v1/users/1': () => new Response(null, { status: 204 }),
    'GET /api/v1/session': () =>
      Response.json({ ...adminSession, authenticated: false, permissions: [], user: null }),
    'GET /api/v1/users': () => Response.json([ada, bob]),
  })
  const user = userEvent.setup()
  renderUsers()

  await user.click(await screen.findByRole('button', { name: 'More actions for ada' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Remove' }))
  const dialog = await screen.findByRole('dialog', { name: 'Remove ada?' })
  const listReads = sent(requests, 'GET', '/api/v1/users').length
  await user.click(within(dialog).getByRole('button', { name: 'Remove user' }))

  await waitFor(() => expect(sent(requests, 'GET', '/api/v1/session')).toHaveLength(1))
  expect(sent(requests, 'GET', '/api/v1/users')).toHaveLength(listReads)
})

test('a password is measured in characters, as the host measures it', async () => {
  // Seven emoji are fourteen UTF-16 units but seven characters: too short.
  const requests = stubHost({ 'GET /api/v1/users': () => Response.json([ada]) })
  const user = userEvent.setup()
  renderUsers()

  await screen.findByTestId('users')
  await user.click(screen.getByRole('button', { name: 'Add a user' }))
  const dialog = await screen.findByRole('dialog', { name: 'Add a user' })
  await user.type(within(dialog).getByLabelText('Username'), 'cy')
  await user.type(within(dialog).getByLabelText('Password'), '🔑🔑🔑🔑🔑🔑🔑')
  await user.type(within(dialog).getByLabelText('Confirm password'), '🔑🔑🔑🔑🔑🔑🔑')
  await user.click(within(dialog).getByRole('button', { name: 'Add a user' }))

  expect(await within(dialog).findByText('Use at least 8 characters.')).toBeInTheDocument()
  expect(sent(requests, 'POST', '/api/v1/users')).toHaveLength(0)
})

test('removing the last listed account moves focus to the one before it', async () => {
  // The ⋮ that removed an account goes with its row.
  let users = [ada, bob]
  stubHost({
    'GET /api/v1/users': () => Response.json(users),
    'DELETE /api/v1/users/2': () => {
      users = [ada]
      return new Response(null, { status: 204 })
    },
  })
  const user = userEvent.setup()
  renderUsers()

  await user.click(await screen.findByRole('button', { name: 'More actions for bob' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Remove' }))
  const dialog = await screen.findByRole('dialog', { name: 'Remove bob?' })
  await user.click(within(dialog).getByRole('button', { name: 'Remove user' }))

  await waitFor(() => expect(screen.getByText('1 account')).toBeInTheDocument())
  await waitFor(() =>
    expect(screen.getByRole('button', { name: 'Reset password for ada' })).toHaveFocus(),
  )
})

const unsetDefaults = [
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
    new_requester: { allowed: true, weekly_limit: 3 },
    variants: [],
    profile_key: null,
    root_folder_key: null,
    set_up: false,
  },
  {
    kind: 'audiobook',
    new_requester: { allowed: false, weekly_limit: 5 },
    variants: [],
    profile_key: null,
    root_folder_key: null,
    set_up: false,
  },
]

const configuredDefaults = unsetDefaults.map((entry) => ({
  ...entry,
  profile_key: 'hd',
  root_folder_key: '/media',
  set_up: true,
}))

test('add user offers Requester inheriting host defaults by default, omits requests when unchanged, and sends only customized kinds', async () => {
  const requests = stubHost({
    'GET /api/v1/requests/defaults': () => Response.json(unsetDefaults),
    'GET /api/v1/users': () => Response.json([ada]),
    'POST /api/v1/users': () =>
      Response.json(
        {
          ...account(3, 'mia', 'requester'),
          requests: [
            { allowed: true, inherited: false, kind: 'movie', weekly_limit: null },
            { allowed: true, inherited: true, kind: 'series', weekly_limit: 3 },
            { allowed: false, inherited: true, kind: 'audiobook', weekly_limit: 5 },
          ],
          uses_default_requests: false,
        },
        { status: 201 },
      ),
  })
  const user = userEvent.setup()
  renderUsers()

  await screen.findByTestId('users')
  await user.click(screen.getByRole('button', { name: 'Add a user' }))
  const dialog = await screen.findByRole('dialog', { name: 'Add a user' })

  // Each role has a summary; nothing is hidden from an admin, so no line says so.
  for (const roleName of ['Viewer', 'Editor', 'Admin', 'Requester']) {
    await user.click(within(dialog).getByRole('radio', { name: roleName }))
    expect(within(dialog).getByText('They can see')).toBeInTheDocument()
    expect(within(dialog).queryByText("They can't see") === null).toBe(roleName === 'Admin')
  }

  // Requester summary carries the spec's words.
  expect(
    within(dialog).getByText(
      'their own requests and dates, and whether a title they look up is available',
    ),
  ).toBeInTheDocument()
  expect(
    within(dialog).getByText(
      "your library as a list, folders, files, downloads, settings or other people's requests",
    ),
  ).toBeInTheDocument()

  // Every enabled media kind starts inheriting host defaults.
  const moviesDefault = within(dialog).getByRole('checkbox', {
    name: 'Use host default for Movies',
  })
  const tvDefault = within(dialog).getByRole('checkbox', { name: 'Use host default for TV' })
  const booksDefault = within(dialog).getByRole('checkbox', {
    name: 'Use host default for Audiobooks',
  })
  expect(moviesDefault).toBeChecked()
  expect(tvDefault).toBeChecked()
  expect(booksDefault).toBeChecked()
  expect(within(dialog).getByText(/Movies 5\/wk/)).toBeInTheDocument()
  expect(within(dialog).getByText(/TV 3 seasons\/wk/)).toBeInTheDocument()
  expect(within(dialog).getByText(/Audiobooks off/)).toBeInTheDocument()

  // Unset allowed types link to Settings → Household → Requests#destinations.
  const setupLink = within(dialog).getByRole('link', {
    name: /Settings.*Household.*Requests/i,
  })
  expect(setupLink).toHaveAttribute('href', '/settings/requests#destinations')

  // Switching only Movies to custom reveals its controls seeded from host defaults;
  // TV and Audiobooks stay inherited and are not materialized on submit.
  await user.click(moviesDefault)
  const moviesAllowed = within(dialog).getByRole('checkbox', { name: 'Allow Movies requests' })
  const moviesLimit = within(dialog).getByRole('spinbutton', { name: /Movies/i })
  const moviesNoLimit = within(dialog).getByRole('checkbox', { name: /No limit.*Movies/i })
  expect(moviesAllowed).toBeChecked()
  expect(moviesLimit).toHaveValue(5)
  expect(moviesLimit).toBeEnabled()
  await user.click(moviesNoLimit)
  expect(moviesLimit).toBeDisabled()

  await user.type(within(dialog).getByLabelText('Username'), 'mia')
  await user.type(within(dialog).getByLabelText('Password'), 'long enough')
  await user.type(within(dialog).getByLabelText('Confirm password'), 'long enough')
  await user.click(within(dialog).getByRole('button', { name: 'Add a user' }))

  expect(await screen.findByText('Added mia.')).toBeInTheDocument()
  expect(await sent(requests, 'POST', '/api/v1/users')[0]?.json()).toEqual({
    password: 'long enough',
    requests: [{ allowed: true, kind: 'movie', weekly_limit: null }],
    role: 'requester',
    username: 'mia',
  })
})

test('disabled media types are not listed in Requester allowances, and setup link hides when set up', async () => {
  stubHost({
    'GET /api/v1/requests/defaults': () => Response.json(configuredDefaults.slice(0, 2)),
    'GET /api/v1/users': () => Response.json([ada]),
  })
  const user = userEvent.setup()
  renderUsers()

  await screen.findByTestId('users')
  await user.click(screen.getByRole('button', { name: 'Add a user' }))
  const dialog = await screen.findByRole('dialog', { name: 'Add a user' })
  await user.click(within(dialog).getByRole('radio', { name: 'Requester' }))

  expect(
    within(dialog).getByRole('checkbox', { name: 'Use host default for Movies' }),
  ).toBeInTheDocument()
  expect(
    within(dialog).getByRole('checkbox', { name: 'Use host default for TV' }),
  ).toBeInTheDocument()
  expect(
    within(dialog).queryByRole('checkbox', { name: 'Use host default for Audiobooks' }),
  ).not.toBeInTheDocument()
  expect(
    within(dialog).queryByRole('link', { name: /Settings.*Household.*Requests/i }),
  ).not.toBeInTheDocument()
})

test('changing an existing user to Requester says that it signs them out and keeps host defaults without materializing rows', async () => {
  const requests = stubHost({
    'GET /api/v1/requests/defaults': () => Response.json(configuredDefaults.slice(0, 2)),
    'GET /api/v1/session': () => Response.json(adminSession),
    'GET /api/v1/users': () => Response.json([ada, bob]),
    'PUT /api/v1/users/2': async (request) => {
      const body = (await request.json()) as { role: string }
      return Response.json({ ...bob, role: body.role })
    },
  })
  const user = userEvent.setup()
  renderUsers()

  await screen.findByTestId('users')
  await user.click(screen.getByRole('button', { name: /Role for bob/ }))
  await user.click(await screen.findByRole('option', { name: 'Requester' }))

  const dialog = await screen.findByRole('dialog')
  expect(dialog).toHaveTextContent('signs them out')
  expect(
    within(dialog).getByRole('checkbox', { name: 'Use host default for Movies' }),
  ).toBeChecked()
  expect(within(dialog).getByRole('checkbox', { name: 'Use host default for TV' })).toBeChecked()

  // Nothing sent until confirmed.
  expect(sent(requests, 'PUT', '/api/v1/users/2')).toHaveLength(0)

  await user.click(within(dialog).getByRole('button', { name: /Save|Make Requester/i }))
  expect(await screen.findByText('bob is now Requester.')).toBeInTheDocument()
  expect(await sent(requests, 'PUT', '/api/v1/users/2')[0]?.json()).toEqual({
    role: 'requester',
  })
})

test('editing an existing Requester shows overrides vs inherited kinds, sends minimal diffs, and supports Reset all to defaults', async () => {
  const mia = {
    ...account(3, 'mia', 'requester'),
    requests: [
      { allowed: true, inherited: false, kind: 'movie', weekly_limit: null },
      { allowed: true, inherited: true, kind: 'series', weekly_limit: 3 },
    ],
    uses_default_requests: false,
  }
  const requests = stubHost({
    'GET /api/v1/requests/defaults': () => Response.json(configuredDefaults.slice(0, 2)),
    'GET /api/v1/session': () => Response.json(adminSession),
    'GET /api/v1/users': () => Response.json([ada, mia]),
    'PUT /api/v1/users/3': () => Response.json(mia),
  })
  const user = userEvent.setup()
  renderUsers()

  // Users table displays summary + Custom badge for mia.
  const table = await screen.findByTestId('users')
  expect(within(table).getByText(/Movies unlimited · TV 3 seasons\/wk/)).toBeInTheDocument()
  expect(within(table).getByText('Custom')).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'More actions for mia' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Edit requests' }))

  const dialog = await screen.findByRole('dialog', { name: 'Request limits for mia' })
  expect(dialog).not.toHaveTextContent('signs them out')
  expect(
    within(dialog).getByRole('checkbox', { name: 'Use host default for Movies' }),
  ).not.toBeChecked()
  expect(within(dialog).getByRole('checkbox', { name: 'Allow Movies requests' })).toBeChecked()
  expect(within(dialog).getByRole('checkbox', { name: /No limit.*Movies/i })).toBeChecked()
  expect(within(dialog).getByRole('spinbutton', { name: /Movies/i })).toBeDisabled()
  expect(within(dialog).getByRole('checkbox', { name: 'Use host default for TV' })).toBeChecked()

  // Reset Movies back to host default and switch TV to a custom override.
  await user.click(within(dialog).getByRole('checkbox', { name: 'Use host default for Movies' }))
  await user.click(within(dialog).getByRole('checkbox', { name: 'Use host default for TV' }))
  await user.click(within(dialog).getByRole('checkbox', { name: 'Allow TV requests' }))
  await user.click(within(dialog).getByRole('button', { name: 'Save' }))

  expect(await screen.findByText('Saved request limits for mia.')).toBeInTheDocument()
  expect(await sent(requests, 'PUT', '/api/v1/users/3')[0]?.json()).toEqual({
    requests: [{ allowed: false, kind: 'series', weekly_limit: 3 }],
    reset_request_kinds: ['movie'],
  })

  // Reopen and use "Reset all to defaults".
  await user.click(screen.getByRole('button', { name: 'More actions for mia' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Edit requests' }))
  const reopened = await screen.findByRole('dialog', { name: 'Request limits for mia' })
  await user.click(within(reopened).getByRole('button', { name: 'Reset all to defaults' }))
  await waitFor(() => expect(sent(requests, 'PUT', '/api/v1/users/3')).toHaveLength(2))
  expect(await sent(requests, 'PUT', '/api/v1/users/3')[1]?.json()).toEqual({
    reset_all_requests: true,
  })
})

test('the Requester form shows what the host says a new Requester starts with', async () => {
  stubHost({
    'GET /api/v1/requests/defaults': () =>
      Response.json([{ ...unsetDefaults[0], new_requester: { allowed: false, weekly_limit: 9 } }]),
    'GET /api/v1/users': () => Response.json([ada]),
  })
  const user = userEvent.setup()
  renderUsers()
  await screen.findByTestId('users')
  await user.click(screen.getByRole('button', { name: 'Add a user' }))
  const dialog = await screen.findByRole('dialog')
  await user.click(within(dialog).getByRole('radio', { name: 'Requester' }))

  const useDefault = await within(dialog).findByRole('checkbox', {
    name: 'Use host default for Movies',
  })
  expect(useDefault).toBeChecked()
  expect(within(dialog).getByText(/Movies off/)).toBeInTheDocument()

  await user.click(useDefault)
  expect(within(dialog).getByRole('checkbox', { name: 'Allow Movies requests' })).not.toBeChecked()
  expect(within(dialog).getByRole('spinbutton', { name: /Movies/ })).toHaveValue(9)
})

test('the Requester form says it is loading or failed, and cannot be submitted then', async () => {
  let fail = () => {}
  const held = new Promise<Response>((resolve) => {
    fail = () => resolve(Response.json({ detail: 'the host said no' }, { status: 500 }))
  })
  let answer: () => Response | Promise<Response> = () => held
  const requests = stubHost({
    'GET /api/v1/requests/defaults': () => answer(),
    'GET /api/v1/users': () => Response.json([ada, bob]),
  })
  const user = userEvent.setup()
  renderUsers()
  await screen.findByTestId('users')
  await user.click(screen.getByRole('button', { name: 'Add a user' }))
  const dialog = await screen.findByRole('dialog')
  const submit = within(dialog).getByRole('button', { name: 'Add a user' })
  expect(submit).toBeEnabled()
  await user.click(within(dialog).getByRole('radio', { name: 'Requester' }))

  expect(within(dialog).getByText(/Media types a Requester can be given/)).toBeInTheDocument()
  expect(submit).toBeDisabled()
  fail()
  expect(await within(dialog).findByRole('alert')).toHaveTextContent('the host said no')
  expect(submit).toBeDisabled()
  await user.type(within(dialog).getByLabelText('Username'), 'mia')
  await user.type(within(dialog).getByLabelText('Password'), 'long enough')
  await user.type(within(dialog).getByLabelText('Confirm password'), 'long enough{Enter}')
  expect(sent(requests, 'POST', '/api/v1/users')).toHaveLength(0)

  answer = () => Response.json(unsetDefaults)
  await user.click(within(dialog).getByRole('button', { name: /again|retry/i }))
  expect(
    await within(dialog).findByRole('checkbox', { name: 'Use host default for Movies' }),
  ).toBeChecked()
  expect(submit).toBeEnabled()
})

test('a weekly limit the host would refuse is refused in the form', async () => {
  const requests = stubHost({
    'GET /api/v1/requests/defaults': () => Response.json(configuredDefaults),
    'GET /api/v1/users': () => Response.json([ada, bob]),
    'PUT /api/v1/users/2': () => Response.json(bob),
  })
  const user = userEvent.setup()
  renderUsers()
  await screen.findByTestId('users')
  await user.click(screen.getByRole('button', { name: /Role for bob/ }))
  await user.click(await screen.findByRole('option', { name: 'Requester' }))
  const dialog = await screen.findByRole('dialog')
  await user.click(
    await within(dialog).findByRole('checkbox', { name: 'Use host default for Movies' }),
  )
  const limit = await within(dialog).findByRole('spinbutton', { name: /Movies/ })
  const save = within(dialog).getByRole('button', { name: 'Make Requester' })
  const problem = 'Enter a whole number from 1 to 2147483647, or tick No limit.'

  for (const wrong of ['0', '2147483648', '1.5']) {
    await user.clear(limit)
    await user.type(limit, wrong)
    await user.click(save)
    expect(within(dialog).getByText(problem)).toBeInTheDocument()
    expect(limit).toHaveAccessibleDescription(problem)
  }
  expect(sent(requests, 'PUT', '/api/v1/users/2')).toHaveLength(0)

  await user.clear(limit)
  await user.type(limit, '2147483647')
  expect(within(dialog).queryByText(problem)).not.toBeInTheDocument()
  await user.click(save)
  await waitFor(() => expect(sent(requests, 'PUT', '/api/v1/users/2')).toHaveLength(1))
})

test('one season a week is said in the singular', async () => {
  stubHost({
    'GET /api/v1/requests/defaults': () => Response.json(configuredDefaults),
    'GET /api/v1/users': () => Response.json([ada]),
  })
  const user = userEvent.setup()
  renderUsers()
  await screen.findByTestId('users')
  await user.click(screen.getByRole('button', { name: 'Add a user' }))
  const dialog = await screen.findByRole('dialog')
  await user.click(within(dialog).getByRole('radio', { name: 'Requester' }))
  await user.click(await within(dialog).findByRole('checkbox', { name: 'Use host default for TV' }))
  const limit = await within(dialog).findByRole('spinbutton', { name: 'Seasons a week for TV' })

  expect(within(dialog).getByText('seasons a week')).toBeInTheDocument()
  await user.clear(limit)
  await user.type(limit, '1')
  expect(within(dialog).getByText('season a week')).toBeInTheDocument()
})

test('cancelling the dialog the role picker opened keeps the role and gives focus back', async () => {
  const requests = stubHost({
    'GET /api/v1/requests/defaults': () => Response.json(configuredDefaults),
    'GET /api/v1/users': () => Response.json([ada, bob]),
  })
  const user = userEvent.setup()
  renderUsers()
  await screen.findByTestId('users')
  const picker = screen.getByRole('button', { name: /Role for bob/ })

  for (const close of ['Cancel', 'Escape']) {
    await user.click(picker)
    await user.click(await screen.findByRole('option', { name: 'Requester' }))
    const dialog = await screen.findByRole('dialog')
    if (close === 'Escape') await user.keyboard('{Escape}')
    else await user.click(within(dialog).getByRole('button', { name: close }))

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(picker).toHaveTextContent('Viewer')
    await waitFor(() => expect(picker).toHaveFocus())
  }
  expect(sent(requests, 'PUT', '/api/v1/users/2')).toHaveLength(0)
})

test('the edit dialog gives focus back to the row’s menu, in keyboard order inside', async () => {
  const mia = {
    ...account(3, 'mia', 'requester'),
    requests: [{ allowed: true, inherited: false, kind: 'movie', weekly_limit: 5 }],
    uses_default_requests: false,
  }
  stubHost({
    'GET /api/v1/requests/defaults': () => Response.json(configuredDefaults.slice(0, 1)),
    'GET /api/v1/users': () => Response.json([ada, mia]),
  })
  const user = userEvent.setup()
  renderUsers()
  const more = await screen.findByRole('button', { name: 'More actions for mia' })
  await user.click(more)
  await user.click(await screen.findByRole('menuitem', { name: 'Edit requests' }))
  const dialog = await screen.findByRole('dialog')
  const movies = await within(dialog).findByRole('checkbox', { name: 'Allow Movies requests' })

  movies.focus()
  await user.tab()
  expect(within(dialog).getByRole('spinbutton', { name: /Movies/ })).toHaveFocus()
  await user.tab()
  expect(within(dialog).getByRole('checkbox', { name: 'No limit for Movies' })).toHaveFocus()
  await user.tab()
  expect(within(dialog).getByRole('button', { name: 'Save' })).toHaveFocus()
  await user.tab()
  expect(within(dialog).getByRole('button', { name: 'Reset all to defaults' })).toHaveFocus()

  await user.keyboard('{Escape}')
  await waitFor(() => expect(more).toHaveFocus())
})

test('adding and removing an account reads the session again', async () => {
  const requests = stubHost({
    'DELETE /api/v1/users/2': () => Response.json({ id: 2, removed: true }),
    'GET /api/v1/requests/defaults': () => Response.json(configuredDefaults),
    'GET /api/v1/session': () => Response.json(adminSession),
    'GET /api/v1/users': () => Response.json([ada, bob]),
    'POST /api/v1/users': () => Response.json(account(3, 'mia', 'viewer'), { status: 201 }),
  })
  const user = userEvent.setup()
  renderUsers()
  await screen.findByTestId('users')
  const reads = () => sent(requests, 'GET', '/api/v1/session').length

  const before = reads()
  await user.click(screen.getByRole('button', { name: 'Add a user' }))
  const dialog = await screen.findByRole('dialog')
  await user.type(within(dialog).getByLabelText('Username'), 'mia')
  await user.type(within(dialog).getByLabelText('Password'), 'long enough')
  await user.type(within(dialog).getByLabelText('Confirm password'), 'long enough')
  await user.click(within(dialog).getByRole('button', { name: 'Add a user' }))
  await waitFor(() => expect(reads()).toBeGreaterThan(before))

  const added = reads()
  await user.click(screen.getByRole('button', { name: 'More actions for bob' }))
  await user.click(await screen.findByRole('menuitem', { name: /Remove/ }))
  await user.click(await screen.findByRole('button', { name: /^Remove/ }))
  await waitFor(() => expect(reads()).toBeGreaterThan(added))
})

test('someone who was a Requester before starts from what was kept, not from the defaults', async () => {
  const eve = {
    ...account(2, 'eve', 'viewer'),
    requests: [
      { allowed: false, inherited: false, kind: 'movie', weekly_limit: 5 },
      { allowed: true, inherited: false, kind: 'series', weekly_limit: null },
      { allowed: false, inherited: true, kind: 'audiobook', weekly_limit: 5 },
    ],
    uses_default_requests: false,
  }
  const requests = stubHost({
    'GET /api/v1/requests/defaults': () => Response.json(configuredDefaults),
    'GET /api/v1/session': () => Response.json(adminSession),
    'GET /api/v1/users': () => Response.json([ada, eve]),
    'PUT /api/v1/users/2': () => Response.json(eve),
  })
  const user = userEvent.setup()
  renderUsers()
  await screen.findByTestId('users')
  await user.click(screen.getByRole('button', { name: /Role for eve/ }))
  await user.click(await screen.findByRole('option', { name: 'Requester' }))
  const dialog = await screen.findByRole('dialog')

  const group = await within(dialog).findByRole('group', { name: 'Can request' })
  expect(
    within(group).getByRole('checkbox', { name: 'Use host default for Movies' }),
  ).not.toBeChecked()
  expect(within(group).getByRole('checkbox', { name: 'Allow Movies requests' })).not.toBeChecked()
  expect(within(group).getByRole('checkbox', { name: 'Use host default for TV' })).not.toBeChecked()
  expect(within(group).getByRole('checkbox', { name: 'Allow TV requests' })).toBeChecked()
  expect(within(group).getByRole('checkbox', { name: 'No limit for TV' })).toBeChecked()
  expect(
    within(group).getByRole('checkbox', { name: 'Use host default for Audiobooks' }),
  ).toBeChecked()

  await user.click(within(dialog).getByRole('button', { name: 'Make Requester' }))
  await waitFor(() => expect(sent(requests, 'PUT', '/api/v1/users/2')).toHaveLength(1))
  // No overrides were modified, so only the role change is sent (stored rows are preserved).
  expect(await sent(requests, 'PUT', '/api/v1/users/2')[0]?.json()).toEqual({
    role: 'requester',
  })
})

test('a failure to save limits is not called a role change', async () => {
  const mia = {
    ...account(3, 'mia', 'requester'),
    requests: [{ allowed: true, inherited: true, kind: 'movie', weekly_limit: 5 }],
    uses_default_requests: true,
  }
  stubHost({
    'GET /api/v1/requests/defaults': () => Response.json(configuredDefaults),
    'GET /api/v1/users': () => Response.json([ada, mia]),
    'PUT /api/v1/users/3': () => Response.json({ detail: 'the host said no' }, { status: 500 }),
  })
  const user = userEvent.setup()
  renderUsers()
  await user.click(await screen.findByRole('button', { name: 'More actions for mia' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Edit requests' }))
  const dialog = await screen.findByRole('dialog')
  await user.click(
    await within(dialog).findByRole('checkbox', { name: 'Use host default for Movies' }),
  )
  await user.click(within(dialog).getByRole('button', { name: 'Save' }))

  expect(await within(dialog).findByText('Request limits not saved for mia')).toBeInTheDocument()
  expect(within(dialog).queryByText(/Role not changed/)).not.toBeInTheDocument()
})

test('bulk-selecting Requesters supports 3-state limit edits and Reset to host defaults', async () => {
  const alex = {
    ...account(3, 'alex', 'requester'),
    requests: [
      { allowed: true, inherited: true, kind: 'movie', weekly_limit: 5 },
      { allowed: true, inherited: true, kind: 'series', weekly_limit: 3 },
    ],
    uses_default_requests: true,
  }
  const sam = {
    ...account(4, 'sam', 'requester'),
    requests: [
      { allowed: true, inherited: false, kind: 'movie', weekly_limit: 10 },
      { allowed: true, inherited: false, kind: 'series', weekly_limit: null },
    ],
    uses_default_requests: false,
  }
  const requests = stubHost({
    'GET /api/v1/requests/defaults': () => Response.json(configuredDefaults.slice(0, 2)),
    'GET /api/v1/users': () => Response.json([ada, bob, alex, sam]),
    'POST /api/v1/users/bulk-requests': async (request) => {
      const body = (await request.json()) as { user_ids: number[] }
      const byId = new Map([
        [alex.id, alex],
        [sam.id, sam],
      ])
      return Response.json(body.user_ids.map((id) => byId.get(id)).filter(Boolean))
    },
  })
  const user = userEvent.setup()
  const { container } = renderUsers()

  await screen.findByTestId('users')
  // Only Requesters get selection checkboxes; admins and viewers do not.
  expect(screen.queryByRole('checkbox', { name: 'Select ada' })).toBeNull()
  expect(screen.queryByRole('checkbox', { name: 'Select bob' })).toBeNull()
  expect(screen.getByRole('checkbox', { name: 'Select alex' })).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: 'Select sam' })).toBeInTheDocument()

  // Select all Requesters opens the sticky SelectionToolbar.
  await user.click(screen.getByRole('checkbox', { name: 'Select all Requesters' }))
  expect(screen.getByText('2 Requesters selected')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)

  // Open 3-state bulk edit dialog: Movies -> Custom (8/wk), TV -> Host default.
  await user.click(screen.getByRole('button', { name: 'Set limits…' }))
  const dialog = await screen.findByRole('dialog', { name: 'Edit request limits' })
  await user.click(within(dialog).getByRole('button', { name: /Change for Movies/ }))
  await user.click(await screen.findByRole('option', { name: 'Set custom limit' }))
  const moviesLimit = within(dialog).getByRole('spinbutton', { name: /Movies/ })
  await user.clear(moviesLimit)
  await user.type(moviesLimit, '8')
  await user.click(within(dialog).getByRole('button', { name: /Change for TV/ }))
  await user.click(await screen.findByRole('option', { name: 'Use host default' }))
  await user.click(within(dialog).getByRole('button', { name: 'Update 2 Requesters' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/users/bulk-requests')).toHaveLength(1))
  expect(await sent(requests, 'POST', '/api/v1/users/bulk-requests')[0]?.json()).toEqual({
    requests: [{ allowed: true, kind: 'movie', weekly_limit: 8 }],
    reset_request_kinds: ['series'],
    user_ids: [3, 4],
  })
  expect(await screen.findByText('Updated limits for 2 Requesters.')).toBeInTheDocument()

  // Re-select sam and reset to host defaults via confirmation dialog.
  await user.click(screen.getByRole('checkbox', { name: 'Select sam' }))
  await user.click(screen.getByRole('button', { name: 'Reset to host defaults' }))
  const confirmDialog = await screen.findByRole('dialog', {
    name: 'Reset 1 Requester to host defaults?',
  })
  await user.click(within(confirmDialog).getByRole('button', { name: 'Reset 1 Requester' }))
  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/users/bulk-requests')).toHaveLength(2))
  expect(await sent(requests, 'POST', '/api/v1/users/bulk-requests')[1]?.json()).toEqual({
    reset_all_requests: true,
    user_ids: [4],
  })
  expect(await screen.findByText('Reset 1 Requester to host defaults.')).toBeInTheDocument()
})

test('making oneself a Requester says so in one’s own words and reads only the session', async () => {
  const second = account(2, 'bob', 'admin')
  const requests = stubHost({
    'GET /api/v1/requests/defaults': () => Response.json(configuredDefaults),
    'GET /api/v1/session': () => Response.json(adminSession),
    'GET /api/v1/users': () => Response.json([ada, second]),
    'PUT /api/v1/users/1': () => Response.json({ ...ada, role: 'requester' }),
  })
  const user = userEvent.setup()
  renderUsers()
  await screen.findByTestId('users')
  await user.click(screen.getByRole('button', { name: /Role for ada/ }))
  await user.click(await screen.findByRole('option', { name: 'Requester' }))
  const dialog = await screen.findByRole('dialog', { name: 'Make yourself a Requester' })
  expect(dialog).toHaveTextContent(
    'This signs you out. Signed in again, you can only request titles and follow your requests.',
  )
  expect(dialog).not.toHaveTextContent('signs them out')

  const reads = (path: string) => sent(requests, 'GET', path).length
  const before = { session: reads('/api/v1/session'), users: reads('/api/v1/users') }
  await user.click(await within(dialog).findByRole('button', { name: 'Make Requester' }))
  await waitFor(() => expect(reads('/api/v1/session')).toBeGreaterThan(before.session))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(reads('/api/v1/users')).toBe(before.users)
})

test('while requests are off, pickers hide Requester and Edit requests, but an existing Requester keeps its role and can be changed', async () => {
  const mia = account(3, 'mia', 'requester')
  let requestsEnabled = false
  const requests = stubHost({
    'GET /api/v1/requests/defaults': () => Response.json(configuredDefaults),
    'GET /api/v1/session': () =>
      Response.json({
        ...adminSession,
        requests_enabled: requestsEnabled,
        shows_requests: false,
      }),
    'GET /api/v1/users': () => Response.json([ada, bob, mia]),
    'PUT /api/v1/users/3': async (request) => {
      const body = (await request.json()) as { role: string }
      return Response.json({ ...mia, role: body.role })
    },
  })
  const user = userEvent.setup()
  renderApp(<UsersPage />, {
    session: { ...sessionFor('admin', 'ada'), requestsEnabled: false },
  })

  await screen.findByTestId('users')
  expect(sent(requests, 'GET', '/api/v1/requests/defaults')).toHaveLength(0)

  // Add a user dialog omits Requester.
  await user.click(screen.getByRole('button', { name: 'Add a user' }))
  const dialog = await screen.findByRole('dialog')
  expect(within(dialog).queryByRole('radio', { name: 'Requester' })).not.toBeInTheDocument()
  await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))

  // A non-Requester's role picker omits Requester.
  await user.click(screen.getByRole('button', { name: /Role for bob/ }))
  expect(await screen.findByRole('option', { name: 'Viewer' })).toBeInTheDocument()
  expect(screen.queryByRole('option', { name: 'Requester' })).not.toBeInTheDocument()
  await user.keyboard('{Escape}')

  // An existing Requester still shows its role, has no Edit requests, and can be changed to another role.
  expect(screen.getByRole('button', { name: /Role for mia/ })).toHaveTextContent('Requester')
  await user.click(screen.getByRole('button', { name: 'More actions for mia' }))
  expect(await screen.findByRole('menuitem', { name: 'Remove' })).toBeInTheDocument()
  expect(screen.queryByRole('menuitem', { name: 'Edit requests' })).not.toBeInTheDocument()
  await user.keyboard('{Escape}')

  await user.click(screen.getByRole('button', { name: /Role for mia/ }))
  await user.click(await screen.findByRole('option', { name: 'Viewer' }))
  expect(await screen.findByText('mia is now Viewer.')).toBeInTheDocument()
  expect(await sent(requests, 'PUT', '/api/v1/users/3')[0]?.json()).toEqual({ role: 'viewer' })
})

test('shows no-server guidance when importing without an auth-capable media server', async () => {
  stubHost({
    'GET /api/v1/requests/defaults': () => Response.json(configuredDefaults),
    'GET /api/v1/users': () => Response.json([ada]),
    'GET /api/v1/users/external-sign-in': () => Response.json({ auto_create: true }),
    'GET /api/v1/users/import-sources': () => Response.json([]),
  })
  const user = userEvent.setup()
  renderUsers()

  await user.click(await screen.findByRole('button', { name: 'Import users' }))
  const dialog = await screen.findByRole('dialog', { name: 'Import from a media server' })
  expect(
    within(dialog).getByText('No media server that supports user sign-in is connected yet.'),
  ).toBeInTheDocument()
  expect(
    within(dialog).getByRole('link', { name: 'Connect a server in Media servers' }),
  ).toHaveAttribute('href', '/settings/media-servers')
})

test('imports, toggles auto-sign-in, hides Admin on linked accounts, and supports link/unlink', async () => {
  let autoCreate = true
  const cara = {
    ...account(3, 'cara', 'viewer'),
    auth_server_available: true,
    auth_server_key: 'jf',
    auth_server_name: 'Home Jellyfin',
    auth_source: 'external',
    external_user_id: 'jf-cara',
  }
  const sources = [
    {
      enabled: true,
      key: 'jf',
      name: 'Home Jellyfin',
      plugin_display_name: 'Jellyfin',
      plugin_id: 'org.solarr.jellyfin',
      status: 'available',
    },
  ]
  const candidates = [
    {
      disabled: false,
      id: 'jf-dina',
      linked_user_id: null,
      linked_username: null,
      status: 'available',
      username: 'dina',
    },
    {
      disabled: false,
      id: 'jf-cara',
      linked_user_id: 3,
      linked_username: 'cara',
      status: 'imported',
      username: 'cara',
    },
    {
      disabled: true,
      id: 'jf-off',
      linked_user_id: null,
      linked_username: null,
      status: 'disabled',
      username: 'old',
    },
    {
      disabled: false,
      id: 'jf-bob',
      linked_user_id: null,
      linked_username: null,
      status: 'username_taken',
      username: 'bob',
    },
  ]
  const requests = stubHost({
    'GET /api/v1/requests/defaults': () => Response.json(configuredDefaults),
    'GET /api/v1/users': () => Response.json([ada, bob, cara]),
    'GET /api/v1/users/external-sign-in': () => Response.json({ auto_create: autoCreate }),
    'PUT /api/v1/users/external-sign-in': async (request) => {
      const body = (await request.json()) as { auto_create: boolean }
      autoCreate = body.auto_create
      return Response.json({ auto_create: autoCreate })
    },
    'GET /api/v1/users/import-sources': () => Response.json(sources),
    'GET /api/v1/users/import-candidates': () => Response.json(candidates),
    'POST /api/v1/users/import': () =>
      Response.json([account(4, 'dina', 'viewer')], { status: 201 }),
    'POST /api/v1/users/2/link': () =>
      Response.json({
        ...bob,
        auth_source: 'external',
        auth_server_name: 'Home Jellyfin',
        auth_server_available: true,
      }),
    'POST /api/v1/users/3/unlink': () =>
      Response.json({
        ...cara,
        auth_source: 'local',
        auth_server_name: null,
        auth_server_available: null,
      }),
  })
  const user = userEvent.setup()
  const { container } = renderUsers()

  const autoToggle = await screen.findByRole('checkbox', {
    name: 'Allow new Jellyfin users to sign in',
  })
  expect(autoToggle).toBeChecked()
  await expectNoAccessibilityViolations(container)
  await user.click(autoToggle)
  await waitFor(() =>
    expect(sent(requests, 'PUT', '/api/v1/users/external-sign-in')).toHaveLength(1),
  )
  expect(await sent(requests, 'PUT', '/api/v1/users/external-sign-in')[0]?.json()).toEqual({
    auto_create: false,
  })

  // Linked account shows badge and omits Admin role.
  const caraRow = screen.getByText('cara').closest('tr') as HTMLElement
  expect(within(caraRow).getByText('Home Jellyfin')).toBeInTheDocument()
  await user.click(within(caraRow).getByRole('button', { name: /Role for cara/ }))
  expect(await screen.findByRole('option', { name: 'Editor' })).toBeInTheDocument()
  expect(screen.queryByRole('option', { name: 'Admin' })).not.toBeInTheDocument()
  await user.keyboard('{Escape}')

  // Import dialog marks imported/disabled/username_taken as disabled checkboxes.
  await user.click(screen.getByRole('button', { name: 'Import from Jellyfin' }))
  const dialog = await screen.findByRole('dialog', { name: 'Import from Jellyfin' })
  expect(await within(dialog).findByRole('checkbox', { name: 'cara' })).toBeDisabled()
  expect(within(dialog).getByRole('checkbox', { name: 'old' })).toBeDisabled()
  expect(within(dialog).getByRole('checkbox', { name: 'bob' })).toBeDisabled()
  expect(within(dialog).queryByRole('radio', { name: 'Admin' })).not.toBeInTheDocument()
  await user.click(within(dialog).getByRole('checkbox', { name: 'dina' }))
  await user.click(within(dialog).getByRole('radio', { name: 'Viewer' }))
  await user.click(within(dialog).getByRole('button', { name: 'Import 1 user' }))
  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/users/import')).toHaveLength(1))
  expect(await sent(requests, 'POST', '/api/v1/users/import')[0]?.json()).toEqual({
    external_user_ids: ['jf-dina'],
    role: 'viewer',
    server_key: 'jf',
  })

  // Link dialog on local non-admin bob allows picking Jellyfin "bob" (username_taken).
  await user.click(screen.getByRole('button', { name: 'More actions for bob' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Link to Jellyfin' }))
  const linkDialog = await screen.findByRole('dialog', { name: 'Link bob' })
  await user.click(within(linkDialog).getByRole('button', { name: /Account on Home Jellyfin/ }))
  await user.click(await screen.findByRole('option', { name: 'bob' }))
  await user.click(within(linkDialog).getByRole('button', { name: 'Link account' }))
  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/users/2/link')).toHaveLength(1))
  expect(await sent(requests, 'POST', '/api/v1/users/2/link')[0]?.json()).toEqual({
    external_user_id: 'jf-bob',
    server_key: 'jf',
  })
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

  // Linked account cara replaces Reset password with Switch to local password.
  await user.click(screen.getByRole('button', { name: 'Switch cara to a local password' }))
  const unlinkDialog = await screen.findByRole('dialog', {
    name: 'Switch cara to a local password',
  })
  await user.type(within(unlinkDialog).getByLabelText('New password'), 'new-local-pass')
  await user.type(within(unlinkDialog).getByLabelText('Confirm password'), 'new-local-pass')
  await user.click(within(unlinkDialog).getByRole('button', { name: 'Set local password' }))
  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/users/3/unlink')).toHaveLength(1))
})
