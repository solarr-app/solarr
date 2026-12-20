import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { CompletedDownloadsResponse } from '../api/generated/types.gen'
import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { CompletedDownloadsPanel } from './completed-downloads-panel'

type Recorded = { body: unknown; method: string; path: string }

function stubHost(current: CompletedDownloadsResponse, put?: (body: unknown) => Response) {
  const requests: Recorded[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname
      const body = request.method === 'PUT' ? await request.clone().json() : null
      requests.push({ body, method: request.method, path })
      if (path !== '/api/v1/settings/completed-downloads')
        return Response.json({ detail: 'no route' }, { status: 404 })
      return request.method === 'PUT' && put !== undefined ? put(body) : Response.json(current)
    }),
  )
  return requests
}

afterEach(() => vi.unstubAllGlobals())

test('completed download handling starts off and saves the choice (ADR-0071)', async () => {
  const requests = stubHost({ remove: false }, (body) => Response.json(body))
  const user = userEvent.setup()
  const { container } = renderApp(<CompletedDownloadsPanel />)

  const remove = await screen.findByRole('checkbox', {
    name: 'Remove imported downloads once the client is done seeding',
  })
  expect(remove).not.toBeChecked()
  await expectNoAccessibilityViolations(container)

  await user.click(remove)
  await user.click(screen.getByRole('button', { name: 'Save completed download settings' }))

  expect(await screen.findByText('Completed download settings saved.')).toBeInTheDocument()
  expect(requests.filter((request) => request.method === 'PUT')).toEqual([
    { body: { remove: true }, method: 'PUT', path: '/api/v1/settings/completed-downloads' },
  ])
})

test('a role without settings.manage reads the choice without a form', async () => {
  const requests = stubHost({ remove: true })
  const { container } = renderApp(<CompletedDownloadsPanel />, {
    session: sessionFor('viewer'),
  })

  expect(
    await screen.findByText('Remove imported downloads once the client is done seeding'),
  ).toBeInTheDocument()
  expect(screen.getByText('On')).toBeInTheDocument()
  expect(screen.queryByRole('checkbox')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Save completed download settings' })).toBeNull()
  await expectNoAccessibilityViolations(container)
  expect(requests.every((request) => request.method === 'GET')).toBe(true)
})
