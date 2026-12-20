import { useQuery, useQueryClient } from '@tanstack/react-query'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { HostError } from '../api/host-error'
import { createQueryClient } from '../api/query-client'
import { renderApp } from '../test/render'
import { UnreachableHost, useSessionState } from './session-gate'

/**
 * A refused reader and an unreachable host are different answers.
 *
 * The live run found the application treating them as one: aborting every API
 * request swapped the whole page for the connect card, so a network problem
 * read as a logout. These assert the distinction at the seam that draws it.
 */

afterEach(() => {
  vi.unstubAllGlobals()
})

function Probe() {
  const state = useSessionState()
  if (state.kind === 'unreachable') {
    return (
      <>
        <p>gate: {state.kind}</p>
        <UnreachableHost message={state.message} onRetry={state.retry} />
      </>
    )
  }
  return <p>gate: {state.kind}</p>
}

/**
 * The gate plus the read being taken again, which is what window focus does to
 * it once the 30s stale time has passed.
 */
function RereadProbe() {
  const client = useQueryClient()
  return (
    <>
      <Probe />
      <button onClick={() => void client.refetchQueries()} type="button">
        read again
      </button>
    </>
  )
}

/** The host's session answers (ADR-0054): always 200, the body says who. */
const signedIn = {
  authenticated: true,
  permissions: ['library.read'],
  principal: 'user',
  setup_required: false,
  user: { id: 3, role: 'viewer', username: 'viewer' },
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
const signedOut = {
  authenticated: false,
  permissions: [],
  principal: null,
  setup_required: false,
  user: null,
  preferences: null,
}

function stubSession(answer: () => Promise<Response>): { calls: number } {
  const counter = { calls: 0 }
  vi.stubGlobal(
    'fetch',
    vi.fn(() => {
      counter.calls += 1
      return answer()
    }),
  )
  return counter
}

test('a transport failure is unreachable, not a refusal, and can be retried', async () => {
  const counter = stubSession(() => Promise.reject(new TypeError('Failed to fetch')))
  renderApp(<Probe />, { session: null })

  expect(await screen.findByText('gate: unreachable')).toBeInTheDocument()
  expect(screen.getByRole('alert')).toHaveTextContent('Cannot reach this host')
  const before = counter.calls

  await userEvent.click(screen.getByRole('button', { name: 'Try again' }))

  await waitFor(() => {
    expect(counter.calls).toBeGreaterThan(before)
  })
})

test('a host failing its own read is unreachable rather than a refusal', async () => {
  stubSession(() => Promise.resolve(Response.json({ detail: 'boom' }, { status: 500 })))
  renderApp(<Probe />, { session: null })

  expect(await screen.findByText('gate: unreachable')).toBeInTheDocument()
  expect(screen.getByRole('alert')).toHaveTextContent('boom')
})

test('an acceptance already read survives a later transport failure', async () => {
  // The application refetches this read on window focus, so a blip as a tab
  // regains focus must not replace the whole page with the connect card for a
  // reader whose session the host has already accepted.
  let reachable = true
  const counter = stubSession(() =>
    reachable
      ? Promise.resolve(Response.json(signedIn))
      : Promise.reject(new TypeError('Failed to fetch')),
  )
  renderApp(<RereadProbe />, { session: null })

  expect(await screen.findByText('gate: accepted')).toBeInTheDocument()
  reachable = false
  const before = counter.calls

  await userEvent.click(screen.getByRole('button', { name: 'read again' }))

  await waitFor(() => {
    expect(counter.calls).toBeGreaterThan(before)
  })
  expect(screen.getByText('gate: accepted')).toBeInTheDocument()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

test('an initially refused session can connect and a later refusal still wins', async () => {
  let status = 401
  stubSession(() =>
    Promise.resolve(
      status === 200
        ? Response.json(signedIn)
        : Response.json({ detail: 'not signed in' }, { status }),
    ),
  )
  renderApp(<RereadProbe />, { session: null })

  expect(await screen.findByText('gate: refused')).toBeInTheDocument()
  status = 200
  await userEvent.click(screen.getByRole('button', { name: 'read again' }))
  expect(await screen.findByText('gate: accepted')).toBeInTheDocument()

  status = 403
  await userEvent.click(screen.getByRole('button', { name: 'read again' }))
  expect(await screen.findByText('gate: refused')).toBeInTheDocument()
})

test('a 200 is not a session: the body decides, and a host awaiting its first admin is not let in', async () => {
  // Every caller is answered 200 now. Reading any 200 as signed in was the
  // contract this replaced; a signed-out body, and a host with no account yet
  // (whose only page creates the first admin), are both refusals here.
  let answer: object = signedOut
  const counter = stubSession(() => Promise.resolve(Response.json(answer)))
  renderApp(<RereadProbe />, { session: null })

  expect(await screen.findByText('gate: refused')).toBeInTheDocument()

  answer = { ...signedOut, setup_required: true }
  const before = counter.calls
  await userEvent.click(screen.getByRole('button', { name: 'read again' }))
  await waitFor(() => expect(counter.calls).toBeGreaterThan(before))
  expect(screen.getByText('gate: refused')).toBeInTheDocument()

  answer = signedIn
  await userEvent.click(screen.getByRole('button', { name: 'read again' }))
  expect(await screen.findByText('gate: accepted')).toBeInTheDocument()
})

function ReadsTheLibrary() {
  const library = useQuery({
    queryFn: async () => {
      const response = await fetch(new Request('http://host/api/v1/library'))
      if (!response.ok) throw new HostError('not signed in', response.status)
      return response.json() as Promise<unknown>
    },
    queryKey: ['library'],
  })
  return (
    <>
      <Probe />
      <button onClick={() => void library.refetch()} type="button">
        read the library
      </button>
    </>
  )
}

test('a session revoked later is noticed at the next refused read, and signs the reader out', async () => {
  // Revocation happens on the host while the page is open: nothing re-reads the
  // session by itself, so the first 401 from any other read has to.
  let revoked = false
  const requests: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      const path = new URL(request.url).pathname
      requests.push(path)
      if (path === '/api/v1/session')
        return Promise.resolve(Response.json(revoked ? signedOut : signedIn))
      return Promise.resolve(
        revoked ? Response.json({ detail: 'not signed in' }, { status: 401 }) : Response.json([]),
      )
    }),
  )
  const queryClient = createQueryClient()
  renderApp(<ReadsTheLibrary />, { queryClient, session: null })

  expect(await screen.findByText('gate: accepted')).toBeInTheDocument()
  revoked = true
  const sessionReads = requests.filter((path) => path === '/api/v1/session').length

  await userEvent.click(screen.getByRole('button', { name: 'read the library' }))

  expect(await screen.findByText('gate: refused')).toBeInTheDocument()
  expect(requests.filter((path) => path === '/api/v1/session').length).toBe(sessionReads + 1)
  // What was read under the revoked session does not outlive it.
  await waitFor(() => expect(queryClient.getQueryData(['library'])).toBeUndefined())
})

test('a refused session read is not itself a revocation to chase', async () => {
  // The session read answers 401 as signed out; re-reading on it would loop.
  const counter = stubSession(() =>
    Promise.resolve(Response.json({ detail: 'not signed in' }, { status: 401 })),
  )
  renderApp(<Probe />, { queryClient: createQueryClient(), session: null })

  expect(await screen.findByText('gate: refused')).toBeInTheDocument()
  await new Promise((resolve) => setTimeout(resolve, 50))
  expect(counter.calls).toBe(1)
})
