import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp } from '../test/render'
import { FolderBrowser } from './folder-browser'
import { RootFoldersPage } from './root-folders-page'

type Handler = (request: Request, url: URL) => Response | Promise<Response>

function stubHost(handlers: Readonly<Record<string, Handler>>): { requests: Request[] } {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      requests.push(request.clone())
      const url = new URL(request.url)
      const handler = handlers[url.pathname]
      if (handler === undefined) {
        return Promise.resolve(Response.json({ detail: 'no route' }, { status: 404 }))
      }
      return Promise.resolve(handler(request, url))
    }),
  )
  return { requests }
}

function json(body: unknown, status = 200): Handler {
  return () => Response.json(body, { status })
}

function directoryListing(
  path: string,
  directories: ReadonlyArray<{ name: string; path: string }> = [],
  options: { parent?: string | null; writable?: boolean; truncated?: boolean } = {},
) {
  return {
    directories,
    parent: options.parent ?? null,
    path,
    truncated: options.truncated ?? false,
    writable: options.writable ?? true,
  }
}

function sent(requests: readonly Request[], method: string, path: string): Request[] {
  return requests.filter(
    (request) => request.method === method && new URL(request.url).pathname === path,
  )
}

async function bodyOf(request: Request | undefined): Promise<unknown> {
  return request === undefined ? undefined : await request.json()
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('browsing is lazy, filters and navigates folders, and only Add writes', async () => {
  const { requests } = stubHost({
    '/api/v1/filesystem/directories': (_request, url) => {
      const path = url.searchParams.get('path')
      return Response.json(
        path === '/library/shows'
          ? directoryListing('/library/shows', [], { parent: '/library' })
          : directoryListing('/library', [
              { name: 'Films', path: '/library/films' },
              { name: 'Shows', path: '/library/shows' },
            ]),
      )
    },
    '/api/v1/root-folders': (request) =>
      request.method === 'POST'
        ? Response.json({ id: 1, name: null, path: '/library/shows' }, { status: 201 })
        : Response.json([]),
  })
  const { container } = renderApp(<RootFoldersPage />, {
    initialPath: '/settings/media-management',
  })

  expect(await screen.findByText('No root folder yet')).toBeInTheDocument()
  expect(sent(requests, 'GET', '/api/v1/filesystem/directories')).toHaveLength(0)

  await userEvent.click(screen.getByRole('button', { name: 'Browse…' }))
  const dialog = await screen.findByRole('dialog', { name: 'Choose a folder' })
  expect(await within(dialog).findByText('/library')).toBeInTheDocument()

  await userEvent.type(within(dialog).getByRole('textbox', { name: 'Find a folder' }), 'show')
  expect(within(dialog).queryByRole('button', { name: 'Open Films' })).not.toBeInTheDocument()
  await userEvent.click(within(dialog).getByRole('button', { name: 'Open Shows' }))
  expect(await within(dialog).findByText('/library/shows')).toBeInTheDocument()
  expect(within(dialog).getByText('No subfolders.')).toBeInTheDocument()
  expect(within(dialog).getByText('No subfolders.').tagName).toBe('P')
  await waitFor(() =>
    expect(within(dialog).getByRole('navigation', { name: 'Folder path' })).toHaveFocus(),
  )

  await userEvent.click(within(dialog).getByRole('button', { name: 'Select folder' }))
  expect(screen.queryByRole('dialog', { name: 'Choose a folder' })).not.toBeInTheDocument()
  expect(screen.getByRole('textbox', { name: 'Path' })).toHaveValue('/library/shows')
  expect(sent(requests, 'POST', '/api/v1/root-folders')).toHaveLength(0)

  await userEvent.click(screen.getByRole('button', { name: 'Add' }))
  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/root-folders')).toHaveLength(1))
  // Left unnamed, the folder is sent as its path alone.
  expect(await bodyOf(sent(requests, 'POST', '/api/v1/root-folders')[0])).toEqual({
    path: '/library/shows',
  })
  await expectNoAccessibilityViolations(container)
})

test('Cancel and Escape preserve the typed path and return focus without writing', async () => {
  const { requests } = stubHost({
    '/api/v1/filesystem/directories': json(directoryListing('/keep')),
    '/api/v1/root-folders': json([]),
  })
  const { container } = renderApp(<RootFoldersPage />, {
    initialPath: '/settings/media-management',
  })

  expect(await screen.findByText('No root folder yet')).toBeInTheDocument()
  const path = screen.getByRole('textbox', { name: 'Path' })
  await userEvent.type(path, '/keep')
  const browse = screen.getByRole('button', { name: 'Browse…' })

  await userEvent.click(browse)
  await screen.findByRole('dialog', { name: 'Choose a folder' })
  await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  expect(path).toHaveValue('/keep')
  await waitFor(() => expect(browse).toHaveFocus())
  expect(sent(requests, 'POST', '/api/v1/root-folders')).toHaveLength(0)

  await userEvent.click(browse)
  await screen.findByRole('dialog', { name: 'Choose a folder' })
  await userEvent.keyboard('{Escape}')
  expect(screen.queryByRole('dialog', { name: 'Choose a folder' })).not.toBeInTheDocument()
  expect(path).toHaveValue('/keep')
  await waitFor(() => expect(browse).toHaveFocus())
  expect(sent(requests, 'POST', '/api/v1/root-folders')).toHaveLength(0)
  await expectNoAccessibilityViolations(container)
})

test('submitting a typed browser location navigates without submitting the root form', async () => {
  const { requests } = stubHost({
    '/api/v1/filesystem/directories': (_request, url) =>
      Response.json(directoryListing(url.searchParams.get('path') ?? '/library')),
    '/api/v1/root-folders': json([]),
  })
  const { container } = renderApp(<RootFoldersPage />, {
    initialPath: '/settings/media-management',
  })

  expect(await screen.findByText('No root folder yet')).toBeInTheDocument()
  await userEvent.type(screen.getByRole('textbox', { name: 'Name' }), 'shows')
  await userEvent.type(screen.getByRole('textbox', { name: 'Path' }), '/library')
  await userEvent.click(screen.getByRole('button', { name: 'Browse…' }))
  const dialog = await screen.findByRole('dialog', { name: 'Choose a folder' })
  expect(within(dialog).queryByRole('textbox', { name: 'Folder location' })).not.toBeInTheDocument()
  await userEvent.click(within(dialog).getByRole('button', { name: 'Enter path' }))
  const location = within(dialog).getByRole('textbox', { name: 'Folder location' })
  await userEvent.clear(location)
  await userEvent.type(location, '/srv/media{Enter}')

  await waitFor(() => {
    const reads = sent(requests, 'GET', '/api/v1/filesystem/directories')
    expect(
      reads.some((request) => new URL(request.url).searchParams.get('path') === '/srv/media'),
    ).toBe(true)
  })
  expect(await within(dialog).findByText('/srv/media')).toBeInTheDocument()
  await waitFor(() =>
    expect(within(dialog).getByRole('navigation', { name: 'Folder path' })).toHaveFocus(),
  )
  expect(sent(requests, 'POST', '/api/v1/root-folders')).toHaveLength(0)
  await expectNoAccessibilityViolations(container)
})

test('an edited location must be opened before its normalized result can be selected', async () => {
  const onSelect = vi.fn()
  const { requests } = stubHost({
    '/api/v1/filesystem/directories': (_request, url) => {
      const requested = url.searchParams.get('path')
      return Response.json(
        requested === '/srv/media/../media'
          ? directoryListing('/srv/media', [], { parent: '/srv' })
          : directoryListing('/library'),
      )
    },
  })
  const { container } = renderApp(
    <FolderBrowser initialPath={undefined} onClose={vi.fn()} onSelect={onSelect} />,
  )

  expect(await screen.findByText('/library')).toBeInTheDocument()
  expect(screen.queryByRole('textbox', { name: 'Folder location' })).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Enter path' }))
  const location = screen.getByRole('textbox', { name: 'Folder location' })
  const select = screen.getByRole('button', { name: 'Select folder' })
  await userEvent.clear(location)
  await userEvent.type(location, '/srv/media/../media')

  expect(select).toBeDisabled()
  expect(
    screen.getByText('Press Go to open this location before selecting a folder.'),
  ).toBeInTheDocument()
  expect(onSelect).not.toHaveBeenCalled()

  await userEvent.type(location, '{Enter}')
  await waitFor(() => {
    const reads = sent(requests, 'GET', '/api/v1/filesystem/directories')
    expect(
      reads.some(
        (request) => new URL(request.url).searchParams.get('path') === '/srv/media/../media',
      ),
    ).toBe(true)
  })
  expect(await screen.findByText('/srv/media')).toBeInTheDocument()
  expect(select).toBeEnabled()

  await userEvent.click(select)
  expect(onSelect).toHaveBeenCalledOnce()
  expect(onSelect).toHaveBeenCalledWith('/srv/media')
  await expectNoAccessibilityViolations(container)
})

test('Back to folders abandons an unopened manual path and keeps the loaded selection', async () => {
  const onSelect = vi.fn()
  const { requests } = stubHost({
    '/api/v1/filesystem/directories': json(directoryListing('/library')),
  })
  const { container } = renderApp(
    <FolderBrowser initialPath={undefined} onClose={vi.fn()} onSelect={onSelect} />,
  )

  expect(await screen.findByText('/library')).toBeInTheDocument()
  expect(screen.queryByRole('textbox', { name: 'Folder location' })).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Enter path' }))
  const location = screen.getByRole('textbox', { name: 'Folder location' })
  await userEvent.clear(location)
  await userEvent.type(location, '/not-opened')
  expect(screen.getByRole('button', { name: 'Select folder' })).toBeDisabled()

  await userEvent.click(screen.getByRole('button', { name: 'Back to folders' }))
  expect(screen.queryByRole('textbox', { name: 'Folder location' })).not.toBeInTheDocument()
  expect(screen.getByText('/library')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Select folder' })).toBeEnabled()
  expect(
    sent(requests, 'GET', '/api/v1/filesystem/directories').some(
      (request) => new URL(request.url).searchParams.get('path') === '/not-opened',
    ),
  ).toBe(false)

  await userEvent.click(screen.getByRole('button', { name: 'Select folder' }))
  expect(onSelect).toHaveBeenCalledWith('/library')
  await expectNoAccessibilityViolations(container)
})

test('the folder path navigates through clickable ancestors', async () => {
  const { requests } = stubHost({
    '/api/v1/filesystem/directories': (_request, url) => {
      const requested = url.searchParams.get('path')
      if (requested === '/library/shows/season-1') {
        return Response.json(
          directoryListing('/library/shows/season-1', [], { parent: '/library/shows' }),
        )
      }
      if (requested === '/library/shows') {
        return Response.json(
          directoryListing(
            '/library/shows',
            [{ name: 'season-1', path: '/library/shows/season-1' }],
            {
              parent: '/library',
            },
          ),
        )
      }
      return Response.json(
        directoryListing('/library', [{ name: 'shows', path: '/library/shows' }], { parent: '/' }),
      )
    },
  })
  const { container } = renderApp(
    <FolderBrowser initialPath="/library/shows/season-1" onClose={vi.fn()} onSelect={vi.fn()} />,
  )

  const breadcrumb = await screen.findByRole('navigation', { name: 'Folder path' })
  expect(within(breadcrumb).getByText('Server root')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Up one level' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Library location' })).not.toBeInTheDocument()

  await userEvent.click(within(breadcrumb).getByRole('button', { name: 'Open shows' }))
  expect(await screen.findByText('/library/shows')).toBeInTheDocument()
  const parentPath = screen.getByRole('navigation', { name: 'Folder path' })
  await waitFor(() => expect(parentPath).toHaveFocus())
  await userEvent.click(within(parentPath).getByRole('button', { name: 'Open library' }))
  expect(await screen.findByText('/library')).toBeInTheDocument()
  await waitFor(() => expect(screen.getByRole('navigation', { name: 'Folder path' })).toHaveFocus())
  expect(
    sent(requests, 'GET', '/api/v1/filesystem/directories').some(
      (request) => new URL(request.url).searchParams.get('path') === '/library',
    ),
  ).toBe(true)
  await expectNoAccessibilityViolations(container)
})

