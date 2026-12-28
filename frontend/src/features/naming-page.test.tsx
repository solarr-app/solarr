import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { NamingSchemeResponse } from '../api/generated/types.gen'
import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp, sessionFor } from '../test/render'
import { NamingPage } from './naming-page'

type Handler = (request: Request) => Response | Promise<Response>

afterEach(() => {
  vi.unstubAllGlobals()
})

function stubHost(handlers: Readonly<Record<string, Handler>>): { requests: Request[] } {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      requests.push(request.clone())
      const handler = handlers[`${request.method} ${new URL(request.url).pathname}`]
      if (handler === undefined)
        return Promise.resolve(Response.json({ detail: 'no route' }, { status: 404 }))
      return Promise.resolve(handler(request))
    }),
  )
  return { requests }
}

function sent(requests: readonly Request[], method: string, path: string): Request[] {
  return requests.filter(
    (request) => request.method === method && new URL(request.url).pathname === path,
  )
}

const movie: NamingSchemeResponse = {
  owner: 'movie',
  fields: [
    {
      key: 'movie_folder',
      role: 'folder',
      value: '{Movie Title}{ (Release Year)}',
      default: '{Movie Title}{ (Release Year)}',
      tokens: [
        { name: 'Movie Title', numeric: false },
        { name: 'Release Year', numeric: false },
      ],
      choices: [],
    },
    {
      key: 'movie_file',
      role: 'file',
      value: '{Movie Title}{ (Release Year)}{ - Edition Key}',
      default: '{Movie Title}{ (Release Year)}{ - Edition Key}',
      tokens: [
        { name: 'Movie Title', numeric: false },
        { name: 'Release Year', numeric: false },
        { name: 'Edition Key', numeric: false },
      ],
      choices: [],
    },
  ],
  examples: [
    { key: 'movie_folder', path: 'The Amélie Heist Part 2 (2010)' },
    {
      key: 'movie',
      path: 'The Amélie Heist Part 2 (2010)/The Amélie Heist Part 2 (2010).mkv',
    },
  ],
}

const tv: NamingSchemeResponse = {
  owner: 'tv',
  fields: [
    {
      key: 'multi_episode_style',
      role: 'choice',
      value: 'repeat',
      default: 'repeat',
      tokens: [],
      choices: ['extend', 'duplicate', 'repeat', 'scene', 'range', 'prefixed_range'],
    },
  ],
  examples: [
    {
      key: 'multi_episode',
      path: 'The Séries Part 2 (2010)/Season 01/The Séries Part 2 - S01E01E02E03.mkv',
    },
  ],
}

function movieForm() {
  return screen.getByRole('form', { name: 'Movies naming' })
}

test('the saved naming, its tokens and exact destinations are shown per media type', async () => {
  stubHost({ 'GET /api/v1/naming': () => Response.json({ schemes: [movie, tv] }) })
  const { container } = renderApp(<NamingPage />, { initialPath: '/settings/media-management' })

  const file = await screen.findByRole('textbox', { name: 'Movie file' })
  expect(file).toHaveValue('{Movie Title}{ (Release Year)}{ - Edition Key}')
  // Said once for the whole scheme, where it is asked for.
  expect(screen.queryByText('{Edition Key}')).toBeNull()
  await userEvent.click(screen.getByRole('button', { name: 'Tokens you can use' }))
  expect(screen.getAllByText('{Movie Title}')).toHaveLength(1)
  expect(screen.getByText('Every template').parentElement).toHaveTextContent(
    'Every template{Movie Title}{Release Year}',
  )
  expect(screen.getByText('{Edition Key}').closest('div')).toHaveTextContent(
    'Movie file{Edition Key}',
  )
  expect(screen.getByRole('button', { name: /Multi-episode style/ })).toHaveTextContent(
    'Repeat (S01E01E02E03)',
  )
  const saved = screen.getAllByRole('region', { name: 'Destinations with the saved naming' })
  expect(within(saved[0]!).getByText('Movie')).toBeInTheDocument()
  expect(
    within(saved[0]!).getByText(
      'The Amélie Heist Part 2 (2010)/The Amélie Heist Part 2 (2010).mkv',
    ),
  ).toBeInTheDocument()
  expect(
    screen.getAllByText(/Files and folders already in your library keep their names/),
  ).toHaveLength(2)
  // Nothing changed yet, so there is nothing to save.
  expect(within(movieForm()).getByRole('button', { name: 'Save naming' })).toBeDisabled()
  await expectNoAccessibilityViolations(container)
})

