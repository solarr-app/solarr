import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useRouterState } from '@tanstack/react-router'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { AccountMenu } from './account-menu'

// The Activity tabs' remembered filters are this browser's, not the account's.
const forgetActivityTabs = vi.hoisted(() => vi.fn())
vi.mock('../features/activity-nav', () => ({ forgetActivityTabs }))

/**
 * The account menu: who is signed in and with what role, a password change
 * that keeps this browser signed in, and a sign-out that ends the session on
 * the host before it forgets it here.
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

function Where() {
  return <p data-testid="where">{useRouterState({ select: (state) => state.location.pathname })}</p>
}

const editor = {
  authServerName: null,
  authSource: 'local',
  id: 2,
  role: 'editor',
  username: 'grace',
} as const
const editorSession = {
  authenticated: true,
  permissions: ['library.manage', 'library.read'],
  principal: 'user',
  setup_required: false,
  user: editor,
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

test('names the account and its role, and changes the password', async () => {
  const requests = stubHost({
    'PUT /api/v1/session/password': async (request) => {
      const body = (await request.json()) as { current_password: string }
      return body.current_password === 'old password'
        ? Response.json(editorSession)
        : Response.json({ detail: 'current password is incorrect' }, { status: 422 })
    },
  })
  const user = userEvent.setup()
  const { container } = renderApp(<AccountMenu user={editor} />)

  const trigger = await screen.findByRole('button', { name: 'Account: grace, Editor' })
  await expectNoAccessibilityViolations(container)
  await user.click(trigger)
  const menu = await screen.findByRole('menu')
  expect(within(menu).getByText('Signed in as grace')).toBeInTheDocument()
  expect(within(menu).getByText('Editor')).toBeInTheDocument()
  await user.click(within(menu).getByRole('menuitem', { name: 'Change password' }))

  const dialog = await screen.findByRole('dialog', { name: 'Change password' })
  await expectNoAccessibilityViolations(dialog)
  await user.type(within(dialog).getByLabelText('Current password'), 'wrong password')
  await user.type(within(dialog).getByLabelText('New password'), 'new password')
  await user.type(within(dialog).getByLabelText('Confirm new password'), 'new password')
  await user.click(within(dialog).getByRole('button', { name: 'Change password' }))

  // The one refusal fixed by retyping a field is said against that field.
  expect(
    await within(dialog).findByText('The current password is not correct.'),
  ).toBeInTheDocument()
  expect(within(dialog).getByLabelText('Current password')).toHaveAttribute('aria-invalid', 'true')

  await user.clear(within(dialog).getByLabelText('Current password'))
  await user.type(within(dialog).getByLabelText('Current password'), 'old password')
  await user.click(within(dialog).getByRole('button', { name: 'Change password' }))

  expect(await screen.findByText('Password changed.')).toBeInTheDocument()
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  const changes = requests.filter((request) => request.method === 'PUT')
  expect(await changes[1]?.json()).toEqual({
    current_password: 'old password',
    new_password: 'new password',
  })
})

test('every role reaches its own preferences from the menu, viewers included', async () => {
  // Preferences are every role's own, and the Settings entry they used
  // to live under is never shown to a viewer.
  stubHost({})
  const viewer = {
    authServerName: null,
    authSource: 'local',
    id: 3,
    role: 'viewer',
    username: 'ada',
  } as const
  const user = userEvent.setup()
  renderApp(
    <>
      <AccountMenu user={viewer} />
      <Where />
    </>,
    { initialPath: '/library', session: sessionFor('viewer', 'ada') },
  )
  expect(await screen.findByTestId('where')).toHaveTextContent('/library')

  await user.click(await screen.findByRole('button', { name: 'Account: ada, Viewer' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Preferences' }))

  await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/preferences'))
})

test('signs out on the host, then leaves for the sign-in page', async () => {
  const requests = stubHost({
    'DELETE /api/v1/session': () =>
      Response.json({
        authenticated: false,
        permissions: [],
        principal: null,
        setup_required: false,
        user: null,
        preferences: null,
      }),
  })
  const user = userEvent.setup()
  renderApp(
    <>
      <AccountMenu user={editor} />
      <Where />
    </>,
    { initialPath: '/library' },
  )
  expect(await screen.findByTestId('where')).toHaveTextContent('/library')

  await user.click(await screen.findByRole('button', { name: 'Account: grace, Editor' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Sign out' }))

  await waitFor(() =>
    expect(requests.filter((request) => request.method === 'DELETE')).toHaveLength(1),
  )
  await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/login'))
  // The next person here starts from each Activity tab's default.
  expect(forgetActivityTabs).toHaveBeenCalledTimes(1)
})

test('a sign-out the host did not take is announced, not silently swallowed', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => Promise.resolve(Response.json({ detail: 'host is busy' }, { status: 503 }))),
  )
  const user = userEvent.setup()
  renderApp(<AccountMenu user={editor} />)

  await user.click(await screen.findByRole('button', { name: 'Account: grace, Editor' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Sign out' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Could not sign out.')
})

test('signing out of a session the host already ended is still signing out', async () => {
  // Revoked or expired: the host answers 401, and the reader asked to be
  // signed out, which they are. No error, and the sign-in page follows.
  const requests = stubHost({
    'DELETE /api/v1/session': () => Response.json({ detail: 'not signed in' }, { status: 401 }),
  })
  const user = userEvent.setup()
  renderApp(
    <>
      <AccountMenu user={editor} />
      <Where />
    </>,
    { initialPath: '/library' },
  )

  await user.click(await screen.findByRole('button', { name: 'Account: grace, Editor' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Sign out' }))

  await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/login'))
  expect(requests.filter((request) => request.method === 'DELETE')).toHaveLength(1)
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

test('retyping the current password clears its refusal', async () => {
  stubHost({
    'PUT /api/v1/session/password': () =>
      Response.json({ detail: 'current password is incorrect' }, { status: 422 }),
  })
  const user = userEvent.setup()
  renderApp(<AccountMenu user={editor} />)

  await user.click(await screen.findByRole('button', { name: 'Account: grace, Editor' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Change password' }))
  const dialog = await screen.findByRole('dialog', { name: 'Change password' })
  await user.type(within(dialog).getByLabelText('Current password'), 'wrong password')
  await user.type(within(dialog).getByLabelText('New password'), 'new password')
  await user.type(within(dialog).getByLabelText('Confirm new password'), 'new password')
  await user.click(within(dialog).getByRole('button', { name: 'Change password' }))
  expect(
    await within(dialog).findByText('The current password is not correct.'),
  ).toBeInTheDocument()

  await user.type(within(dialog).getByLabelText('Current password'), 'x')
  expect(within(dialog).queryByText('The current password is not correct.')).toBeNull()
  expect(within(dialog).getByLabelText('Current password')).not.toHaveAttribute(
    'aria-invalid',
    'true',
  )
})

test('hides Change password for accounts that sign in through a media server', async () => {
  const user = userEvent.setup()
  renderApp(
    <AccountMenu
      user={{
        authServerName: 'Home Jellyfin',
        authSource: 'external',
        id: 5,
        role: 'requester',
        username: 'alice',
      }}
    />,
  )

  await user.click(await screen.findByRole('button', { name: 'Account: alice, Requester' }))
  const menu = await screen.findByRole('menu')
  expect(within(menu).getByRole('menuitem', { name: 'Preferences' })).toBeInTheDocument()
  expect(within(menu).getByRole('menuitem', { name: 'Sign out' })).toBeInTheDocument()
  expect(within(menu).queryByRole('menuitem', { name: 'Change password' })).not.toBeInTheDocument()
})