test('failed manual navigation returns focus to Enter path', async () => {
  stubHost({
    '/api/v1/filesystem/directories': (_request, url) =>
      url.searchParams.get('path') === '/denied'
        ? Response.json({ detail: 'permission denied' }, { status: 403 })
        : Response.json(directoryListing('/library')),
  })
  const { container } = renderApp(
    <FolderBrowser initialPath={undefined} onClose={vi.fn()} onSelect={vi.fn()} />,
  )

  expect(await screen.findByText('/library')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Enter path' }))
  const location = screen.getByRole('textbox', { name: 'Folder location' })
  await userEvent.clear(location)
  await userEvent.type(location, '/denied{Enter}')

  expect(await screen.findByRole('alert')).toHaveTextContent('permission denied')
  await waitFor(() => expect(screen.getByRole('button', { name: 'Enter path' })).toHaveFocus())
  await expectNoAccessibilityViolations(container)
})

test('a backslash in a POSIX folder name does not change breadcrumb separators', async () => {
  stubHost({
    '/api/v1/filesystem/directories': json(
      directoryListing('/library/weird\\name', [], { parent: '/library' }),
    ),
  })
  const { container } = renderApp(
    <FolderBrowser initialPath="/library/weird\name" onClose={vi.fn()} onSelect={vi.fn()} />,
  )

  const breadcrumb = await screen.findByRole('navigation', { name: 'Folder path' })
  expect(within(breadcrumb).getByRole('button', { name: 'Open Server root' })).toBeInTheDocument()
  expect(within(breadcrumb).getByRole('button', { name: 'Open library' })).toBeInTheDocument()
  expect(within(breadcrumb).getByText('weird\\name')).toHaveAttribute('aria-current', 'location')
  await expectNoAccessibilityViolations(container)
})

test('a denied directory read can be retried', async () => {
  let attempts = 0
  const onClose = vi.fn()
  const onSelect = vi.fn()
  stubHost({
    '/api/v1/filesystem/directories': () => {
      attempts += 1
      return attempts === 1
        ? Response.json({ detail: 'permission denied' }, { status: 403 })
        : Response.json(directoryListing('/library'))
    },
  })
  const { container } = renderApp(
    <FolderBrowser initialPath={undefined} onClose={onClose} onSelect={onSelect} />,
  )

  expect(await screen.findByRole('alert')).toHaveTextContent('permission denied')
  expect(screen.getByRole('button', { name: 'Select folder' })).toBeDisabled()
  await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
  expect(await screen.findByText('/library')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Select folder' })).toBeEnabled()
  expect(attempts).toBe(2)
  expect(onClose).not.toHaveBeenCalled()
  expect(onSelect).not.toHaveBeenCalled()
  await expectNoAccessibilityViolations(container)
})

test('a read-only location explains the restriction and cannot be selected', async () => {
  const onSelect = vi.fn()
  stubHost({
    '/api/v1/filesystem/directories': json(
      directoryListing('/read-only', [], { parent: '/', writable: false }),
    ),
  })
  const { container } = renderApp(
    <FolderBrowser initialPath="/read-only" onClose={vi.fn()} onSelect={onSelect} />,
  )

  expect(
    await screen.findByText('Solarr cannot write to this folder. Choose a writable location.'),
  ).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Select folder' })).toBeDisabled()
  await userEvent.click(screen.getByRole('button', { name: 'Select folder' }))
  expect(onSelect).not.toHaveBeenCalled()
  await expectNoAccessibilityViolations(container)
})
