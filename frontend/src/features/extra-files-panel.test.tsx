import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { ExtraFilesResponse } from '../api/generated/types.gen'
import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { ExtraFilesPanel } from './extra-files-panel'

type Recorded = { body: unknown; method: string; path: string }

const off: ExtraFilesResponse = { extensions: 'srt', import_extra_files: false }

function stubHost(current: ExtraFilesResponse, put?: (body: unknown) => Response) {
  const requests: Recorded[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname
      const body = request.method === 'PUT' ? await request.clone().json() : null
      requests.push({ body, method: request.method, path })
      if (path !== '/api/v1/settings/extra-files')
        return Response.json({ detail: 'no route' }, { status: 404 })
      return request.method === 'PUT' && put !== undefined ? put(body) : Response.json(current)
    }),
  )
  return requests
}

afterEach(() => vi.unstubAllGlobals())

test('subtitle import starts off and saves both values, showing what the host kept', async () => {
  const requests = stubHost(off, () =>
    Response.json({ extensions: 'srt, ass', import_extra_files: true }),
  )
  const user = userEvent.setup()
  const { container } = renderApp(<ExtraFilesPanel />)

  const enabled = await screen.findByRole('checkbox', { name: 'Import subtitle files' })
  expect(enabled).not.toBeChecked()
  const extensions = screen.getByRole('textbox', { name: 'Subtitle extensions' })
  expect(extensions).toHaveValue('srt')
  await expectNoAccessibilityViolations(container)

  await user.click(enabled)
  await user.clear(extensions)
  await user.type(extensions, '.SRT,ass')
  await user.click(screen.getByRole('button', { name: 'Save import settings' }))

  expect(await screen.findByText('Import settings saved.')).toBeInTheDocument()
  expect(extensions).toHaveValue('srt, ass')
  expect(requests.filter((request) => request.method === 'PUT')).toEqual([
    {
      body: { extensions: '.SRT,ass', import_extra_files: true },
      method: 'PUT',
      path: '/api/v1/settings/extra-files',
    },
  ])
})

test('a refused extension reports the host reason and keeps the typed value', async () => {
  stubHost(off, () =>
    Response.json(
      { detail: 'only subtitle extensions can be imported; not one: nfo' },
      { status: 422 },
    ),
  )
  const user = userEvent.setup()
  renderApp(<ExtraFilesPanel />)

  const extensions = await screen.findByRole('textbox', { name: 'Subtitle extensions' })
  await user.clear(extensions)
  await user.type(extensions, 'srt, nfo')
  await user.click(screen.getByRole('button', { name: 'Save import settings' }))

  expect(await screen.findByText('Could not save import settings')).toBeInTheDocument()
  expect(
    screen.getByText('only subtitle extensions can be imported; not one: nfo', { exact: false }),
  ).toBeInTheDocument()
  expect(extensions).toHaveValue('srt, nfo')
})

test('a role without settings.manage reads the values without a form', async () => {
  const requests = stubHost({ extensions: 'srt, ass', import_extra_files: true })
  const { container } = renderApp(<ExtraFilesPanel />, { session: sessionFor('viewer') })

  expect(await screen.findByText('srt, ass')).toBeInTheDocument()
  expect(screen.getByText('On')).toBeInTheDocument()
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
  expect(requests.filter((request) => request.method === 'PUT')).toEqual([])
  await expectNoAccessibilityViolations(container)
})
