import { QueryClient } from '@tanstack/react-query'
import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { LibraryRemovalResponse } from '../api/generated/types.gen'
import { REMOVAL_POLL_MS } from '../api/removals'
import type { LibrarySearch } from '../routing/state'
import { expectNoAccessibilityViolations } from '../test/axe'
import { removal, removalTitle } from '../test/removal'
import { mediaKinds, mediaKindsWithoutAudiobooks } from '../test/media-kinds'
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
      const all: Readonly<Record<string, Handler>> = {
        '/api/v1/media-kinds': json(mediaKindsWithoutAudiobooks),
        ...handlers,
      }
      const handler = all[url.pathname]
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
    domain: 'video',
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
  vi.useRealTimers()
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

const REMOVALS = '/api/v1/library-removals'
const FILM = 'movie/movie:v1:W1sidG1kYiIsIjc4Il1d'
const SHOW = 'tv/series:v1:W1sidHZkYiIsIjgxMTg5Il1d'

/** A host that runs what it is asked to remove until the test says it ended. */
function stubRemovals(answerStart?: Handler) {
  const known: LibraryRemovalResponse[] = []
  const names: Readonly<Record<string, string>> = { [FILM]: 'Blade Runner', [SHOW]: 'Show Name' }
  const { requests } = stubHost({
    '/api/v1/library': json(library),
    '/api/v1/quality-profiles': json(profiles),
    [REMOVALS]: async (request, url) => {
      if (request.method === 'GET') return Response.json(known)
      if (answerStart !== undefined) return answerStart(request, url)
      const body = (await request.json()) as { targets: string[] }
      const started = removal(
        String(known.length),
        'running',
        body.targets.map((target) => removalTitle(target, names[target] ?? '')),
      )
      known.push(started)
      return Response.json(started, { status: 202 })
    },
  })
  return { known, requests }
}

async function confirmRemoval(confirm: string): Promise<void> {
  await userEvent.click(within(panel()).getByRole('button', { name: 'Remove selected' }))
  await userEvent.click(
    within(await screen.findByRole('dialog')).getByRole('button', { name: confirm }),
  )
}

test('bulk removal names titles, resets disk deletion, and clears the selection once started', async () => {
  const { requests } = stubRemovals()
  const { container } = renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />)

  await selectEverything()
  await userEvent.click(within(panel()).getByRole('button', { name: 'Remove selected' }))
  const dialog = await screen.findByRole('dialog')
  expect(dialog).toHaveTextContent('Remove these 2 titles from the library?')
  expect(dialog).toHaveTextContent('Blade Runner')
  expect(dialog).toHaveTextContent('Show Name')
  const deleteFiles = within(dialog).getByRole('checkbox', { name: 'Also delete files from disk' })
  expect(deleteFiles).not.toBeChecked()
  await userEvent.click(deleteFiles)
  await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))

  await userEvent.click(within(panel()).getByRole('button', { name: 'Remove selected' }))
  expect(
    within(await screen.findByRole('dialog')).getByRole('checkbox', {
      name: 'Also delete files from disk',
    }),
  ).not.toBeChecked()
  await userEvent.click(screen.getByRole('button', { name: 'Remove 2 titles' }))

  await waitFor(() => expect(sent(requests, 'POST', REMOVALS)).toHaveLength(1))
  expect(await sent(requests, 'POST', REMOVALS)[0]?.json()).toEqual({
    delete_files: false,
    targets: [FILM, SHOW],
  })
  // The removal still runs; the selection was for starting it.
  await waitFor(() => expect(screen.queryByText('2 titles selected')).not.toBeInTheDocument())
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('another title can be removed while the first removal runs', async () => {
  const { requests } = stubRemovals()
  renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />)

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Select Blade Runner' }))
  await confirmRemoval('Remove the title')
  await waitFor(() =>
    expect(screen.getByRole('checkbox', { name: 'Select Blade Runner' })).toBeDisabled(),
  )

  // Selecting everything leaves out what is already on its way out.
  await selectEverything()
  expect(await screen.findByText('1 title selected')).toBeInTheDocument()
  await confirmRemoval('Remove the title')

  await waitFor(() => expect(sent(requests, 'POST', REMOVALS)).toHaveLength(2))
  expect(await sent(requests, 'POST', REMOVALS)[1]?.json()).toEqual({
    delete_files: false,
    targets: [SHOW],
  })
})

