import { QueryClient, useQuery } from '@tanstack/react-query'
import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type {
  FileOrganizationEntryResponse,
  FileOrganizationOperationResponse,
} from '../api/generated/types.gen'
import { renderApp } from '../test/render'
import { TitleMenu } from './target-header'

const show = { key: 'show', owner: 'tv', title: 'Show' }

type Handler = (request: Request) => Response | Promise<Response>
type Routes = Readonly<Record<string, unknown>>

function entry(
  id: string,
  status: FileOrganizationEntryResponse['status'] = 'ready',
  overrides: Partial<FileOrganizationEntryResponse> = {},
): FileOrganizationEntryResponse {
  return {
    destination: `/library/show/Season 01/Show - ${id}.mkv`,
    id,
    item_keys: [id],
    item_labels: [id.toUpperCase()],
    message: '',
    source: `/library/show/${id}.mkv`,
    status,
    ...overrides,
  }
}

function operation(
  entries: FileOrganizationEntryResponse[],
  overrides: Partial<FileOrganizationOperationResponse> = {},
): FileOrganizationOperationResponse {
  return {
    created: '2026-09-26T12:00:00Z',
    entries,
    id: 'organize-1',
    job_id: null,
    selected_entry_ids: [],
    state: 'previewed',
    target: { key: 'show', owner: 'tv' },
    ...overrides,
  }
}

function previewOf(routes: Routes): unknown {
  const listed = routes['GET /api/v1/file-organization']
  return typeof listed === 'object' && listed !== null && 'operations' in listed
    ? (listed.operations as readonly unknown[])[0]
    : undefined
}

function stubHost(routes: Routes) {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      requests.push(request.clone())
      const url = new URL(request.url)
      const route = `${request.method} ${url.pathname}`
      // Opening the review asks for a preview. A host whose files have not
      // changed answers as the latest operation does, unless a test says more.
      const answer =
        routes[route] ??
        (route === 'POST /api/v1/file-organization/preview' ? previewOf(routes) : undefined)
      if (typeof answer === 'function') return (answer as Handler)(request)
      if (answer === undefined)
        return Response.json({ detail: `no route for ${route}` }, { status: 404 })
      return Response.json(answer)
    }),
  )
  return requests
}

afterEach(() => vi.unstubAllGlobals())

/** The header's close control, which stays reachable while Apply is disabled. */
async function closeOrganization(dialog: HTMLElement) {
  const [close] = within(dialog).getAllByRole('button', { name: 'Dismiss' })
  if (close === undefined) throw new Error('the review has no close control')
  await userEvent.click(close)
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
}

async function openOrganization() {
  await userEvent.click(await screen.findByRole('button', { name: 'More actions for Show' }))
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Organize files' }))
  return screen.findByRole('dialog', { name: 'Organize files' })
}

test('the review stays closed until the title menu opens it, and Escape returns focus', async () => {
  const preview = operation([entry('one')])
  const requests = stubHost({
    'GET /api/v1/file-organization': { operations: [preview] },
    'GET /api/v1/file-organization/organize-1': preview,
  })
  renderApp(<TitleMenu detail={show} />)

  const trigger = await screen.findByRole('button', { name: 'More actions for Show' })
  await waitFor(() =>
    expect(
      requests.some((request) => new URL(request.url).pathname === '/api/v1/file-organization'),
    ).toBe(true),
  )
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Preview again' })).not.toBeInTheDocument()
  expect(
    requests.some(
      (request) => new URL(request.url).pathname === '/api/v1/file-organization/organize-1',
    ),
  ).toBe(false)

  // Nothing unresolved: no second way in beside the menu.
  expect(screen.queryByRole('button', { name: /^Organize files/ })).not.toBeInTheDocument()

  trigger.focus()
  await userEvent.keyboard('{Enter}')
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Organize files' }))
  const dialog = await screen.findByRole('dialog', { name: 'Organize files' })
  expect(within(dialog).getByText(/move only the files you approve/)).toBeInTheDocument()
  expect(await within(dialog).findByText('ONE')).toBeInTheDocument()

  await userEvent.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  await waitFor(() => expect(trigger).toHaveFocus())
})

