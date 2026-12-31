import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createElement } from 'react'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { LoginPage } from '../features/login-page'
import { AccountMenu } from '../shell/account-menu'
import { renderApp, sessionFor } from '../test/render'
import { sessionIdentity } from './queries'
import { announceSignIn } from './session-sync'

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

test('an identity is the account and its permissions, not its preferences', () => {
  const editor = sessionFor('editor')
  expect(sessionIdentity({ ...editor, preferences: null })).toBe(sessionIdentity(editor))
  expect(sessionIdentity({ ...editor, showsRequests: true })).toBe(sessionIdentity(editor))
  expect(sessionIdentity({ ...editor, requestsEnabled: false })).toBe(sessionIdentity(editor))
  expect(sessionIdentity({ ...editor, permissions: [...editor.permissions].reverse() })).toBe(
    sessionIdentity(editor),
  )
  expect(sessionIdentity({ ...editor, permissions: ['library.read'] })).not.toBe(
    sessionIdentity(editor),
  )
  expect(sessionIdentity(sessionFor('editor'))).not.toBe(sessionIdentity(sessionFor('viewer')))
  // Without an account there is still one: an API key, or a host with none.
  expect(sessionIdentity({ ...editor, principal: 'api_key', user: null })).not.toBe(
    sessionIdentity(editor),
  )
})

test('a sign-in is told to other tabs without saying who', async () => {
  const other = new BroadcastChannel('solarr-session')
  const heard = new Promise<unknown>((resolve) => {
    other.onmessage = (event) => resolve(event.data)
  })
  announceSignIn()
  expect(await heard).toBe('changed')
  other.close()
})

test('a browser without BroadcastChannel announces nothing and breaks nothing', () => {
  vi.stubGlobal('BroadcastChannel', undefined)
  expect(() => announceSignIn()).not.toThrow()
})

const signedOutBody = {
  authenticated: false,
  permissions: [],
  principal: null,
  setup_required: false,
  user: null,
}

/**
 * What this tab sends. Watched at the sender: other test files run beside this
 * one in the same process, and a channel hears all of them.
 */
const sent = () => vi.spyOn(BroadcastChannel.prototype, 'postMessage')

test('signing out is told to the other tabs', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => Promise.resolve(Response.json(signedOutBody))),
  )
  const posted = sent()
  const user = {
    authServerName: null,
    authSource: 'local',
    id: 3,
    role: 'requester',
    username: 'account-3',
  } as const
  renderApp(createElement(AccountMenu, { user }), { session: sessionFor('requester') })

  await userEvent.click(await screen.findByRole('button', { name: /^Account:/ }))
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Sign out' }))
  await waitFor(() => expect(posted.mock.calls).toEqual([['changed']]))
})

test('signing in is told to the other tabs', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) =>
      Promise.resolve(
        Response.json(
          request.method === 'POST'
            ? {
                authenticated: true,
                permissions: ['requests.own'],
                principal: 'user',
                setup_required: false,
                user: { id: 3, role: 'requester', username: 'account-3' },
                preferences: null,
              }
            : signedOutBody,
        ),
      ),
    ),
  )
  const posted = sent()
  renderApp(createElement(LoginPage, { onAuthenticated: () => {} }), { session: null })

  await userEvent.type(await screen.findByLabelText(/Username/), 'account-3')
  await userEvent.type(screen.getByLabelText(/^Password/), 'a long password')
  await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
  await waitFor(() => expect(posted.mock.calls).toEqual([['changed']]))
})
