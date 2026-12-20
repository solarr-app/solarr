import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { LibrarySearch } from '../routing/state'
import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp } from '../test/render'
import { LibraryPage } from './library-page'

/**
 * Coverage of the Phase 3.4 bulk monitoring and profile edits.
 *
 * The selection is driven the way a person drives it — row boxes and the
 * whole-page box — and every test goes through the review step, because the
 * review step is the acceptance: the exact titles about to change are named
 * before anything is sent. The partial-failure test is the other half: the
 * host applies what it can, and what it could not is reported per target.
 */

type Handler = (request: Request, url: URL) => Response | Promise<Response>

function stubHost(handlers: Readonly<Record<string, Handler>>): { requests: Request[] } {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      requests.push(request.clone())
      const url = new URL(request.url)
      const handler = handlers[url.pathname]
      if (handler === undefined)
        return Promise.resolve(Response.json({ detail: 'no route' }, { status: 404 }))
      return Promise.resolve(handler(request, url))
    }),
  )
  return { requests }
}

function json(body: unknown, status = 200): Handler {
  return () => Response.json(body, { status })
}

function sent(requests: readonly Request[], method: string, path: string): Request[] {
  return requests.filter(
    (request) => request.method === method && new URL(request.url).pathname === path,
  )
}

const librarySearch: LibrarySearch = {
  descending: false,
  kind: undefined,
  monitored: undefined,
  query: undefined,
  sort: 'title',
}

function row(key: string, title: string, owner = 'movie') {
  return {
    details: null,
    file_count: 0,
    item_count: 1,
    key,
    kind: owner === 'movie' ? 'movie' : 'series',
    missing_count: 1,
    monitored: true,
    owner,
    poster: false,
    target: `${owner}/${key}`,
    title,
    year: 1982,
  }
}

const library = {
  items: [
    row('movie:v1:W1sidG1kYiIsIjc4Il1d', 'Blade Runner'),
    row('series:v1:W1sidHZkYiIsIjgxMTg5Il1d', 'Show Name', 'tv'),
  ],
  page: 1,
  page_size: 50,
  pages: 1,
  total: 2,
}

const profiles = [
  {
    cutoff: null,
    cutoff_format_score: 0,
    format_scores: {},
    groups: [['webdl-1080p']],
    id: 1,
    key: 'web',
    language: null,
    min_format_score: 0,
    min_upgrade_format_score: 1,
    name: 'Web',
    upgrade_allowed: true,
  },
]

afterEach(() => {
  vi.unstubAllGlobals()
})

/** The bulk panel, so a control here is never confused with a page filter. */
function panel(): HTMLElement {
  return screen.getByRole('region', { name: 'Edit the selected titles' })
}

async function selectEverything(): Promise<void> {
  await userEvent.click(await screen.findByRole('checkbox', { name: 'Select every title shown' }))
}

async function openEditor(): Promise<HTMLElement> {
  await userEvent.click(within(panel()).getByRole('button', { name: 'Edit the selected titles' }))
  return await screen.findByRole('dialog', { name: 'Edit the selected titles' })
}