test.each([
  { expected: 'Some files failed', state: 'partial' as const, tone: 'attention' },
  { expected: 'Interrupted', state: 'interrupted' as const, tone: 'critical' },
  { expected: 'Waiting to organize', state: 'queued' as const, tone: 'attention' },
  { expected: 'Organizing', state: 'running' as const, tone: 'attention' },
])(
  'the title names a $state latest organization after reload, and opens it',
  async ({ expected, state, tone }) => {
    const latest = operation([entry('one', 'failed')], {
      selected_entry_ids: ['one'],
      state,
    })
    stubHost({ 'GET /api/v1/file-organization': { operations: [latest] } })
    renderApp(<TitleMenu detail={show} />)

    const trigger = await screen.findByRole('button', { name: `Organize files, ${expected}` })
    expect(within(trigger).getByText(expected)).toHaveAttribute('data-tone', tone)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    await userEvent.click(trigger)
    expect(await screen.findByRole('dialog', { name: 'Organize files' })).toBeInTheDocument()
  },
)

test('a preview the host no longer has cannot be applied', async () => {
  const preview = operation([entry('one')])
  let gone = false
  stubHost({
    'GET /api/v1/file-organization': { operations: [preview] },
    'GET /api/v1/file-organization/organize-1': () =>
      gone
        ? Response.json({ detail: 'unknown file organization' }, { status: 404 })
        : Response.json(preview),
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  renderApp(<TitleMenu detail={show} />, { queryClient })
  const dialog = await openOrganization()
  expect(await within(dialog).findByText('ONE')).toBeInTheDocument()

  gone = true
  await act(() => queryClient.invalidateQueries())
  expect(await within(dialog).findByText('unknown file organization')).toBeInTheDocument()
  expect(within(dialog).queryByText('ONE')).not.toBeInTheDocument()
  expect(within(dialog).getByRole('button', { name: 'Try again' })).toBeEnabled()
})

test('a closed review lets a running organization settle and refreshes the target once', async () => {
  const running = operation([entry('one')], {
    id: 'closed-running',
    selected_entry_ids: ['one'],
    state: 'running',
  })
  const completed = operation([entry('one', 'moved')], {
    id: 'closed-running',
    selected_entry_ids: ['one'],
    state: 'completed',
  })
  let listReads = 0
  const requests = stubHost({
    'GET /api/v1/file-organization': () => {
      listReads += 1
      return Response.json({ operations: [listReads === 1 ? running : completed] })
    },
    'GET /target-probe': {},
  })
  function TargetCacheProbe() {
    useQuery({
      queryFn: async () => fetch(new Request('http://host/target-probe')),
      queryKey: ['target', 'tv', 'show'],
    })
    return null
  }
  renderApp(
    <>
      <TargetCacheProbe />
      <TitleMenu detail={show} />
    </>,
  )

  expect(
    await screen.findByRole('button', { name: 'Organize files, Organizing' }),
  ).toBeInTheDocument()
  await waitFor(
    () => expect(screen.queryByRole('button', { name: /^Organize files/ })).not.toBeInTheDocument(),
    { timeout: 4_000 },
  )
  const paths = () => requests.map((request) => new URL(request.url).pathname)
  await waitFor(() => expect(paths().filter((path) => path === '/target-probe')).toHaveLength(2))
  await new Promise((resolve) => setTimeout(resolve, 2_200))
  expect(paths().filter((path) => path === '/target-probe')).toHaveLength(2)
  expect(paths().filter((path) => path === '/api/v1/file-organization')).toHaveLength(2)
  expect(paths()).not.toContain('/api/v1/file-organization/closed-running')
}, 9_000)

test('an approval that settles while the review is closed is not offered again', async () => {
  const preview = operation([entry('one'), entry('two')])
  const queued = operation(preview.entries, { selected_entry_ids: ['one'], state: 'queued' })
  let applied = false
  let answer: () => void = () => undefined
  const requests = stubHost({
    'GET /api/v1/file-organization': () =>
      Response.json({ operations: [applied ? queued : preview] }),
    'GET /api/v1/file-organization/organize-1': () => Response.json(applied ? queued : preview),
    'POST /api/v1/file-organization/organize-1/apply': () =>
      new Promise<Response>((resolve) => {
        answer = () => {
          applied = true
          resolve(Response.json(queued, { status: 202 }))
        }
      }),
  })
  renderApp(<TitleMenu detail={show} />)

  let dialog = await openOrganization()
  await userEvent.click(await within(dialog).findByRole('checkbox', { name: /two\.mkv/ }))
  await userEvent.click(within(dialog).getByRole('button', { name: 'Apply 1 file' }))
  await closeOrganization(dialog)

  // Reopened while the approval is still in flight: nothing can be sent twice.
  dialog = await openOrganization()
  expect(await within(dialog).findByRole('button', { name: 'Apply 1 file' })).toBeDisabled()
  expect(within(dialog).getByRole('checkbox', { name: /one\.mkv/ })).toBeChecked()
  expect(within(dialog).getByRole('checkbox', { name: /two\.mkv/ })).not.toBeChecked()
  expect(within(dialog).getByRole('button', { name: 'Preview again' })).toBeDisabled()
  await closeOrganization(dialog)

  answer()
  expect(
    await screen.findByRole('button', { name: 'Organize files, Waiting to organize' }),
  ).toBeInTheDocument()
  dialog = await openOrganization()
  expect(await within(dialog).findByText('Waiting to organize')).toBeInTheDocument()
  expect(within(dialog).queryByRole('button', { name: /^Apply/ })).not.toBeInTheDocument()
  expect(
    requests.filter(
      (request) =>
        request.method === 'POST' &&
        new URL(request.url).pathname === '/api/v1/file-organization/organize-1/apply',
    ),
  ).toHaveLength(1)
})

test('a network failure while the review is closed keeps the exact retry for reopening', async () => {
  const preview = operation([entry('one'), entry('two')])
  let attempts = 0
  let fail: () => void = () => undefined
  const requests = stubHost({
    'GET /api/v1/file-organization': { operations: [preview] },
    'GET /api/v1/file-organization/organize-1': preview,
    'POST /api/v1/file-organization/organize-1/apply': () => {
      attempts += 1
      if (attempts === 1)
        return new Promise<Response>((_, reject) => {
          fail = () => reject(new TypeError('NetworkError when attempting to fetch resource.'))
        })
      return Response.json(
        operation(preview.entries, { selected_entry_ids: ['two'], state: 'queued' }),
        { status: 202 },
      )
    },
  })
  renderApp(<TitleMenu detail={show} />)

  let dialog = await openOrganization()
  await userEvent.click(await within(dialog).findByRole('checkbox', { name: /one\.mkv/ }))
  await userEvent.click(within(dialog).getByRole('button', { name: 'Apply 1 file' }))
  await closeOrganization(dialog)
  fail()

  dialog = await openOrganization()
  expect(
    await within(dialog).findByText('NetworkError when attempting to fetch resource.'),
  ).toBeInTheDocument()
  const retry = within(dialog).getByRole('button', { name: 'Retry the same 1 approved file' })
  expect(within(dialog).getByRole('button', { name: 'Apply 1 file' })).toBeDisabled()
  await userEvent.click(retry)
  await waitFor(() => expect(attempts).toBe(2))

  const bodies = await Promise.all(
    requests
      .filter(
        (request) =>
          request.method === 'POST' &&
          new URL(request.url).pathname === '/api/v1/file-organization/organize-1/apply',
      )
      .map((request) => request.json()),
  )
  expect(bodies).toEqual([{ entry_ids: ['two'] }, { entry_ids: ['two'] }])
})

test('a completed latest operation leaves the header action quiet', async () => {
  const latest = operation([entry('one', 'moved')], {
    selected_entry_ids: ['one'],
    state: 'completed',
  })
  stubHost({
    'GET /api/v1/file-organization': { operations: [latest] },
    'GET /api/v1/file-organization/organize-1': latest,
  })
  renderApp(<TitleMenu detail={show} />)

  const dialog = await openOrganization()
  expect(await within(dialog).findByText('Completed')).toBeInTheDocument()
  await closeOrganization(dialog)
  expect(screen.queryByRole('button', { name: /^Organize files/ })).not.toBeInTheDocument()
  expect(screen.queryByText('Completed')).not.toBeInTheDocument()
})

test('applies only approved physical files while keeping grouped items together', async () => {
  const preview = operation([
    entry('pack', 'ready', { item_keys: ['s01e01', 's01e02'], item_labels: ['S01E01', 'S01E02'] }),
    entry('single'),
  ])
  const requests = stubHost({
    'GET /api/v1/file-organization': { operations: [preview] },
    'GET /api/v1/file-organization/organize-1': preview,
    'POST /api/v1/file-organization/organize-1/apply': operation(preview.entries, {
      selected_entry_ids: ['pack'],
      state: 'queued',
    }),
  })
  renderApp(<TitleMenu detail={show} />)
  await openOrganization()

  expect(await screen.findByText('S01E01, S01E02')).toBeInTheDocument()
  expect(screen.getAllByText('Now')).toHaveLength(2)
  expect(screen.getAllByText('Becomes')).toHaveLength(2)
  // The folder is said once, so a line is the part that differs.
  expect(screen.getByText('In /library/show/')).toBeInTheDocument()
  expect(screen.getByText('Season 01/Show - single.mkv')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('checkbox', { name: /single\.mkv/ }))
  await userEvent.click(screen.getByRole('button', { name: 'Apply 1 file' }))

  await waitFor(() =>
    expect(
      requests.filter(
        (request) =>
          request.method === 'POST' &&
          new URL(request.url).pathname === '/api/v1/file-organization/organize-1/apply',
      ),
    ).toHaveLength(1),
  )
  const sent = requests.find(
    (request) =>
      request.method === 'POST' &&
      new URL(request.url).pathname === '/api/v1/file-organization/organize-1/apply',
  )
  expect(await sent?.json()).toEqual({ entry_ids: ['pack'] })
})

test('reload can reopen and retry an older partial operation after a newer preview', async () => {
  const older = operation(
    [
      entry('moved', 'moved'),
      entry('collision', 'failed', { message: 'The configured destination already exists.' }),
    ],
    {
      created: '2026-09-25T12:00:00Z',
      id: '5b0c2e9f7a4d4c1e8f3a6b2d9c7e1f04',
      selected_entry_ids: ['moved', 'collision'],
      state: 'partial',
    },
  )
  const newest = operation([entry('newest')], {
    created: '2026-09-26T12:00:00Z',
    id: 'a3e8d1c6b2f94e7a9c5d0b8f6e4a2c13',
  })
  const requests = stubHost({
    'GET /api/v1/file-organization': { operations: [newest, older] },
    'GET /api/v1/file-organization/a3e8d1c6b2f94e7a9c5d0b8f6e4a2c13': newest,
    'GET /api/v1/file-organization/5b0c2e9f7a4d4c1e8f3a6b2d9c7e1f04': older,
    'POST /api/v1/file-organization/5b0c2e9f7a4d4c1e8f3a6b2d9c7e1f04/retry': operation(
      older.entries,
      {
        id: older.id,
        selected_entry_ids: older.selected_entry_ids,
        state: 'queued',
      },
    ),
  })
  renderApp(<TitleMenu detail={show} />)
  await openOrganization()

  expect(await screen.findByText('NEWEST')).toBeInTheDocument()
  await userEvent.click(screen.getByLabelText('Recent organization operation'))
  await userEvent.click(await screen.findByRole('option', { name: /· Some files failed$/ }))
  expect(await screen.findByText('Some files failed')).toBeInTheDocument()
  expect(screen.getByText('The configured destination already exists.')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Retry failed files' }))

  await waitFor(() =>
    expect(
      requests.some(
        (request) =>
          request.method === 'POST' &&
          new URL(request.url).pathname ===
            '/api/v1/file-organization/5b0c2e9f7a4d4c1e8f3a6b2d9c7e1f04/retry',
      ),
    ).toBe(true),
  )
  const listRequest = requests.find(
    (request) => new URL(request.url).pathname === '/api/v1/file-organization',
  )
  expect(new URL(listRequest?.url ?? 'http://host').searchParams.get('limit')).toBe('10')
})

test('a stale refusal explains that a new preview is required', async () => {
  const preview = operation([entry('one'), entry('two')])
  const refreshed = operation([entry('fresh')], { id: 'organize-2' })
  let previews = 0
  const requests = stubHost({
    'GET /api/v1/file-organization': { operations: [preview] },
    'GET /api/v1/file-organization/organize-1': preview,
    'GET /api/v1/file-organization/organize-2': refreshed,
    'POST /api/v1/file-organization/preview': () => {
      previews += 1
      return Response.json(previews === 1 ? preview : refreshed)
    },
    'POST /api/v1/file-organization/organize-1/apply': async () => {
      return Response.json({ detail: 'The preview is stale. Preview again.' }, { status: 409 })
    },
  })
  renderApp(<TitleMenu detail={show} />)
  await openOrganization()

  await userEvent.click(await screen.findByRole('checkbox', { name: /two\.mkv/ }))
  await userEvent.click(screen.getByRole('button', { name: 'Apply 1 file' }))
  expect(await screen.findByText('The preview is stale. Preview again.')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Retry the same/ })).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Preview again' })).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: /one\.mkv/ })).toBeDisabled()
  // Disabled while it holds focus, it keeps it.
  expect(screen.getByRole('button', { name: 'Apply 1 file' })).toHaveFocus()
  expect(screen.getByRole('button', { name: 'Apply 1 file' })).toHaveAttribute(
    'aria-disabled',
    'true',
  )

  await userEvent.click(within(screen.getByRole('alert')).getByRole('button', { name: 'Dismiss' }))
  expect(screen.getByRole('checkbox', { name: /one\.mkv/ })).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Apply 1 file' })).toBeDisabled()

  await userEvent.click(screen.getByRole('button', { name: 'Preview again' }))
  expect(await screen.findByText('FRESH')).toBeInTheDocument()
  expect(screen.queryByText('The preview is stale. Preview again.')).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Apply 1 file' })).toBeEnabled()

  const applies = requests.filter(
    (request) =>
      request.method === 'POST' &&
      new URL(request.url).pathname === '/api/v1/file-organization/organize-1/apply',
  )
  expect(applies).toHaveLength(1)
  expect(await applies[0]?.json()).toEqual({ entry_ids: ['one'] })
})

test('a network failure retries the exact approved selection without recomputing it', async () => {
  const preview = operation([entry('one'), entry('two')])
  const older = operation([entry('older', 'moved')], { id: 'older-receipt', state: 'completed' })
  let attempts = 0
  const requests = stubHost({
    'GET /api/v1/file-organization': { operations: [preview, older] },
    'GET /api/v1/file-organization/organize-1': preview,
    'GET /api/v1/file-organization/older-receipt': older,
    'POST /api/v1/file-organization/organize-1/apply': () => {
      attempts += 1
      if (attempts === 1) throw new TypeError('NetworkError when attempting to fetch resource.')
      return Response.json(
        operation(preview.entries, { selected_entry_ids: ['one'], state: 'queued' }),
        { status: 202 },
      )
    },
  })
  renderApp(<TitleMenu detail={show} />)
  await openOrganization()

  await userEvent.click(await screen.findByRole('checkbox', { name: /two\.mkv/ }))
  await userEvent.click(screen.getByRole('button', { name: 'Apply 1 file' }))
  expect(
    await screen.findByText('NetworkError when attempting to fetch resource.'),
  ).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: /one\.mkv/ })).toBeDisabled()
  expect(screen.getByRole('checkbox', { name: /two\.mkv/ })).toBeDisabled()
  // Disabled while it holds focus, it keeps it.
  expect(screen.getByRole('button', { name: 'Apply 1 file' })).toHaveFocus()
  expect(screen.getByRole('button', { name: 'Apply 1 file' })).toHaveAttribute(
    'aria-disabled',
    'true',
  )
  expect(screen.getByLabelText('Recent organization operation')).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Preview again' })).toBeDisabled()
  await userEvent.click(within(screen.getByRole('alert')).getByRole('button', { name: 'Dismiss' }))
  expect(screen.getByLabelText('Recent organization operation')).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Preview again' })).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Retry the same 1 approved file' })).toBeEnabled()
  await userEvent.click(screen.getByRole('button', { name: 'Retry the same 1 approved file' }))
  await waitFor(() => expect(attempts).toBe(2))

  const bodies = await Promise.all(
    requests
      .filter(
        (request) =>
          request.method === 'POST' &&
          new URL(request.url).pathname === '/api/v1/file-organization/organize-1/apply',
      )
      .map((request) => request.json()),
  )
  expect(bodies).toEqual([{ entry_ids: ['one'] }, { entry_ids: ['one'] }])
})