test('a title chosen while a removal is being started stays selected', async () => {
  let answer: (response: Response) => void = () => undefined
  stubRemovals(() => new Promise<Response>((resolve) => (answer = resolve)))
  renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />)

  await userEvent.click(await screen.findByRole('checkbox', { name: 'Select Blade Runner' }))
  await confirmRemoval('Remove the title')
  await userEvent.click(screen.getByRole('checkbox', { name: 'Select Show Name' }))
  expect(await screen.findByText('2 titles selected')).toBeInTheDocument()
  answer(
    Response.json(removal('one', 'running', [removalTitle(FILM, 'Blade Runner')]), { status: 202 }),
  )

  expect(await screen.findByText('1 title selected')).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: 'Select Show Name' })).toBeChecked()
})

test('a selected title removed from elsewhere leaves the selection for good', async () => {
  const { known } = stubRemovals()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />, { queryClient })
  const reread = () => act(() => queryClient.invalidateQueries({ queryKey: ['library-removals'] }))

  await selectEverything()
  expect(await screen.findByText('2 titles selected')).toBeInTheDocument()
  known.push(removal('one', 'running', [removalTitle(SHOW, 'Show Name')]))
  await reread()
  expect(await screen.findByText('1 title selected')).toBeInTheDocument()

  known[0] = removal('one', 'finished', [removalTitle(SHOW, 'Show Name', { state: 'removed' })])
  await reread()
  await waitFor(() => expect(screen.queryByText('Removing…')).not.toBeInTheDocument())
  expect(screen.getByText('1 title selected')).toBeInTheDocument()
})

test('a removal the host refuses to start keeps the selection and says why', async () => {
  stubRemovals(json({ detail: 'the host is shutting down' }, 503))
  renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />)

  await selectEverything()
  await confirmRemoval('Remove 2 titles')

  expect(await screen.findByText('the host is shutting down')).toBeInTheDocument()
  expect(screen.getByText('2 titles selected')).toBeInTheDocument()
  expect(within(panel()).getByRole('button', { name: 'Remove selected' })).toBeEnabled()
})

test.each(['list', 'poster', 'table'] as const)(
  'in the %s view a title being removed says so and is left alone until it fails',
  async (view) => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    const { known } = stubRemovals()
    known.push(removal('one', 'running', [removalTitle(SHOW, 'Show Name', { state: 'removing' })]))
    renderApp(<LibraryPage onSearch={() => {}} search={{ ...librarySearch, view }} />)

    const removing = await screen.findByText('Removing…')
    const box = screen.getByRole('checkbox', { name: 'Select Show Name' })
    expect(box).toBeDisabled()
    expect(screen.getByRole('checkbox', { name: 'Select Blade Runner' })).toBeEnabled()

    // Neither a click nor a range takes it in once something is selected.
    await user.click(screen.getByRole('checkbox', { name: 'Select Blade Runner' }))
    expect(await screen.findByText('1 title selected')).toBeInTheDocument()
    await user.click(removing)
    await user.keyboard('{Shift>}')
    await user.click(removing)
    await user.keyboard('{/Shift}')
    expect(screen.getByText('1 title selected')).toBeInTheDocument()

    known[0] = removal('one', 'finished', [
      removalTitle(SHOW, 'Show Name', { error: 'refused', state: 'failed' }),
    ])
    await vi.advanceTimersByTimeAsync(REMOVAL_POLL_MS)
    await waitFor(() => expect(screen.queryByText('Removing…')).not.toBeInTheDocument())
    expect(screen.getByRole('checkbox', { name: 'Select Show Name' })).toBeEnabled()
  },
)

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