test('a draft is previewed without saving, then saved exactly as previewed', async () => {
  const draft = '{Movie Title} ({Release Year}) [tmdb-{TmdbId}]'
  const previewed = {
    owner: 'movie',
    values: { movie_folder: movie.fields[0]!.value, movie_file: draft },
    problems: {},
    examples: [
      {
        key: 'movie',
        path: 'The Amélie Heist Part 2 (2010)/The Amélie Heist Part 2 (2010) [tmdb-12345].mkv',
      },
    ],
  }
  const stored: NamingSchemeResponse = {
    ...movie,
    fields: movie.fields.map((field) =>
      field.key === 'movie_file' ? { ...field, value: draft } : field,
    ),
  }
  let current = movie
  const { requests } = stubHost({
    'GET /api/v1/naming': () => Response.json({ schemes: [current] }),
    'POST /api/v1/naming/movie/preview': () => Response.json(previewed),
    'PUT /api/v1/naming/movie': () => {
      current = stored
      return Response.json(stored)
    },
  })
  renderApp(<NamingPage />, { initialPath: '/settings/media-management' })

  const file = await screen.findByRole('textbox', { name: 'Movie file' })
  await userEvent.clear(file)
  // Pasted: `type` would read the braces and brackets as key descriptors.
  await userEvent.paste(draft)
  await userEvent.click(screen.getByRole('button', { name: 'Preview' }))

  const changed = await screen.findByRole('region', {
    name: 'Destinations with these changes (not saved)',
  })
  expect(
    within(changed).getByText(
      'The Amélie Heist Part 2 (2010)/The Amélie Heist Part 2 (2010) [tmdb-12345].mkv',
    ),
  ).toBeInTheDocument()
  expect(sent(requests, 'PUT', '/api/v1/naming/movie')).toHaveLength(0)
  const [preview] = sent(requests, 'POST', '/api/v1/naming/movie/preview')
  expect(await preview!.json()).toEqual({
    values: { movie_folder: '{Movie Title}{ (Release Year)}', movie_file: draft },
  })

  const save = screen.getByRole('button', { name: 'Save naming' })
  save.focus()
  await userEvent.keyboard('{Enter}')

  expect(await screen.findByRole('status')).toHaveTextContent(
    'Saved. Future imports use these names; existing files were not renamed.',
  )
  const [put] = sent(requests, 'PUT', '/api/v1/naming/movie')
  expect(await put!.json()).toEqual({
    values: { movie_folder: '{Movie Title}{ (Release Year)}', movie_file: draft },
  })
  // Nothing is left to save, yet focus stays on Save, and Enter
  // there saves nothing twice.
  await waitFor(() => expect(save).toHaveAttribute('aria-disabled', 'true'))
  expect(save).toHaveFocus()
  await userEvent.keyboard('{Enter}')
  expect(sent(requests, 'PUT', '/api/v1/naming/movie')).toHaveLength(1)
})

test('a refused template is named on its field and nothing is saved', async () => {
  const { requests } = stubHost({
    'GET /api/v1/naming': () => Response.json({ schemes: [movie] }),
    'POST /api/v1/naming/movie/preview': () =>
      Response.json({
        owner: 'movie',
        values: {},
        problems: { movie_file: 'unsupported token {Quality Full}' },
        examples: [],
      }),
  })
  const { container } = renderApp(<NamingPage />, { initialPath: '/settings/media-management' })

  const file = await screen.findByRole('textbox', { name: 'Movie file' })
  await userEvent.type(file, ' {{Quality Full}')
  await userEvent.keyboard('{Enter}')

  await waitFor(() => expect(file).toHaveAttribute('aria-invalid', 'true'))
  expect(file).toHaveAccessibleDescription(/unsupported token \{Quality Full\}/)
  expect(screen.getByRole('alert')).toHaveTextContent(
    'Fix the highlighted templates; nothing was saved.',
  )
  expect(screen.getByText('No destinations to show until every template is valid.')).toBeVisible()
  expect(sent(requests, 'PUT', '/api/v1/naming/movie')).toHaveLength(0)
  await expectNoAccessibilityViolations(container)
})