test('uses a running operation’s fresh detail state instead of its stale receipt summary', async () => {
  const summary = operation([entry('one')], { id: 'changing-state', state: 'queued' })
  const detail = operation([entry('one')], { id: 'changing-state', state: 'completed' })
  const older = operation([entry('older')], { id: 'older-state', state: 'partial' })
  stubHost({
    'GET /api/v1/file-organization': { operations: [summary, older] },
    'GET /api/v1/file-organization/changing-state': detail,
  })
  renderApp(<TitleMenu detail={show} />)
  await openOrganization()

  await waitFor(() => expect(screen.getByRole('button', { name: 'Preview again' })).toBeEnabled())
  await userEvent.click(screen.getByLabelText('Recent organization operation'))
  expect(await screen.findByRole('option', { name: /Completed/ })).toBeInTheDocument()
})

test('refreshes the target and recent receipts once when polling reaches a terminal state', async () => {
  const queued = operation([entry('one')], { id: 'polling-operation', state: 'queued' })
  const completed = operation([entry('one', 'moved')], {
    id: 'polling-operation',
    selected_entry_ids: ['one'],
    state: 'completed',
  })
  let operationReads = 0
  const requests = stubHost({
    'GET /api/v1/file-organization': { operations: [queued] },
    'GET /api/v1/file-organization/polling-operation': () => {
      operationReads += 1
      return Response.json(operationReads === 1 ? queued : completed)
    },
    'GET /target-probe': {},
  })
  function TargetCacheProbe() {
    useQuery({
      queryFn: async () => fetch(new Request('http://host/target-probe')),
      queryKey: ['target', 'tv', 'show'],
    })
    return null
  }
  renderApp(
    <>
      <TargetCacheProbe />
      <TitleMenu detail={show} />
    </>,
  )
  const dialog = await openOrganization()

  expect(await within(dialog).findByText('Waiting to organize')).toBeInTheDocument()
  expect(await within(dialog).findByText('Completed', {}, { timeout: 4_000 })).toBeInTheDocument()
  await waitFor(
    () => {
      const paths = requests.map((request) => new URL(request.url).pathname)
      expect(paths.filter((path) => path === '/target-probe')).toHaveLength(2)
      // The header action's read, the review's fresh read as it opens, and
      // the one refresh after the terminal state.
      expect(paths.filter((path) => path === '/api/v1/file-organization')).toHaveLength(3)
    },
    { timeout: 4_000 },
  )
}, 6_000)