test('titles graded in different quality domains keep monitoring but not one profile', async () => {
  const mixed = {
    ...library,
    items: [
      library.items[0]!,
      { ...row('audiobook:v1:x', 'Dune', 'audiobook'), kind: 'audiobook' },
    ],
  }
  const { requests } = stubHost({
    '/api/v1/library': json(mixed),
    '/api/v1/library/bulk-edit': json({ applied: 2, failed: 0, outcomes: [] }),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-profiles': json(profiles),
  })
  renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />)

  await selectEverything()
  const editor = await openEditor()
  await waitFor(() =>
    expect(within(editor).getByRole('button', { name: /Quality profile/ })).toBeDisabled(),
  )
  expect(
    within(editor).getByText('Select titles of one quality type to change the profile.'),
  ).toBeInTheDocument()
  await userEvent.click(within(editor).getByRole('button', { name: /Monitoring/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'Stop monitoring them' }))
  await userEvent.click(screen.getByRole('button', { name: 'Review the change' }))
  await userEvent.click(screen.getByRole('button', { name: 'Apply to 2 titles' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/library/bulk-edit')).toHaveLength(1))
  expect(await sent(requests, 'POST', '/api/v1/library/bulk-edit')[0]?.json()).toEqual({
    monitored: false,
    targets: ['movie/movie:v1:W1sidG1kYiIsIjc4Il1d', 'audiobook/audiobook:v1:x'],
  })
})

test('several series are numbered at once, and never together with a movie', async () => {
  const { requests } = stubHost({
    '/api/v1/library': json(library),
    '/api/v1/library/bulk-edit': json({ applied: 1, failed: 0, outcomes: [] }),
    '/api/v1/quality-profiles': json(profiles),
  })
  renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />)

  await selectEverything()
  let editor = await openEditor()
  expect(within(editor).getByRole('button', { name: /Numbering/ })).toBeDisabled()
  expect(
    within(editor).getByText('Select only series to change the numbering.'),
  ).toBeInTheDocument()
  await userEvent.click(within(editor).getByRole('button', { name: 'Cancel' }))
  await userEvent.click(screen.getByRole('checkbox', { name: 'Select Blade Runner' }))

  editor = await openEditor()
  await userEvent.click(within(editor).getByRole('button', { name: /Numbering/ }))
  await userEvent.click(await screen.findByRole('option', { name: 'Anime' }))
  expect(within(editor).getByText(/New files are named by it/)).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Review the change' }))
  await userEvent.click(screen.getByRole('button', { name: 'Apply to 1 titles' }))

  await waitFor(() => expect(sent(requests, 'POST', '/api/v1/library/bulk-edit')).toHaveLength(1))
  expect(await sent(requests, 'POST', '/api/v1/library/bulk-edit')[0]?.json()).toEqual({
    numbering: 'anime',
    targets: ['tv/series:v1:W1sidHZkYiIsIjgxMTg5Il1d'],
  })
})

test('a selection is offered the profiles of its own quality domain', async () => {
  stubHost({
    '/api/v1/library': json(library),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-profiles': json([
      ...profiles,
      { ...profiles[0], domain: 'audiobook', key: 'spoken', name: 'Spoken' },
    ]),
  })
  renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />)

  await selectEverything()
  const editor = await openEditor()
  await userEvent.click(within(editor).getByRole('button', { name: /Quality profile/ }))
  await screen.findByRole('option', { name: 'Web' })
  expect(screen.queryByRole('option', { name: 'Spoken' })).not.toBeInTheDocument()
})

test('a title of a kind that is off is offered none of its profiles', async () => {
  // Listed still, as just after the switch.
  stubHost({
    '/api/v1/library': json({
      ...library,
      items: [{ ...row('audiobook:v1:x', 'Dune', 'audiobook'), kind: 'audiobook' }],
    }),
    '/api/v1/media-kinds': json(mediaKindsWithoutAudiobooks),
    '/api/v1/quality-profiles': json([
      ...profiles,
      { ...profiles[0], domain: 'audiobook', key: 'spoken', name: 'Spoken' },
    ]),
  })
  renderApp(<LibraryPage onSearch={() => {}} search={librarySearch} />)

  await selectEverything()
  const editor = await openEditor()
  await userEvent.click(within(editor).getByRole('button', { name: /Quality profile/ }))
  await screen.findAllByRole('option')
  expect(screen.queryByRole('option', { name: 'Spoken' })).not.toBeInTheDocument()
})