test("the host's refusal of a save is shown in its own words", async () => {
  stubHost({
    'GET /api/v1/naming': () => Response.json({ schemes: [movie] }),
    'POST /api/v1/naming/movie/preview': () =>
      Response.json({ owner: 'movie', values: {}, problems: {}, examples: [] }),
    'PUT /api/v1/naming/movie': () =>
      Response.json({ detail: 'naming settings for movie were refused' }, { status: 422 }),
  })
  renderApp(<NamingPage />, { initialPath: '/settings/media-management' })

  await userEvent.click(await screen.findByRole('button', { name: 'Use defaults' }))
  const folder = screen.getByRole('textbox', { name: 'Movie folder' })
  await userEvent.type(folder, ' x')
  await userEvent.click(screen.getByRole('button', { name: 'Save naming' }))

  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent('The naming was not saved')
  expect(alert).toHaveTextContent('naming settings for movie were refused')
})

test('a role that cannot store naming can still try a template against the examples', async () => {
  // The host's preview needs only library.read; storing needs settings.manage.
  const { requests } = stubHost({
    'GET /api/v1/naming': () => Response.json({ schemes: [movie] }),
    'POST /api/v1/naming/movie/preview': () =>
      Response.json({
        examples: [{ key: 'movie', path: 'Tried/Tried.mkv' }],
        owner: 'movie',
        problems: {},
        values: {},
      }),
  })
  renderApp(<NamingPage />, {
    initialPath: '/settings/media-management',
    session: sessionFor('viewer'),
  })

  const file = await screen.findByRole('textbox', { name: 'Movie file' })
  await userEvent.clear(file)
  await userEvent.paste('Tried')
  await userEvent.click(screen.getByRole('button', { name: 'Preview' }))

  expect(await screen.findByText('Tried/Tried.mkv')).toBeInTheDocument()
  expect(sent(requests, 'POST', '/api/v1/naming/movie/preview')).toHaveLength(1)
  expect(screen.queryByRole('button', { name: 'Save naming' })).toBeNull()
  expect(sent(requests, 'PUT', '/api/v1/naming/movie')).toHaveLength(0)
})

test('settings the page has no words for are named by place, and a choice’s problem is its own', async () => {
  // A newer media module's keys are not shown as the host's identifiers.
  const books: NamingSchemeResponse = {
    owner: 'books',
    fields: [
      {
        key: 'omnibus_folder',
        role: 'folder',
        value: '{Omnibus}',
        default: '{Omnibus}',
        tokens: [{ name: 'Omnibus', numeric: false }],
        choices: [],
      },
      {
        key: 'chapter_style',
        role: 'choice',
        value: 'scene',
        default: 'scene',
        tokens: [],
        choices: ['scene', 'chapter_range'],
      },
    ],
    examples: [{ key: 'chapter', path: 'Ann Leckie/Ancillary Justice.epub' }],
  }
  stubHost({
    'GET /api/v1/naming': () => Response.json({ schemes: [books] }),
    'POST /api/v1/naming/books/preview': () =>
      Response.json({
        owner: 'books',
        values: {},
        problems: { chapter_style: 'that style needs a chapter token' },
        examples: [],
      }),
  })
  const user = userEvent.setup()
  const { container } = renderApp(<NamingPage />, { initialPath: '/settings/media-management' })

  const form = await screen.findByRole('form', { name: 'Scheme 1 naming' })
  expect(within(form).getByRole('textbox', { name: 'Setting 1' })).toBeInTheDocument()
  expect(screen.getByText('Example 1')).toBeInTheDocument()
  for (const key of ['books', 'omnibus_folder', 'chapter_style', 'chapter']) {
    expect(document.body.textContent).not.toMatch(new RegExp(`\\b${key}\\b`))
  }
  const style = within(form).getByRole('button', { name: /Setting 2/ })
  await user.click(style)
  expect(
    (await screen.findAllByRole('option')).map((option) => option.textContent?.trim()),
  ).toEqual(['Scene (S01E01-E02-E03)', 'Option 2'])
  await user.keyboard('{Escape}')

  await user.click(within(form).getByRole('button', { name: 'Preview' }))
  await waitFor(() => expect(style).toHaveAccessibleDescription(/that style needs a chapter token/))
  await expectNoAccessibilityViolations(container)
})

