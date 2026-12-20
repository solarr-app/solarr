import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { renderApp } from '../test/render'
import { expectNoAccessibilityViolations } from '../test/axe'
import { TagsPage } from './tags-page'

type Recorded = { body: unknown; method: string; path: string }

function stubTags() {
  const requests: Recorded[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname
      const body =
        request.method === 'GET' || request.method === 'DELETE'
          ? null
          : await request.clone().json()
      requests.push({ body, method: request.method, path })
      if (request.method === 'GET')
        return Response.json([
          { id: 1, label: 'Kids' },
          { id: 7, label: 'Kids' },
        ])
      if (request.method === 'POST')
        return Response.json({ id: 8, label: 'Archive' }, { status: 201 })
      if (request.method === 'PUT') return Response.json({ id: 7, label: 'Family' })
      return Response.json(
        {
          detail: {
            code: 'tag_referenced',
            indexers: 0,
            message: 'this tag is on 2 titles and 0 indexers',
            titles: 2,
          },
        },
        { status: 422 },
      )
    }),
  )
  return requests
}

afterEach(() => vi.unstubAllGlobals())

test('tags keep duplicate labels distinct by number and expose create, rename and referenced deletion', async () => {
  const requests = stubTags()
  const user = userEvent.setup()
  const { container } = renderApp(<TagsPage />)

  const table = await screen.findByTestId('tags')
  // Only a label two tags share carries the number.
  expect(within(table).getByText('Kids (#1)')).toBeInTheDocument()
  expect(within(table).getByText('Kids (#7)')).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Add a tag' }))
  await user.type(screen.getByRole('textbox', { name: 'Label' }), 'Archive')
  await user.click(screen.getByRole('button', { name: 'Save tag' }))
  await waitFor(() =>
    expect(requests.some((entry) => entry.method === 'POST' && entry.body !== null)).toBe(true),
  )

  await user.click(screen.getByRole('button', { name: 'Rename Kids (#7)' }))
  const label = screen.getByRole('textbox', { name: 'Label' })
  await user.clear(label)
  await user.type(label, 'Family')
  await user.click(screen.getByRole('button', { name: 'Save tag' }))
  await waitFor(() =>
    expect(
      requests.some((entry) => entry.method === 'PUT' && entry.path === '/api/v1/tags/7'),
    ).toBe(true),
  )

  await user.click(screen.getByRole('button', { name: 'More actions for Kids (#1)' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Delete' }))
  await user.click(await screen.findByRole('button', { name: 'Delete tag' }))
  // The host counts what holds the tag; the page says so and what to do.
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'This tag is still on 2 titles. Remove it from them first, then delete it.',
  )
  await expectNoAccessibilityViolations(container)
})

test('a label another tag holds is said in the page’s words', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) =>
      request.method === 'GET'
        ? Response.json([{ id: 1, label: 'Kids' }])
        : Response.json({ detail: "tag label is already in use: 'kids'" }, { status: 409 }),
    ),
  )
  const user = userEvent.setup()
  renderApp(<TagsPage />)

  await user.click(await screen.findByRole('button', { name: 'Add a tag' }))
  const dialog = await screen.findByRole('dialog')
  // What a rename keeps is a rename's to say, and no host id is mentioned.
  expect(dialog).not.toHaveTextContent('Renaming a tag')
  expect(dialog.textContent).not.toMatch(/\bID\b/)
  await user.type(within(dialog).getByRole('textbox', { name: 'Label' }), 'kids')
  await user.click(within(dialog).getByRole('button', { name: 'Save tag' }))
  const alert = await within(dialog).findByRole('alert')
  expect(alert).toHaveTextContent('Another tag already has this label. Choose a different one.')
  expect(alert).not.toHaveTextContent('already in use')
})

test('renaming a tag says what the new name reaches', async () => {
  stubTags()
  const user = userEvent.setup()
  renderApp(<TagsPage />)

  await user.click(await screen.findByRole('button', { name: 'Rename Kids (#7)' }))
  expect(await screen.findByRole('dialog')).toHaveTextContent(
    'Renaming a tag keeps it on every title and indexer that has it.',
  )
})