test('changing targets discards a preview created for the previous target', async () => {
  const first = operation([entry('first-created')], {
    id: 'organize-first',
    target: { key: 'first', owner: 'tv' },
  })
  const second = operation([entry('second-retained')], {
    id: 'organize-second',
    target: { key: 'second', owner: 'tv' },
  })
  stubHost({
    'GET /api/v1/file-organization': (request: Request) => {
      const key = new URL(request.url).searchParams.get('key')
      return Response.json({ operations: key === 'second' ? [second] : [] })
    },
    'GET /api/v1/file-organization/organize-first': first,
    'GET /api/v1/file-organization/organize-second': second,
    'POST /api/v1/file-organization/preview': async (request: Request) => {
      const { target } = (await request.json()) as { target: { key: string } }
      return Response.json(target.key === 'second' ? second : first)
    },
  })
  function TargetSwitcher() {
    const [key, setKey] = useState('first')
    return (
      <>
        <button onClick={() => setKey('second')} type="button">
          Open second title
        </button>
        <TitleMenu detail={{ ...show, key }} key={`tv/${key}`} />
      </>
    )
  }

  renderApp(<TargetSwitcher />)

  await openOrganization()
  expect(await screen.findByText('FIRST-CREATED')).toBeInTheDocument()

  await userEvent.keyboard('{Escape}')
  await userEvent.click(screen.getByRole('button', { name: 'Open second title' }))
  await openOrganization()
  expect(await screen.findByText('SECOND-RETAINED')).toBeInTheDocument()
  expect(screen.queryByText('FIRST-CREATED')).not.toBeInTheDocument()
})

