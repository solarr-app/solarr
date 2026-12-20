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
  setup_required: false,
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