test('a bulk edit names every title it will change before it sends anything', async () => {
  const { requests } = stubHost({
    '/api/v1/library': json(library),
    '/api/v1/library/bulk-edit': json({
      applied: 2,
      failed: 0,
      outcomes: [
        { applied: true, error: null, target: 'movie/movie:v1:W1sidG1kYiIsIjc4Il1d' },
        { applied: true, error: null, target: 'tv/series:v1:W1sidHZkYiIsIjgxMTg5Il1d' },
      ],
    }),
    '/api/v1/quality-profiles': json(profiles),
  })
  const { container } = renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />)

  await selectEverything()
  expect(await screen.findByText('2 titles selected')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
  const editor = await openEditor()

  // Nothing can be reviewed until a change is actually stated.
  expect(within(editor).getByRole('button', { name: 'Review the change' })).toBeDisabled()

  await userEvent.click(within(editor).getByRole('button', { name: /Monitoring/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'Stop monitoring them' }))
  await userEvent.click(within(editor).getByRole('button', { name: /Quality profile/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'Web' }))
  await userEvent.click(screen.getByRole('button', { name: 'Review the change' }))

  const review = within(editor)
  expect(review.getByText('These titles will change')).toBeInTheDocument()
  expect(review.getByText('Blade Runner')).toBeInTheDocument()
  expect(review.getByText('Show Name')).toBeInTheDocument()
  // Reviewing sends nothing.
  expect(sent(requests, 'POST', '/api/v1/library/bulk-edit')).toHaveLength(0)

  await userEvent.click(screen.getByRole('button', { name: 'Apply to 2 titles' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/library/bulk-edit')).toHaveLength(1))
  expect(await sent(requests, 'POST', '/api/v1/library/bulk-edit')[0]?.json()).toEqual({
    monitored: false,
    profile: 'web',
    targets: ['movie/movie:v1:W1sidG1kYiIsIjc4Il1d', 'tv/series:v1:W1sidHZkYiIsIjgxMTg5Il1d'],
  })
  expect(await screen.findByText('2 of 2 titles were edited.')).toBeInTheDocument()
  // A clean run clears the selection and its editor: the edit is done, and
  // leaving forty rows ticked invites a second, unintended edit.
  await waitFor(() => {
    expect(screen.queryByText('2 titles selected')).toBeNull()
  })
})

test('an unstated edit is not sent, and the default profile is sent as a cleared one', async () => {
  const { requests } = stubHost({
    '/api/v1/library': json(library),
    '/api/v1/library/bulk-edit': json({
      applied: 1,
      failed: 0,
      outcomes: [{ applied: true, error: null, target: 'movie/movie:v1:W1sidG1kYiIsIjc4Il1d' }],
    }),
    '/api/v1/quality-profiles': json(profiles),
  })
  renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />)

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Select Blade Runner' }))
  const editor = await openEditor()
  await userEvent.click(within(editor).getByRole('button', { name: /Quality profile/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'Use the default profile' }))
  await userEvent.click(screen.getByRole('button', { name: 'Review the change' }))
  await userEvent.click(screen.getByRole('button', { name: 'Apply to 1 titles' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/library/bulk-edit')).toHaveLength(1))
  // `monitored` is absent, not false: nothing was said about it. `profile` is
  // null, which is what the host reads as "inherit the default again".
  expect(await sent(requests, 'POST', '/api/v1/library/bulk-edit')[0]?.json()).toEqual({
    profile: null,
    targets: ['movie/movie:v1:W1sidG1kYiIsIjc4Il1d'],
  })
})

test('a partly stale selection reports the targets the host could not edit', async () => {
  stubHost({
    '/api/v1/library': json(library),
    '/api/v1/library/bulk-edit': json({
      applied: 1,
      failed: 1,
      outcomes: [
        { applied: true, error: null, target: 'movie/movie:v1:W1sidG1kYiIsIjc4Il1d' },
        {
          applied: false,
          error: 'no media module owns tv titles',
          target: 'tv/series:v1:W1sidHZkYiIsIjgxMTg5Il1d',
        },
      ],
    }),
    '/api/v1/quality-profiles': json(profiles),
  })
  const { container } = renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />)

  await selectEverything()
  const editor = await openEditor()
  await userEvent.click(within(editor).getByRole('button', { name: /Monitoring/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'Monitor them' }))
  await userEvent.click(screen.getByRole('button', { name: 'Review the change' }))
  await userEvent.click(screen.getByRole('button', { name: 'Apply to 2 titles' }))

  expect(await screen.findByText('1 of 2 titles were edited.')).toBeInTheDocument()
  // Named by the title the selection showed, not the target key.
  expect(screen.getByText('Show Name: no media module owns tv titles')).toBeInTheDocument()
  // The selection survives a partial failure, so the failed rows can be looked
  // at rather than silently dropped.
  expect(screen.getByText('2 titles selected')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('an answer for a target nobody selected is named neutrally, not by its key', async () => {
  stubHost({
    '/api/v1/library': json(library),
    '/api/v1/library/bulk-edit': json({
      applied: 0,
      failed: 1,
      outcomes: [
        {
          applied: false,
          error: 'this title is not in the library',
          target: 'tv/series:v1:W1sidHZkYiIsIjcwNzI2Il1d',
        },
      ],
    }),
    '/api/v1/quality-profiles': json(profiles),
  })
  renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />)

  await selectEverything()
  const editor = await openEditor()
  await userEvent.click(within(editor).getByRole('button', { name: /Monitoring/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'Monitor them' }))
  await userEvent.click(screen.getByRole('button', { name: 'Review the change' }))
  await userEvent.click(screen.getByRole('button', { name: 'Apply to 2 titles' }))

  expect(
    await screen.findByText('Unknown title: this title is not in the library'),
  ).toBeInTheDocument()
})

test('a rejected bulk edit reports its error inside the still-open editor', async () => {
  stubHost({
    '/api/v1/library': json(library),
    '/api/v1/library/bulk-edit': json({ detail: 'controlled edit refusal' }, 409),
    '/api/v1/quality-profiles': json(profiles),
  })
  renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />)

  await selectEverything()
  const editor = await openEditor()
  await userEvent.click(within(editor).getByRole('button', { name: /Monitoring/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'Monitor them' }))
  await userEvent.click(within(editor).getByRole('button', { name: 'Review the change' }))
  await userEvent.click(within(editor).getByRole('button', { name: 'Apply to 2 titles' }))

  const alert = await within(editor).findByRole('alert')
  expect(alert).toHaveTextContent('controlled edit refusal')
  expect(screen.getByRole('dialog', { name: 'Edit the selected titles' })).toBe(editor)
})

test('selecting a row does not push the list down the screen', async () => {
  stubHost({
    '/api/v1/library': json(library),
    '/api/v1/quality-profiles': json(profiles),
  })
  renderApp(<LibraryPage onSearch={() => {}} search={{ ...librarySearch, view: 'list' }} />)

  const toolbar = await screen.findByRole('region', { name: 'Edit the selected titles' })
  await selectEverything()

  // The reachable controls reserve their footprint before selection, so the
  // same toolbar node changes state without inserting content around the list.
  const list = screen.getByTestId('library-targets')
  expect(panel()).toBe(toolbar)
  expect(toolbar.compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
})

test('bulk removal names titles, resets disk deletion, and sends the explicit choice', async () => {
  const { requests } = stubHost({
    '/api/v1/library': json(library),
    '/api/v1/library/remove': json({
      failed: 0,
      outcomes: [
        {
          error: null,
          files: [],
          key: 'movie:v1:W1sidG1kYiIsIjc4Il1d',
          owner: 'movie',
          removed: true,
          target: 'movie/movie:v1:W1sidG1kYiIsIjc4Il1d',
        },
        {
          error: null,
          files: [],
          key: 'series:v1:W1sidHZkYiIsIjgxMTg5Il1d',
          owner: 'tv',
          removed: true,
          target: 'tv/series:v1:W1sidHZkYiIsIjgxMTg5Il1d',
        },
      ],
      removed: 2,
    }),
    '/api/v1/quality-profiles': json(profiles),
  })
  const { container } = renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />)

  await selectEverything()
  await userEvent.click(within(panel()).getByRole('button', { name: 'Remove selected' }))
  let dialog = await screen.findByRole('dialog')
  expect(dialog).toHaveTextContent('Remove these 2 titles from the library?')
  expect(dialog).toHaveTextContent('Blade Runner')
  expect(dialog).toHaveTextContent('Show Name')
  const deleteFiles = within(dialog).getByRole('checkbox', {
    name: 'Also delete files from disk',
  })
  expect(deleteFiles).not.toBeChecked()
  await userEvent.click(deleteFiles)
  await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))

  await userEvent.click(within(panel()).getByRole('button', { name: 'Remove selected' }))
  dialog = await screen.findByRole('dialog')
  expect(
    within(dialog).getByRole('checkbox', { name: 'Also delete files from disk' }),
  ).not.toBeChecked()
  await userEvent.click(within(dialog).getByRole('button', { name: 'Remove 2 titles' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/library/remove')).toHaveLength(1))
  expect(await sent(requests, 'POST', '/api/v1/library/remove')[0]?.json()).toEqual({
    delete_files: false,
    targets: ['movie/movie:v1:W1sidG1kYiIsIjc4Il1d', 'tv/series:v1:W1sidHZkYiIsIjgxMTg5Il1d'],
  })
  expect(await screen.findByText('2 of 2 titles were removed.')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('a partial removal keeps only failed titles selected for an exact retry', async () => {
  let attempt = 0
  const { requests } = stubHost({
    '/api/v1/library': json(library),
    '/api/v1/library/remove': async () => {
      attempt += 1
      return Response.json(
        attempt === 1
          ? {
              failed: 1,
              outcomes: [
                {
                  error: null,
                  files: [],
                  key: 'series:v1:W1sidHZkYiIsIjgxMTg5Il1d',
                  owner: 'tv',
                  removed: true,
                  target: 'tv/series:v1:W1sidHZkYiIsIjgxMTg5Il1d',
                },
                {
                  error: '1 managed file could not be deleted',
                  files: [
                    {
                      error: 'read-only library mount',
                      item: 'item:v1:W1sidG1kYiIsIjMyOTg2NSJdXQ',
                      path: '/movies/blade-runner.mkv',
                      record_removed: false,
                      removed: false,
                      status: 'failed',
                    },
                  ],
                  key: 'movie:v1:W1sidG1kYiIsIjc4Il1d',
                  owner: 'movie',
                  removed: false,
                  target: 'movie/movie:v1:W1sidG1kYiIsIjc4Il1d',
                },
              ],
              removed: 1,
            }
          : {
              failed: 0,
              outcomes: [
                {
                  error: null,
                  files: [],
                  key: 'movie:v1:W1sidG1kYiIsIjc4Il1d',
                  owner: 'movie',
                  removed: true,
                  target: 'movie/movie:v1:W1sidG1kYiIsIjc4Il1d',
                },
              ],
              removed: 1,
            },
      )
    },
    '/api/v1/quality-profiles': json(profiles),
  })
  renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />)

  await selectEverything()
  await userEvent.click(within(panel()).getByRole('button', { name: 'Remove selected' }))
  let dialog = await screen.findByRole('dialog')
  await userEvent.click(
    within(dialog).getByRole('checkbox', { name: 'Also delete files from disk' }),
  )
  await userEvent.click(within(dialog).getByRole('button', { name: 'Remove 2 titles' }))

  expect(await screen.findByText('1 of 2 titles were removed.')).toBeInTheDocument()
  expect(screen.getByText('Blade Runner: 1 managed file could not be deleted')).toBeInTheDocument()
  expect(screen.getByText('/movies/blade-runner.mkv: read-only library mount')).toBeInTheDocument()
  expect(screen.getByText('1 title selected')).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: 'Select Show Name' })).not.toBeChecked()

  await userEvent.click(within(panel()).getByRole('button', { name: 'Remove selected' }))
  dialog = await screen.findByRole('dialog')
  await userEvent.click(within(dialog).getByRole('button', { name: 'Remove the title' }))
  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/library/remove')).toHaveLength(2))
  expect(await sent(requests, 'POST', '/api/v1/library/remove')[1]?.json()).toEqual({
    delete_files: false,
    targets: ['movie/movie:v1:W1sidG1kYiIsIjc4Il1d'],
  })
})

test('an in-flight bulk edit blocks dismissal, surfaces errors after close, and resets on reopen', async () => {
  let answer: (response: Response) => void = () => undefined
  stubHost({
    '/api/v1/library': json(library),
    '/api/v1/library/bulk-edit': () =>
      new Promise<Response>((resolve) => {
        answer = resolve
      }),
    '/api/v1/quality-profiles': json(profiles),
  })
  renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />)

  await selectEverything()
  let editor = await openEditor()
  await userEvent.click(within(editor).getByRole('button', { name: /Monitoring/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'Monitor them' }))
  await userEvent.click(within(editor).getByRole('button', { name: 'Review the change' }))
  await userEvent.click(within(editor).getByRole('button', { name: 'Apply to 2 titles' }))

  expect(within(editor).getByRole('button', { name: 'Back' })).toBeDisabled()
  await userEvent.keyboard('{Escape}')
  expect(screen.getByRole('dialog', { name: 'Edit the selected titles' })).toBe(editor)

  answer(Response.json({ detail: 'delayed bulk refusal' }, { status: 409 }))
  expect(await within(editor).findByRole('alert')).toHaveTextContent('delayed bulk refusal')

  await userEvent.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(await screen.findByText('delayed bulk refusal')).toBeInTheDocument()

  editor = await openEditor()
  expect(within(editor).getByRole('button', { name: /Monitoring/ })).toHaveTextContent(
    'Leave monitoring alone',
  )
  expect(within(editor).queryByRole('alert')).not.toBeInTheDocument()
})