test('blocked and unchanged files explain themselves without an apply action', async () => {
  const preview = operation([
    entry('same', 'unchanged', { message: 'The configured name already matches.' }),
    entry('cross-device', 'blocked', {
      destination: null,
      message: 'The file cannot be moved across filesystems.',
    }),
  ])
  stubHost({
    'GET /api/v1/file-organization': { operations: [preview] },
    'GET /api/v1/file-organization/organize-1': preview,
  })
  renderApp(<TitleMenu detail={show} />)
  await openOrganization()

  expect(
    await screen.findByText('The file cannot be moved across filesystems.'),
  ).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Apply/ })).not.toBeInTheDocument()
  expect(screen.queryByRole('checkbox', { name: /that would move/ })).not.toBeInTheDocument()
  const list = screen.getByRole('list', { name: 'What would move' })
  // A file that is already right is counted, not listed.
  expect(within(list).getAllByRole('listitem')).toHaveLength(1)
  expect(screen.getByText('2 files, 1 already named right')).toBeInTheDocument()
})

test('opening previews the files as they are now, and says when nothing would move', async () => {
  const earlier = operation([entry('one')], { id: 'earlier' })
  const now = operation([entry('one', 'unchanged'), entry('two', 'unchanged')], { id: 'now' })
  const requests = stubHost({
    'GET /api/v1/file-organization': { operations: [earlier] },
    'GET /api/v1/file-organization/now': now,
    'POST /api/v1/file-organization/preview': now,
  })
  renderApp(<TitleMenu detail={show} />)
  const dialog = await openOrganization()

  expect(await within(dialog).findByText('Nothing to rename')).toBeInTheDocument()
  expect(within(dialog).getByText(/^All 2 files of this title already have/)).toBeInTheDocument()
  expect(within(dialog).queryByRole('checkbox')).not.toBeInTheDocument()
  // The earlier look is not offered beside what was done.
  expect(within(dialog).queryByLabelText('Recent organization operation')).not.toBeInTheDocument()
  expect(requests.filter((request) => request.method === 'POST')).toHaveLength(1)
})