test('the character settings are named in words, with every colon format', async () => {
  // Upstream's replace-illegal-characters switch and colon format.
  const cleaning: NamingSchemeResponse = {
    ...movie,
    fields: [
      ...movie.fields,
      {
        key: 'replace_illegal_characters',
        role: 'choice',
        value: 'no',
        default: 'no',
        tokens: [],
        choices: ['no', 'yes'],
      },
      {
        key: 'colon_replacement',
        role: 'choice',
        value: 'delete',
        default: 'delete',
        tokens: [],
        choices: ['delete', 'dash', 'space_dash', 'space_dash_space', 'smart'],
      },
    ],
  }
  stubHost({ 'GET /api/v1/naming': () => Response.json({ schemes: [cleaning] }) })
  const user = userEvent.setup()
  renderApp(<NamingPage />, { initialPath: '/settings/media-management' })

  const replace = await screen.findByRole('button', { name: /Replace illegal characters/ })
  expect(replace).toHaveTextContent('No — remove them')
  await user.click(within(movieForm()).getByRole('button', { name: /Colon replacement/ }))
  expect(
    (await screen.findAllByRole('option')).map((option) => option.textContent?.trim()),
  ).toEqual([
    'Delete',
    'Dash (Title-Part)',
    'Space dash (Title -Part)',
    'Space dash space (Title - Part)',
    'Smart (Title - Part, 10-30)',
  ])
})

test('pressing Enter in an unchanged admin naming form sends no PUT', async () => {
  const { requests } = stubHost({
    'GET /api/v1/naming': () => Response.json({ schemes: [movie] }),
  })
  const user = userEvent.setup()
  renderApp(<NamingPage />, { initialPath: '/settings/media-management' })

  const file = await screen.findByRole('textbox', { name: 'Movie file' })
  await user.click(file)
  await user.keyboard('{Enter}')

  expect(sent(requests, 'PUT', '/api/v1/naming/movie')).toHaveLength(0)
  expect(sent(requests, 'POST', '/api/v1/naming/movie/preview')).toHaveLength(0)
})

test('the audiobook scheme is named and words each of its templates and examples', async () => {
  const field = (key: string, value: string) => ({
    key,
    role: key.endsWith('file') ? ('file' as const) : ('folder' as const),
    value,
    default: value,
    tokens: [{ name: 'Book Title', numeric: false }],
    choices: [],
  })
  const audiobook: NamingSchemeResponse = {
    owner: 'audiobook',
    fields: [
      field('author_folder', '{Author}'),
      field('series_folder', '{Series}'),
      field('book_folder', '{Book Title} {{{Narrator}}}'),
      field('series_book_folder', '{Series Position:00} - {Book Title} {{{Narrator}}}'),
      field('single_file', '{Book Title}'),
      field('part_file', '{Part:00} - {Book Title}'),
    ],
    examples: [
      { key: 'book_folder', path: 'Frank Herbert/Dune {Scott Brick}' },
      { key: 'series_book_folder', path: 'Frank Herbert/Dune/01 - Dune {Scott Brick}' },
      { key: 'single_file', path: 'Frank Herbert/Dune {Scott Brick}/Dune.m4b' },
      { key: 'part_file', path: 'Frank Herbert/Dune/01 - Dune {Scott Brick}/01 - Dune.mp3' },
    ],
  }
  stubHost({ 'GET /api/v1/naming': () => Response.json({ schemes: [audiobook] }) })
  renderApp(<NamingPage />, { initialPath: '/settings/media-management' })

  const form = within(await screen.findByRole('form', { name: 'Audiobooks naming' }))
  for (const name of [
    'Author folder',
    'Series folder',
    'Book folder',
    'Book folder in a series',
    'Single file',
    'Part file',
  ]) {
    expect(form.getByRole('textbox', { name })).toBeInTheDocument()
  }
  const examples = screen.getByTestId('naming-examples')
  for (const name of ['Book folder', 'Book folder in a series', 'Single file', 'Part file']) {
    expect(within(examples).getByText(name)).toBeInTheDocument()
  }
  expect(
    within(examples).getByText('Frank Herbert/Dune {Scott Brick}/Dune.m4b'),
  ).toBeInTheDocument()
})