test('deleting a tag keeps focus on the list, then on Add a tag', async () => {
  // The ⋮ that deleted a tag goes with its row.
  let tags = [
    { id: 1, label: 'Anime' },
    { id: 2, label: 'Kids' },
  ]
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      if (request.method === 'GET') return Response.json(tags)
      const id = Number(new URL(request.url).pathname.split('/').at(-1))
      tags = tags.filter((tag) => tag.id !== id)
      return Response.json({ id, removed: true })
    }),
  )
  const user = userEvent.setup()
  renderApp(<TagsPage />)

  await user.click(await screen.findByRole('button', { name: 'More actions for Anime' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Delete' }))
  await user.click(await screen.findByRole('button', { name: 'Delete tag' }))
  await waitFor(() => expect(screen.queryByText('Anime')).toBeNull())
  await waitFor(() => expect(screen.getByRole('button', { name: 'Rename Kids' })).toHaveFocus())

  await user.click(screen.getByRole('button', { name: 'More actions for Kids' }))
  await user.click(await screen.findByRole('menuitem', { name: 'Delete' }))
  await user.click(await screen.findByRole('button', { name: 'Delete tag' }))
  await waitFor(() => expect(screen.queryByTestId('tags')).toBeNull())
  await waitFor(() => expect(screen.getByRole('button', { name: 'Add a tag' })).toHaveFocus())
})

test('Enter in the label keeps focus there while the save is out, and saves once', async () => {
  let answer: () => void = () => undefined
  const posts: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      if (request.method === 'GET') return Promise.resolve(Response.json([]))
      posts.push(request)
      return new Promise<Response>((resolve) => {
        answer = () => resolve(Response.json({ id: 8, label: 'Archive' }, { status: 201 }))
      })
    }),
  )
  const user = userEvent.setup()
  renderApp(<TagsPage />)

  await user.click(await screen.findByRole('button', { name: 'Add a tag' }))
  const label = screen.getByRole('textbox', { name: 'Label' })
  await user.type(label, 'Archive{Enter}')
  await waitFor(() => expect(posts).toHaveLength(1))
  // Read-only, not disabled: the one field keeps focus, and Enter in
  // it, which submits a one-field form by itself, sends nothing more.
  expect(label).toHaveFocus()
  expect(label).toHaveAttribute('readonly')
  expect(screen.getByRole('button', { name: 'Save tag' })).toHaveAttribute('aria-disabled', 'true')
  await user.keyboard('{Enter}')
  expect(posts).toHaveLength(1)

  answer()
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(posts).toHaveLength(1)
})

test.each([
  [1, 1, 'This tag is still on 1 title and 1 indexer.'],
  [3, 2, 'This tag is still on 3 titles and 2 indexers.'],
  [0, 1, 'This tag is still on 1 indexer.'],
])(
  'a tag on %i title(s) and %i indexer(s) is refused with those counts',
  async (titles, indexers, said) => {
    // The host counts what holds the tag, and the page says only what does.
    vi.stubGlobal(
      'fetch',
      vi.fn(async (request: Request) =>
        request.method === 'GET'
          ? Response.json([{ id: 1, label: 'Kids' }])
          : Response.json(
              { detail: { code: 'tag_referenced', indexers, message: 'referenced', titles } },
              { status: 422 },
            ),
      ),
    )
    const user = userEvent.setup()
    renderApp(<TagsPage />)

    await user.click(await screen.findByRole('button', { name: 'More actions for Kids' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Delete' }))
    await user.click(await screen.findByRole('button', { name: 'Delete tag' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      `${said} Remove it from them first, then delete it.`,
    )
  },
)

test.each([
  [0, 0],
  ['2', 1],
  [null, 1],
])(
  'counts of %j and %j say nothing, so the host’s own sentence stands',
  async (titles, indexers) => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (request: Request) =>
        request.method === 'GET'
          ? Response.json([{ id: 1, label: 'Kids' }])
          : Response.json(
              {
                detail: {
                  code: 'tag_referenced',
                  indexers,
                  message: 'this tag is referenced elsewhere',
                  titles,
                },
              },
              { status: 422 },
            ),
      ),
    )
    const user = userEvent.setup()
    renderApp(<TagsPage />)

    await user.click(await screen.findByRole('button', { name: 'More actions for Kids' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Delete' }))
    await user.click(await screen.findByRole('button', { name: 'Delete tag' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('this tag is referenced elsewhere')
    expect(alert).not.toHaveTextContent('This tag is still on')
  },
)

test('pressing Enter in TagEditor with a blank label sends no POST', async () => {
  const sent: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      sent.push(`${request.method} ${new URL(request.url).pathname}`)
      return Response.json([])
    }),
  )
  const user = userEvent.setup()
  renderApp(<TagsPage />)

  await user.click(await screen.findByRole('button', { name: 'Add a tag' }))
  const input = await screen.findByRole('textbox', { name: 'Label' })
  await user.type(input, '   {Enter}')

  expect(sent.filter((entry) => entry.startsWith('POST '))).toHaveLength(0)
})