test('opening over a stopped organization shows that, not a new preview', async () => {
  const stopped = operation([entry('one', 'failed', { message: 'disk full' })], {
    selected_entry_ids: ['one'],
    state: 'partial',
  })
  const requests = stubHost({
    'GET /api/v1/file-organization': { operations: [stopped] },
    'GET /api/v1/file-organization/organize-1': stopped,
  })
  renderApp(<TitleMenu detail={show} />)
  const dialog = await openOrganization()

  expect(await within(dialog).findByText('disk full')).toBeInTheDocument()
  expect(within(dialog).getByRole('button', { name: 'Retry failed files' })).toBeEnabled()
  expect(requests.filter((request) => request.method === 'POST')).toHaveLength(0)
})

test('long previews page files without changing selections on hidden pages', async () => {
  const entries = Array.from({ length: 51 }, (_, index) => entry(`file-${index + 1}`))
  const preview = operation(entries)
  stubHost({
    'GET /api/v1/file-organization': { operations: [preview] },
    'GET /api/v1/file-organization/organize-1': preview,
  })
  renderApp(<TitleMenu detail={show} />)
  await openOrganization()

  const list = await screen.findByRole('list', { name: 'What would move' })
  expect(within(list).getAllByRole('listitem')).toHaveLength(50)
  expect(screen.getByRole('button', { name: 'Apply 51 files' })).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
  expect(within(list).getAllByRole('listitem')).toHaveLength(1)
  await userEvent.click(screen.getByRole('checkbox', { name: /file-51\.mkv/ }))
  expect(screen.getByRole('button', { name: 'Apply 50 files' })).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Previous page' }))
  expect(within(list).getAllByRole('listitem')).toHaveLength(50)
})

test('an empty target explains that no managed files can be organized', async () => {
  const empty = operation([])
  stubHost({
    'GET /api/v1/file-organization': { operations: [empty] },
    'GET /api/v1/file-organization/organize-1': empty,
  })
  renderApp(<TitleMenu detail={show} />)
  await openOrganization()

  expect(await screen.findByText('No managed files to organize')).toBeInTheDocument()
  expect(screen.getByText(/no recorded files/)).toBeInTheDocument()
})
