import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { MessageKey } from '../i18n/catalog'
import { createI18n, type MessageValues } from '../i18n/i18n-context'
import { sourceLocale } from '../i18n/locales'
import { expectNoAccessibilityViolations } from '../test/axe'
import { mediaKinds, mediaKindsWithoutAudiobooks } from '../test/media-kinds'
import { renderApp } from '../test/render'
import { FormatsPage } from './formats-page'

/**
 * Route-level coverage of the custom-format configuration surface.
 *
 * The page is exercised as an operator walks it: read the stored rules, write
 * one, edit it, remove it, then ask the host what those rules say about a real
 * release. The request bodies are asserted where the host's answer depends on
 * them — a tester that quietly dropped the profile or the size would still
 * render a plausible verdict, which is the failure this file exists to catch.
 *
 * Copy is resolved through the same catalog the page renders from rather than
 * repeated as literals here. The manifest is the source and the catalog is
 * compiled from it, so a literal would assert the state of a build step instead
 * of the behaviour of this page.
 */

const source = createI18n(sourceLocale)

function label(key: MessageKey, values?: MessageValues): string {
  return source.t(key, values)
}

type Handler = (request: Request, url: URL) => Response | Promise<Response>

function stubHost(handlers: Readonly<Record<string, Handler>>): { requests: Request[] } {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      // Cloned on the way in: the assertions read bodies the client has already
      // handed to `fetch`, and a request body may only be consumed once.
      requests.push(request.clone())
      const url = new URL(request.url)
      const handler = handlers[url.pathname]
      if (handler === undefined)
        return Promise.resolve(Response.json({ detail: 'no' }, { status: 404 }))
      return Promise.resolve(handler(request, url))
    }),
  )
  return { requests }
}

function json(body: unknown, status = 200): Handler {
  return () => Response.json(body, { status })
}

/** The one request that matters to an assertion, with its body already read. */
async function sent(
  requests: readonly Request[],
  method: string,
  pathname: string,
): Promise<Record<string, unknown>> {
  const match = requests.find(
    (request) => request.method === method && new URL(request.url).pathname === pathname,
  )
  expect(match, `${method} ${pathname}`).toBeDefined()
  if (match === undefined) throw new Error(`${method} ${pathname} was never sent`)
  return (await match.json()) as Record<string, unknown>
}

const hdBloat = {
  enabled: true,
  id: 1,
  include_when_renaming: true,
  key: 'hd-bloat',
  media_kinds: ['movie', 'tv'],
  name: 'HD Bloat',
  specifications: [
    {
      kind: 'release-title',
      label: 'x265',
      negate: false,
      parameters: { pattern: 'x265' },
      required: false,
    },
    {
      kind: 'size',
      label: '',
      negate: true,
      parameters: { maximum: '20000000000', minimum: '1000000000' },
      required: true,
    },
  ],
}

const remux = {
  enabled: false,
  id: 2,
  include_when_renaming: false,
  key: 'remux',
  media_kinds: ['movie', 'tv'],
  name: 'Remux',
  specifications: [],
}

const profiles = [
  {
    cutoff: null,
    cutoff_format_score: 0,
    format_scores: { 'hd-bloat': 25 },
    groups: [['webdl-1080p']],
    key: 'web',
    language: null,
    min_format_score: 0,
    min_upgrade_format_score: 1,
    name: 'Web',
    upgrade_allowed: true,
  },
]

const testAnswer = {
  assumed_language: null,
  formats: [
    {
      enabled: true,
      key: 'hd-bloat',
      matched: true,
      name: 'HD Bloat',
      score: 25,
      specifications: [
        {
          kind: 'release-title',
          label: 'x265',
          matched: true,
          negate: false,
          parameters: { pattern: 'x265' },
          required: false,
        },
        {
          kind: 'resolution',
          label: '',
          matched: true,
          negate: false,
          parameters: { resolution: '1080' },
          required: false,
        },
      ],
    },
    {
      enabled: false,
      key: 'remux',
      matched: false,
      name: 'Remux',
      score: null,
      specifications: [
        {
          kind: 'quality-modifier',
          label: '',
          matched: false,
          negate: false,
          parameters: { modifier: 'remux' },
          required: false,
        },
      ],
    },
  ],
  profile: 'web',
  release: {
    edition: null,
    languages: ['english'],
    modifier: 'none',
    release_group: 'GRP',
    resolution: 1080,
    source: 'webdl',
    subtitle_languages: ['spanish'],
    title: 'Arrival 2016 1080p WEB-DL x265-GRP',
    year: 2016,
  },
  score: 25,
  size: 1_500_000_000,
  title: 'Arrival 2016 1080p WEB-DL x265-GRP',
}

function storedFormats(handlers: Readonly<Record<string, Handler>> = {}) {
  return stubHost({
    '/api/v1/custom-formats': json([hdBloat, remux]),
    '/api/v1/quality-profiles': json(profiles),
    ...handlers,
  })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

/**
 * Open one format's card.
 *
 * The toggle's accessible name is the format's name followed by its key, which
 * is what separates it from the "Edit {name}" and "Clone {name}" controls that
 * sit on the same line: only the toggle carries the lower-case key.
 */
async function openCard(
  user: ReturnType<typeof userEvent.setup>,
  key: string,
  name: string,
): Promise<HTMLElement> {
  const card = screen.getByTestId(`format-${key}`)
  await user.click(within(card).getByRole('button', { name: new RegExp(`^${name}`) }))
  return card
}

/** Put a document in the import field the way a paste does: all at once. */
function pasteDocument(document: unknown): void {
  fireEvent.change(screen.getByLabelText(label('formats.import.document')), {
    target: { value: JSON.stringify(document, null, 2) },
  })
}

test('every stored format states its size, its state and each test inside it', async () => {
  storedFormats()
  const user = userEvent.setup()

  const { container } = renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  expect(await screen.findByText('HD Bloat')).toBeInTheDocument()
  expect(screen.getByTestId('formats-list').children).toHaveLength(2)
  expect(screen.getByText(label('formats.count', { count: 2 }))).toBeInTheDocument()
  // A collapsed format says how much is inside it; its key is the host's
  // handle and is not shown to the reader.
  expect(screen.getByTestId('format-hd-bloat')).toHaveTextContent(
    label('formats.specifications.count', { count: 2 }),
  )
  expect(screen.getByTestId('format-hd-bloat')).not.toHaveTextContent('hd-bloat')
  expect(screen.getByTestId('format-remux')).toHaveTextContent(label('formats.disabled'))
  // Only the exception is marked: an enabled format carries no pill.
  expect(screen.getByTestId('format-hd-bloat')).not.toHaveTextContent(label('formats.enabled'))
  expect(screen.queryByTestId('format-specifications-hd-bloat')).not.toBeInTheDocument()
  expect(screen.queryByText(label('formats.specifications.empty'))).not.toBeInTheDocument()

  await openCard(user, 'hd-bloat', 'HD Bloat')
  // Opening one rule says nothing about its sibling.
  expect(screen.queryByText(label('formats.specifications.empty'))).not.toBeInTheDocument()
  const specifications = screen.getByTestId('format-specifications-hd-bloat')
  // The kind vocabulary is translated; every value inside it is the host's.
  expect(specifications).toHaveTextContent(label('formats.kind.release-title'))
  expect(specifications).toHaveTextContent(label('formats.kind.size'))
  expect(specifications).toHaveTextContent('x265')
  expect(specifications).toHaveTextContent(label('formats.parameter.minimum'))
  expect(specifications).toHaveTextContent('1000000000')
  expect(specifications).toHaveTextContent(label('formats.negate'))
  expect(specifications).toHaveTextContent(label('formats.required'))
  // A format with no tests says so rather than rendering an empty table.
  await openCard(user, 'remux', 'Remux')
  expect(screen.getByText(label('formats.specifications.empty'))).toBeInTheDocument()

  await expectNoAccessibilityViolations(container)
})

test('a new format is written with the specifications the form assembled', async () => {
  const created = {
    enabled: true,
    id: 3,
    include_when_renaming: false,
    key: 'bloat',
    media_kinds: [],
    name: 'Bloat',
    specifications: [
      {
        kind: 'size',
        label: 'oversized',
        negate: true,
        parameters: { maximum: '2000', minimum: '1000' },
        required: false,
      },
    ],
  }
  const { requests } = stubHost({
    '/api/v1/custom-formats': (request) =>
      request.method === 'POST' ? Response.json(created) : Response.json([]),
    '/api/v1/quality-profiles': json(profiles),
  })
  const user = userEvent.setup()

  const { container } = renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  expect(await screen.findByText(label('formats.empty'))).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: label('formats.create') }))
  // Only a name is asked for; the host derives the key from it.
  await user.type(screen.getByLabelText(label('formats.name'), { exact: false }), 'Bloat')
  await user.click(screen.getByRole('button', { name: label('formats.specification.add') }))

  // The kind decides which parameters exist, so it is chosen before them.
  await user.click(screen.getByRole('button', { name: new RegExp(label('formats.kind')) }))
  await user.click(await screen.findByRole('option', { name: label('formats.kind.size') }))
  await user.type(screen.getByLabelText(label('formats.parameter.minimum')), '1000')
  await user.type(screen.getByLabelText(label('formats.parameter.maximum')), '2000')
  await user.type(screen.getByLabelText(label('formats.label')), 'oversized')
  await user.click(screen.getByRole('checkbox', { name: label('formats.negate') }))
  await user.click(screen.getByRole('button', { name: label('formats.save') }))

  expect(await screen.findByText(label('formats.saved', { name: 'Bloat' }))).toBeInTheDocument()
  const body = await sent(requests, 'POST', '/api/v1/custom-formats')
  expect(body).toMatchObject({
    enabled: true,
    include_when_renaming: false,
    key: null,
    name: 'Bloat',
    specifications: [
      {
        kind: 'size',
        label: 'oversized',
        negate: true,
        parameters: { maximum: '2000', minimum: '1000' },
        required: false,
      },
    ],
  })

  await expectNoAccessibilityViolations(container)
})

test('a subtitle-language test is written with its flag as the host spells it', async () => {
  const created = {
    enabled: true,
    id: 4,
    include_when_renaming: false,
    key: 'other-subs',
    media_kinds: [],
    name: 'Other subs',
    specifications: [
      {
        kind: 'subtitle-language',
        label: '',
        negate: false,
        parameters: { language: 'english', others_only: 'true' },
        required: false,
      },
    ],
  }
  const { requests } = stubHost({
    '/api/v1/custom-formats': (request) =>
      request.method === 'POST' ? Response.json(created) : Response.json([]),
    '/api/v1/quality-profiles': json(profiles),
  })
  const user = userEvent.setup()

  const { container } = renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  expect(await screen.findByText(label('formats.empty'))).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: label('formats.create') }))
  await user.type(screen.getByLabelText(label('formats.name'), { exact: false }), 'Other subs')
  await user.click(screen.getByRole('button', { name: label('formats.specification.add') }))
  await user.click(screen.getByRole('button', { name: new RegExp(label('formats.kind')) }))
  await user.click(
    await screen.findByRole('option', { name: label('formats.kind.subtitle-language') }),
  )
  await user.type(screen.getByLabelText(label('formats.parameter.language')), 'english')
  // A yes/no the host reads as `true`/`false` is a checkbox, not a text field.
  await user.click(screen.getByRole('checkbox', { name: label('formats.parameter.others_only') }))
  await user.click(screen.getByRole('button', { name: label('formats.save') }))

  expect(
    await screen.findByText(label('formats.saved', { name: 'Other subs' })),
  ).toBeInTheDocument()
  expect(await sent(requests, 'POST', '/api/v1/custom-formats')).toMatchObject({
    name: 'Other subs',
    specifications: [
      {
        kind: 'subtitle-language',
        negate: false,
        parameters: { language: 'english', others_only: 'true' },
        required: false,
      },
    ],
  })

  await expectNoAccessibilityViolations(container)
})

test('editing a stored format keeps its key and writes back to it', async () => {
  const { requests } = storedFormats({
    '/api/v1/custom-formats/hd-bloat': json({ ...hdBloat, name: 'HD Bloat v2' }),
  })
  const user = userEvent.setup()

  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await screen.findByText('HD Bloat')
  await user.click(
    screen.getByRole('button', { name: label('formats.edit.label', { name: 'HD Bloat' }) }),
  )

  // The editor arrives carrying what the host stores, not an empty form, and
  // asks for no key: the host keeps the one it stored under a rename.
  expect(screen.queryByLabelText(/^Key/)).not.toBeInTheDocument()
  expect(screen.getByLabelText(label('formats.parameter.pattern'))).toHaveValue('x265')

  const name = screen.getByLabelText(label('formats.name'), { exact: false })
  await user.clear(name)
  await user.type(name, 'HD Bloat v2')
  // The second specification is dropped, which is the edit being asserted.
  await user.click(
    screen.getByRole('button', {
      name: label('formats.specification.remove.label', { position: 2 }),
    }),
  )
  await user.click(screen.getByRole('button', { name: label('formats.save') }))

  expect(
    await screen.findByText(label('formats.saved', { name: 'HD Bloat v2' })),
  ).toBeInTheDocument()
  const body = await sent(requests, 'PUT', '/api/v1/custom-formats/hd-bloat')
  expect(body).toMatchObject({
    key: 'hd-bloat',
    name: 'HD Bloat v2',
    specifications: [
      { kind: 'release-title', label: 'x265', negate: false, parameters: { pattern: 'x265' } },
    ],
  })
})

test('a name another format already has is refused at the field, whatever its case', async () => {
  // Two formats of one name are two score rows in every profile that nobody
  // can tell apart. A format keeps its own name through an edit.
  const { requests } = storedFormats({
    '/api/v1/custom-formats/hd-bloat': json({ ...hdBloat, name: 'HD BLOAT' }),
  })
  const user = userEvent.setup()

  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })
  await screen.findByText('HD Bloat')
  await user.click(
    screen.getByRole('button', { name: label('formats.edit.label', { name: 'HD Bloat' }) }),
  )
  const name = screen.getByLabelText(label('formats.name'), { exact: false })
  await user.clear(name)
  await user.type(name, ' remux ')
  await user.click(screen.getByRole('button', { name: label('formats.save') }))

  expect(name).toHaveAccessibleDescription(label('formats.name.taken', { name: 'remux' }))
  expect(name).toHaveAttribute('aria-invalid', 'true')
  // The refusal is heard where it is fixed.
  await waitFor(() => expect(name).toHaveFocus())
  expect(requests.some((request) => request.method === 'PUT')).toBe(false)

  // Typing again clears the refusal; its own name in another case saves.
  await user.clear(name)
  await user.type(name, 'HD BLOAT')
  expect(name).not.toHaveAttribute('aria-invalid')
  await user.click(screen.getByRole('button', { name: label('formats.save') }))
  expect(await screen.findByText(label('formats.saved', { name: 'HD BLOAT' }))).toBeInTheDocument()
})

test('removing a format asks first and names what it is about to remove', async () => {
  const { requests } = storedFormats({
    '/api/v1/custom-formats/hd-bloat': json(null, 204),
  })
  const user = userEvent.setup()

  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await screen.findByText('HD Bloat')
  await user.click(
    screen.getByRole('button', { name: label('row.more.label', { subject: 'HD Bloat' }) }),
  )
  await user.click(await screen.findByRole('menuitem', { name: label('formats.remove') }))
  // Nothing is written by choosing Remove: the question is asked first.
  expect(
    screen.getByText(label('formats.remove.question', { name: 'HD Bloat' })),
  ).toBeInTheDocument()
  expect(requests.some((request) => request.method === 'DELETE')).toBe(false)

  await user.click(screen.getByRole('button', { name: label('formats.remove.confirm') }))

  await vi.waitFor(() => {
    expect(
      requests.some(
        (request) =>
          request.method === 'DELETE' &&
          new URL(request.url).pathname === '/api/v1/custom-formats/hd-bloat',
      ),
    ).toBe(true)
  })
})

test('a live test carries the profile and the size, and reports every verdict', async () => {
  const { requests } = storedFormats({
    '/api/v1/custom-formats/test': async (request) => {
      const body = (await request.json()) as { profile: string | null; size: number | null }
      return Response.json({
        ...testAnswer,
        profile: body.profile,
        score: body.profile === null ? null : testAnswer.score,
        size: body.size,
      })
    },
  })
  const user = userEvent.setup()

  const { container } = renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await screen.findByText('HD Bloat')
  await user.type(
    screen.getByLabelText(label('formats.test.release')),
    'Arrival 2016 1080p WEB-DL x265-GRP',
  )
  // A size specification cannot be answered from a title, so the bytes are a
  // field of their own rather than something the client infers.
  await user.type(screen.getByLabelText(label('formats.test.size')), '1500000000')
  await user.click(screen.getByRole('button', { name: new RegExp(label('formats.test.profile')) }))
  await user.click(await screen.findByRole('option', { name: 'Web' }))
  await user.click(screen.getByRole('button', { name: label('formats.test.submit') }))

  const verdicts = await screen.findByTestId('format-verdicts')
  const body = await sent(requests, 'POST', '/api/v1/custom-formats/test')
  expect(body).toEqual({
    media_kind: null,
    profile: 'web',
    size: 1_500_000_000,
    title: 'Arrival 2016 1080p WEB-DL x265-GRP',
  })

  // How the title parsed is on the page: a format that did not claim a release
  // usually did not because the parse disagreed with the reader.
  const outcome = screen.getByTestId('format-test')
  expect(outcome).toHaveTextContent('webdl')
  expect(outcome).toHaveTextContent('GRP')
  expect(outcome).toHaveTextContent('English')
  expect(outcome).toHaveTextContent(label('formats.release.subtitleLanguages'))
  expect(outcome).toHaveTextContent('Spanish')
  expect(screen.getByText(label('formats.test.score', { score: 25 }))).toBeInTheDocument()

  const rows = [...verdicts.querySelectorAll('tbody tr')]
  expect(rows).toHaveLength(2)
  const [matched, unmatched] = rows
  expect(matched).toHaveTextContent('HD Bloat')
  expect(matched).toHaveTextContent('25')
  // Both of the matched format's own specifications fired; the disabled format
  // is reported as disabled rather than omitted, and carries no score.
  expect(toneList(matched, 'li [data-tone]')).toEqual(['ok', 'ok'])
  expect(unmatched).toHaveTextContent('Remux')
  expect(unmatched).toHaveTextContent(label('formats.test.unmatched'))
  expect(unmatched).toHaveTextContent(label('formats.disabled'))
  expect(unmatched).toHaveTextContent(label('formats.test.noScore'))
  expect(toneList(unmatched, 'li [data-tone]')).toEqual(['idle'])

  const release = screen.getByLabelText(label('formats.test.release'))
  await user.clear(release)
  await user.type(release, 'Arrival 2016 1080p')
  await user.clear(screen.getByLabelText(label('formats.test.size')))
  await user.click(screen.getByRole('button', { name: new RegExp(label('formats.test.profile')) }))
  await user.click(await screen.findByRole('option', { name: label('formats.test.profile.none') }))
  await user.click(screen.getByRole('button', { name: label('formats.test.submit') }))

  expect(await screen.findByText(label('formats.test.score.none'))).toBeInTheDocument()
  const testRequests = requests.filter(
    (request) =>
      request.method === 'POST' && new URL(request.url).pathname === '/api/v1/custom-formats/test',
  )
  expect(testRequests).toHaveLength(2)
  expect(await testRequests[1]?.json()).toEqual({
    media_kind: null,
    profile: null,
    size: null,
    title: 'Arrival 2016 1080p',
  })
  await expectNoAccessibilityViolations(container)
})

test('a clone is written as a new format and leaves the one it copied alone', async () => {
  const cloneName = label('formats.clone.name', { name: 'HD Bloat' })
  const created = { ...hdBloat, id: 3, key: 'hd-bloat-strict', name: cloneName }
  const { requests } = storedFormats({
    '/api/v1/custom-formats': (request) =>
      request.method === 'POST' ? Response.json(created) : Response.json([hdBloat, remux]),
  })
  const user = userEvent.setup()

  const { container } = renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await screen.findByText('HD Bloat')
  await user.click(
    screen.getByRole('button', { name: label('row.more.label', { subject: 'HD Bloat' }) }),
  )
  await user.click(await screen.findByRole('menuitem', { name: label('formats.clone') }))

  // The editor is a new format's, carrying the source's tests and no key:
  // the host derives a fresh one from the copy's name.
  expect(screen.getByText(label('formats.editor.clone', { name: 'HD Bloat' }))).toBeInTheDocument()
  expect(screen.getByLabelText(label('formats.name'), { exact: false })).toHaveValue(cloneName)
  expect(screen.getByLabelText(label('formats.parameter.pattern'))).toHaveValue('x265')

  await user.click(screen.getByRole('button', { name: label('formats.save') }))

  expect(await screen.findByText(label('formats.saved', { name: cloneName }))).toBeInTheDocument()
  const body = await sent(requests, 'POST', '/api/v1/custom-formats')
  expect(body).toMatchObject({
    enabled: true,
    include_when_renaming: true,
    key: null,
    name: cloneName,
    specifications: hdBloat.specifications,
  })
  // The format that was copied was not touched, by this write or any other.
  expect(
    requests.some((request) => new URL(request.url).pathname.endsWith('/custom-formats/hd-bloat')),
  ).toBe(false)
  // Saving closes the editor, so the list below it is the only version of the
  // format still on screen.
  expect(screen.queryByTestId('format-editor')).not.toBeInTheDocument()

  await expectNoAccessibilityViolations(container)
})

const defaultLibraryViews = {
  list_facts: ['files', 'missing'],
  poster_facts: [],
  table_columns: ['year', 'items', 'files', 'missing', 'monitored'],
}

/** The media kinds a host running both modules lists. */
const bothKinds = json([
  {
    id: 'movie',
    presentation_kind: 'movie',
    quality_domain: 'video',
    acquisition_enabled: true,
    cover_aspect: 'poster',
    default_library_views: defaultLibraryViews,
    enabled: true,
    optional: false,
  },
  {
    id: 'tv',
    presentation_kind: 'series',
    quality_domain: 'video',
    acquisition_enabled: true,
    cover_aspect: 'poster',
    default_library_views: defaultLibraryViews,
    enabled: true,
    optional: false,
  },
])

/** Radarr's guide format, stored for movies alone. */
const movieLq = {
  enabled: true,
  id: 5,
  include_when_renaming: false,
  key: 'lq',
  media_kinds: ['movie'],
  name: 'LQ',
  specifications: [
    {
      kind: 'release-group',
      label: 'MOVIE-GROUP',
      negate: false,
      parameters: { pattern: 'MOVIE-GROUP' },
      required: false,
    },
  ],
}

test('a format is scoped to the media kinds the host lists, and names clash only within one', async () => {
  const created = { ...movieLq, id: 6, key: 'lq-2', media_kinds: ['tv'], specifications: [] }
  const { requests } = stubHost({
    '/api/v1/custom-formats': (request) =>
      request.method === 'POST' ? Response.json(created) : Response.json([movieLq]),
    '/api/v1/media-kinds': bothKinds,
    '/api/v1/quality-profiles': json(profiles),
  })
  const user = userEvent.setup()

  const { container } = renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  // Only a narrower scope than every kind is marked on a stored format.
  expect(await screen.findByTestId('format-lq')).toHaveTextContent(
    label('formats.mediaKinds.only', { kinds: label('mediaKind.movie') }),
  )
  await user.click(screen.getByRole('button', { name: label('formats.create') }))
  await user.type(screen.getByLabelText(label('formats.name'), { exact: false }), 'LQ')
  const movies = screen.getByRole('checkbox', { name: label('mediaKind.movie') })
  const series = screen.getByRole('checkbox', { name: label('mediaKind.tv') })
  // A new format judges every kind, so it meets the movie format's name.
  expect(movies).toBeChecked()
  expect(series).toBeChecked()
  await user.click(screen.getByRole('button', { name: label('formats.save') }))
  const name = screen.getByLabelText(label('formats.name'), { exact: false })
  expect(name).toHaveAccessibleDescription(label('formats.name.taken', { name: 'LQ' }))
  expect(requests.some((request) => request.method === 'POST')).toBe(false)

  // Scoped to series alone, it never judges a release the movie format does.
  await user.click(movies)
  expect(name).not.toHaveAttribute('aria-invalid')
  // A format judging nothing would be a removal, so the last kind stays ticked.
  expect(series).toBeDisabled()
  await user.click(screen.getByRole('button', { name: label('formats.save') }))

  expect(await screen.findByText(label('formats.saved', { name: 'LQ' }))).toBeInTheDocument()
  expect(await sent(requests, 'POST', '/api/v1/custom-formats')).toMatchObject({
    key: null,
    media_kinds: ['tv'],
    name: 'LQ',
  })

  await expectNoAccessibilityViolations(container)
})

test('a live test names the title whose original language stood in for the release', async () => {
  storedFormats({
    '/api/v1/custom-formats/test': json({
      ...testAnswer,
      assumed_language: { language: 'japanese', target: 'tv/example', title: 'Example Show' },
      release: { ...testAnswer.release, languages: ['unknown'] },
    }),
  })
  const user = userEvent.setup()

  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await screen.findByText('HD Bloat')
  await user.type(screen.getByLabelText(label('formats.test.release')), 'Example Show S01')
  await user.click(screen.getByRole('button', { name: label('formats.test.submit') }))

  expect(await screen.findByTestId('format-test')).toHaveTextContent(
    label('formats.release.languages.assumed', { language: 'Japanese', title: 'Example Show' }),
  )
})

test('a live test can ask only for the formats one media kind is judged by', async () => {
  const { requests } = storedFormats({
    '/api/v1/custom-formats/test': json({ ...testAnswer, formats: [], profile: null, score: null }),
    '/api/v1/media-kinds': bothKinds,
  })
  const user = userEvent.setup()

  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await screen.findByText('HD Bloat')
  await user.type(screen.getByLabelText(label('formats.test.release')), 'Show S01E01 1080p')
  await user.click(
    screen.getByRole('button', { name: new RegExp(label('formats.test.mediaKind')) }),
  )
  await user.click(await screen.findByRole('option', { name: label('mediaKind.tv') }))
  await user.click(screen.getByRole('button', { name: label('formats.test.submit') }))

  await screen.findByTestId('format-test')
  expect(await sent(requests, 'POST', '/api/v1/custom-formats/test')).toEqual({
    media_kind: 'tv',
    profile: null,
    size: null,
    title: 'Show S01E01 1080p',
  })
})

test('an import for one media kind stores new formats for it and splits a shared one', async () => {
  const seriesLq = { ...movieLq, id: 6, key: 'lq-2', media_kinds: ['tv'] }
  const sharedRemux = {
    ...movieLq,
    id: 8,
    key: 'remux',
    media_kinds: ['movie', 'tv'],
    name: 'Remux',
  }
  const translated = (key: string, name: string, conflict: boolean) => ({
    conflict,
    enabled: true,
    include_when_renaming: false,
    key,
    losses: [],
    name,
    specifications: movieLq.specifications,
  })
  const { requests } = stubHost({
    '/api/v1/custom-formats': (request) =>
      request.method === 'POST'
        ? Response.json({ ...movieLq, id: 7, key: 'hevc', media_kinds: ['tv'], name: 'HEVC' })
        : Response.json([movieLq, seriesLq, sharedRemux]),
    '/api/v1/custom-formats/import': json({
      formats: [
        {
          enabled: true,
          key: 'remux-2',
          losses: [],
          name: 'Remux',
          refusal: '',
          replaced: true,
          specifications: 1,
          stored: true,
        },
      ],
      disabled: 0,
      refused: 0,
      stored: 1,
    }),
    '/api/v1/custom-formats/lq-2': json(seriesLq),
    // As the host previews a series import: the series LQ is landed on, the
    // movie one is not, and Remux lands on the format every kind shares.
    '/api/v1/custom-formats/translate': json({
      formats: [
        translated('hevc', 'HEVC', false),
        translated('lq-2', 'LQ', true),
        translated('remux', 'Remux', true),
      ],
    }),
    '/api/v1/media-kinds': bothKinds,
    '/api/v1/quality-profiles': json(profiles),
  })
  const user = userEvent.setup()

  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await screen.findByTestId('format-lq')
  pasteDocument([{ name: 'HEVC' }, { name: 'LQ' }, { name: 'Remux' }])
  await user.click(
    screen.getByRole('button', { name: new RegExp(label('formats.import.mediaKind')) }),
  )
  await user.click(await screen.findByRole('option', { name: label('mediaKind.tv') }))
  await user.click(screen.getByRole('checkbox', { name: label('formats.import.replace') }))
  await user.click(screen.getByRole('button', { name: label('formats.import.submit') }))

  const report = await screen.findByTestId('format-import-report')
  expect(await sent(requests, 'POST', '/api/v1/custom-formats/translate')).toMatchObject({
    media_kinds: ['tv'],
    replace: true,
  })
  expect(await sent(requests, 'POST', '/api/v1/custom-formats')).toMatchObject({
    key: 'hevc',
    media_kinds: ['tv'],
  })
  // A format judging only the chosen kind is rewritten and keeps its scope.
  expect(await sent(requests, 'PUT', '/api/v1/custom-formats/lq-2')).toMatchObject({
    key: 'lq-2',
    media_kinds: ['tv'],
  })
  // One every kind shares is never rewritten from here: the host gives series
  // their own copy, and the report names it.
  expect(
    requests.some((request) => new URL(request.url).pathname === '/api/v1/custom-formats/remux'),
  ).toBe(false)
  expect(await sent(requests, 'POST', '/api/v1/custom-formats/import')).toEqual({
    documents: [{ name: 'Remux' }],
    media_kinds: ['tv'],
    replace: true,
    surface: 'radarr',
  })
  expect(report).toHaveTextContent('remux-2')
})

/**
 * The translation is the host's, so these tests stub the host's routes and
 * assert the page *uses what it was given*.
 *
 * That is the property worth pinning now. The page used to translate documents
 * itself, and the risk then was that its mapping and the host's would drift.
 * The risk now is subtler: that the page previews the host's answer and then
 * quietly writes something it derived instead. So the translated conditions
 * these stubs return are deliberately not derivable from the document text —
 * a label the document never states — and the write is asserted against them.
 * A page that re-derived would fail here.
 */

/** One TRaSH-shaped document, in the shape the compat surface already accepts. */
const dolbyVision = {
  includeCustomFormatWhenRenaming: true,
  name: 'DV HDR10',
  specifications: [
    {
      fields: [{ name: 'value', value: '\\bDV\\b' }],
      implementation: 'ReleaseTitleSpecification',
      name: 'DV',
      negate: false,
      required: false,
    },
    {
      fields: [{ name: 'value', value: 2160 }],
      implementation: 'ResolutionSpecification',
      name: '2160p',
      negate: false,
      required: true,
    },
  ],
}

/**
 * What the host says that document becomes. The labels are the host's, not the
 * document's: only an answer taken from this reply can produce them.
 */
const dolbyVisionTranslated = {
  conflict: false,
  enabled: true,
  include_when_renaming: true,
  key: 'dv-hdr10',
  losses: [],
  name: 'DV HDR10',
  specifications: [
    {
      kind: 'release-title',
      label: 'host-said-DV',
      negate: false,
      parameters: { pattern: '\\bDV\\b' },
      required: false,
    },
    {
      kind: 'resolution',
      label: 'host-said-2160p',
      negate: false,
      parameters: { resolution: '2160' },
      required: true,
    },
  ],
}

test('an imported document is stored exactly as the host translated it', async () => {
  const stored = {
    enabled: true,
    id: 4,
    include_when_renaming: true,
    key: 'dv-hdr10',
    media_kinds: [],
    name: 'DV HDR10',
    specifications: [],
  }
  const { requests } = storedFormats({
    '/api/v1/custom-formats': (request) =>
      request.method === 'POST' ? Response.json(stored) : Response.json([hdBloat, remux]),
    '/api/v1/custom-formats/translate': json({ formats: [dolbyVisionTranslated] }),
  })
  const user = userEvent.setup()

  const { container } = renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await screen.findByText('HD Bloat')
  // A chosen file only fills the field, so the document on screen stays the
  // one thing that will be sent and can still be corrected first.
  await user.upload(
    screen.getByLabelText(label('formats.import.file')),
    new File([JSON.stringify([dolbyVision])], 'trash.json', { type: 'application/json' }),
  )
  await waitFor(() => {
    expect(screen.getByLabelText(label('formats.import.document'))).toHaveValue(
      JSON.stringify([dolbyVision]),
    )
  })
  await user.click(screen.getByRole('button', { name: label('formats.import.submit') }))

  const report = await screen.findByTestId('format-import-report')
  expect(report).toHaveTextContent(
    label('formats.import.created', { name: 'DV HDR10', slug: 'dv-hdr10' }),
  )
  expect(report).toHaveTextContent(label('formats.import.summary', { skipped: 0, stored: 1 }))
  expect(screen.queryByText(label('formats.import.notes'))).not.toBeInTheDocument()

  // The document went to the host untouched, with the surface it must never
  // guess and the overwrite decision the reader made.
  expect(await sent(requests, 'POST', '/api/v1/custom-formats/translate')).toEqual({
    documents: [dolbyVision],
    media_kinds: [],
    replace: false,
    surface: 'radarr',
  })

  // And what was stored is the host's answer verbatim — the labels prove it
  // came from the reply rather than from the document.
  expect(await sent(requests, 'POST', '/api/v1/custom-formats')).toEqual({
    enabled: true,
    include_when_renaming: true,
    key: 'dv-hdr10',
    media_kinds: [],
    name: 'DV HDR10',
    specifications: dolbyVisionTranslated.specifications,
  })

  await expectNoAccessibilityViolations(container)
})

test('every loss the host can report reaches the reader as a sentence', async () => {
  // The mapping is exhaustive over the five tokens the host defines, and a
  // sixth it might grow is reported as itself rather than dropped — a
  // condition missing from this list is the exact failure the list prevents.
  const translated = {
    conflict: false,
    enabled: false,
    include_when_renaming: false,
    key: 'everything',
    losses: [
      { implementation: 'IndexerFlagSpecification', reason: 'unknown-implementation' },
      { implementation: 'LanguageSpecification', reason: 'unmappable-value' },
      { implementation: 'YearSpecification', reason: 'invalid-value' },
      { implementation: 'QualitySpecification', reason: 'unnumbered-value' },
      { implementation: 'subtitle-language', reason: 'native-only' },
      { implementation: '', reason: 'unknown-implementation' },
      { implementation: 'FutureSpecification', reason: 'something-new' },
    ],
    name: 'Everything',
    specifications: [
      {
        kind: 'release-title',
        label: '',
        negate: false,
        parameters: { pattern: 'x' },
        required: false,
      },
    ],
  }
  const { requests } = storedFormats({
    '/api/v1/custom-formats': (request) =>
      request.method === 'POST'
        ? Response.json({ ...translated, id: 6 })
        : Response.json([hdBloat, remux]),
    '/api/v1/custom-formats/translate': json({ formats: [translated] }),
  })
  const user = userEvent.setup()

  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await screen.findByText('HD Bloat')
  pasteDocument([{ name: 'Everything' }])
  await user.click(screen.getByRole('button', { name: label('formats.import.submit') }))

  const report = await screen.findByTestId('format-import-report')
  expect(report).toHaveTextContent(
    label('formats.transfer.loss.unknown', { implementation: 'IndexerFlagSpecification' }),
  )
  expect(report).toHaveTextContent(
    label('formats.transfer.loss.unmappable', { implementation: 'LanguageSpecification' }),
  )
  expect(report).toHaveTextContent(
    label('formats.transfer.loss.invalid', { implementation: 'YearSpecification' }),
  )
  expect(report).toHaveTextContent(
    label('formats.transfer.loss.unnumbered', {
      implementation: 'QualitySpecification',
      surface: label('formats.transfer.surface.radarr'),
    }),
  )
  expect(report).toHaveTextContent(
    label('formats.transfer.loss.native-only', {
      implementation: 'subtitle-language',
      surface: label('formats.transfer.surface.radarr'),
    }),
  )
  // A condition that names no implementation is its own sentence rather than
  // one reading "  has no equivalent here".
  expect(report).toHaveTextContent(label('formats.transfer.loss.unnamed'))
  expect(report).toHaveTextContent(
    label('formats.transfer.loss.unrecognised', {
      implementation: 'FutureSpecification',
      reason: 'something-new',
    }),
  )
  // Whatever else it says, it never shows a reader a raw token on its own.
  expect(report.textContent).not.toContain('unknown-implementation')
  expect(report.textContent).not.toContain('unnumbered-value')
  expect(report).toHaveTextContent(label('formats.import.disabled'))
  expect(await sent(requests, 'POST', '/api/v1/custom-formats')).toMatchObject({
    enabled: false,
    key: 'everything',
  })
})

test('a collision the preview could not see is still reported, not thrown', async () => {
  // Preview conflict flags are hints. One conflict appears before the write;
  // another disappears before the write, and the write answers both cases.
  const translated = (key: string, name: string, conflict: boolean) => ({
    conflict,
    enabled: true,
    include_when_renaming: false,
    key,
    losses: [],
    name,
    specifications: [
      {
        kind: 'release-title',
        label: '',
        negate: false,
        parameters: { pattern: name },
        required: false,
      },
    ],
  })
  const { requests } = storedFormats({
    '/api/v1/custom-formats': async (request) => {
      if (request.method !== 'POST') return Response.json([hdBloat, remux])
      const body = (await request.json()) as { key: string }
      if (body.key === 'hd-bloat') return Response.json({ ...hdBloat, id: 9 })
      return body.key === 'anime-dual-audio'
        ? Response.json({ ...translated(body.key, 'Anime Dual Audio', false), id: 7 })
        : Response.json({ detail: 'a format is already stored under that key' }, { status: 409 })
    },
    '/api/v1/custom-formats/translate': json({
      formats: [
        translated('anime-dual-audio', 'Anime Dual Audio', false),
        translated('anime-dub', 'Anime Dub', false),
        {
          conflict: true,
          enabled: true,
          include_when_renaming: false,
          key: 'hd-bloat',
          losses: [],
          name: 'HD Bloat',
          specifications: hdBloat.specifications,
        },
      ],
    }),
  })
  const user = userEvent.setup()

  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await screen.findByText('HD Bloat')
  pasteDocument([{ name: 'Anime Dual Audio' }, { name: 'Anime Dub' }, { name: 'HD Bloat' }])
  await user.click(screen.getByRole('button', { name: label('formats.import.submit') }))

  const report = await screen.findByTestId('format-import-report')
  expect(report).toHaveTextContent(
    label('formats.import.created', { name: 'Anime Dual Audio', slug: 'anime-dual-audio' }),
  )
  // The second is reported as the collision it is, in the page's own words,
  // rather than surfacing the host's raw refusal as an unexpected error.
  expect(report).toHaveTextContent(
    label('formats.import.conflict', { name: 'Anime Dub', slug: 'anime-dub' }),
  )
  expect(report).toHaveTextContent(
    label('formats.import.created', { name: 'HD Bloat', slug: 'hd-bloat' }),
  )
  expect(report).not.toHaveTextContent(
    label('formats.import.conflict', { name: 'HD Bloat', slug: 'hd-bloat' }),
  )
  expect(report).toHaveTextContent(label('formats.import.summary', { skipped: 1, stored: 2 }))
  // Two stored around one refusal, and the batch continued through it.
  expect(
    requests.filter(
      (request) =>
        request.method === 'POST' && new URL(request.url).pathname === '/api/v1/custom-formats',
    ),
  ).toHaveLength(3)
})

test('an overwrite the preview thought unnecessary still overwrites', async () => {
  // The mirror image: the preview said the key was free, the create finds it
  // taken, and the reader asked for overwriting. The library is right and the
  // write is retried against what is actually there.
  const translated = {
    conflict: false,
    enabled: true,
    include_when_renaming: true,
    key: 'hd-bloat',
    losses: [],
    name: 'HD Bloat',
    specifications: hdBloat.specifications,
  }
  const { requests } = storedFormats({
    '/api/v1/custom-formats': (request) =>
      request.method === 'POST'
        ? Response.json({ detail: 'a format is already stored under that key' }, { status: 409 })
        : Response.json([hdBloat, remux]),
    '/api/v1/custom-formats/hd-bloat': json(hdBloat),
    '/api/v1/custom-formats/translate': json({ formats: [translated] }),
  })
  const user = userEvent.setup()

  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await screen.findByText('HD Bloat')
  pasteDocument([{ name: 'HD Bloat' }])
  await user.click(screen.getByRole('checkbox', { name: label('formats.import.replace') }))
  await user.click(screen.getByRole('button', { name: label('formats.import.submit') }))

  const report = await screen.findByTestId('format-import-report')
  expect(report).toHaveTextContent(
    label('formats.import.replaced', { name: 'HD Bloat', slug: 'hd-bloat' }),
  )
  expect(await sent(requests, 'PUT', '/api/v1/custom-formats/hd-bloat')).toMatchObject({
    key: 'hd-bloat',
    specifications: hdBloat.specifications,
  })
})

test('a document the host exported imports back through the host, and collides', async () => {
  const exported = {
    document: {
      includeCustomFormatWhenRenaming: true,
      name: 'HD Bloat',
      specifications: [
        {
          fields: [{ name: 'value', value: 'x265' }],
          implementation: 'ReleaseTitleSpecification',
          name: 'x265',
          negate: false,
          required: false,
        },
      ],
    },
    key: 'hd-bloat',
    losses: [],
    name: 'HD Bloat',
  }
  // The translation of that document, carrying the stored format's own
  // conditions back. The round trip is the host's inverse pair, not a mirror
  // of it kept in this page.
  const translated = {
    conflict: true,
    enabled: true,
    include_when_renaming: true,
    key: 'hd-bloat',
    losses: [],
    name: 'HD Bloat',
    specifications: hdBloat.specifications,
  }
  const { requests } = storedFormats({
    // The create is what discovers the key is taken. The preview's `conflict`
    // only chose which verb to try first; the host's answer is the one that
    // decides, so this refusal is the collision being reported.
    '/api/v1/custom-formats': (request) =>
      request.method === 'POST'
        ? Response.json({ detail: 'a format is already stored under that key' }, { status: 409 })
        : Response.json([hdBloat, remux]),
    '/api/v1/custom-formats/export': json({ formats: [exported] }),
    '/api/v1/custom-formats/hd-bloat': json(hdBloat),
    '/api/v1/custom-formats/translate': json({ formats: [translated] }),
  })
  const user = userEvent.setup()

  const { container } = renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await screen.findByText('HD Bloat')
  await user.click(
    screen.getByRole('checkbox', { name: label('formats.export.select', { name: 'HD Bloat' }) }),
  )
  expect(screen.getByText(label('formats.export.selected', { count: 1 }))).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: label('formats.export.build') }))

  const document = (await screen.findByTestId('format-export-document')).textContent ?? ''
  expect(await sent(requests, 'POST', '/api/v1/custom-formats/export')).toEqual({
    keys: ['hd-bloat'],
    surface: 'radarr',
  })
  // Nothing was left out, so nothing is reported left out.
  expect(screen.queryByTestId('format-export-losses')).not.toBeInTheDocument()
  // The document is offered as a file too, for a reader who can take one.
  expect(screen.getByRole('link', { name: label('formats.export.download') })).toHaveAttribute(
    'download',
    'solarr-custom-formats.json',
  )

  fireEvent.change(screen.getByLabelText(label('formats.import.document')), {
    target: { value: document },
  })
  await user.click(screen.getByRole('button', { name: label('formats.import.submit') }))

  await screen.findByTestId('format-import-report')
  // What went back is exactly what came out — the page serialises the host's
  // documents and re-sends them, translating neither direction itself.
  expect(await sent(requests, 'POST', '/api/v1/custom-formats/translate')).toEqual({
    documents: [exported.document],
    media_kinds: [],
    replace: false,
    surface: 'radarr',
  })

  // The key is already stored, and that is reported rather than worked around.
  // Nothing in a document tells a re-imported guide apart from a name two
  // applications happen to share, so the overwrite is the reader's to ask for.
  expect(screen.getByTestId('format-import-report')).toHaveTextContent(
    label('formats.import.conflict', { name: 'HD Bloat', slug: 'hd-bloat' }),
  )
  expect(requests.some((request) => request.method === 'PUT')).toBe(false)

  await user.click(screen.getByRole('checkbox', { name: label('formats.import.replace') }))
  await user.click(screen.getByRole('button', { name: label('formats.import.submit') }))

  await vi.waitFor(() => {
    expect(requests.some((request) => request.method === 'PUT')).toBe(true)
  })
  // Round trip complete: the conditions written back are the ones the format
  // started with, having crossed the host's export and its translation.
  expect(await sent(requests, 'PUT', '/api/v1/custom-formats/hd-bloat')).toMatchObject({
    include_when_renaming: true,
    name: 'HD Bloat',
    specifications: hdBloat.specifications,
  })

  await expectNoAccessibilityViolations(container)
})

/** The tone every status pill under `selector` carries, in document order. */
function toneList(row: Element | undefined, selector: string): string[] {
  expect(row).toBeDefined()
  return [...(row?.querySelectorAll(selector) ?? [])].map(
    (element) => element.getAttribute('data-tone') ?? '',
  )
}

test('deleting a format keeps focus inside the formats panel', async () => {
  let current = [hdBloat, remux]
  stubHost({
    '/api/v1/custom-formats': () => Response.json(current),
    '/api/v1/media-kinds': () => Response.json([]),
    '/api/v1/quality-profiles': () => Response.json(profiles),
    '/api/v1/custom-formats/hd-bloat': () => {
      current = [remux]
      return new Response(null, { status: 204 })
    },
  })
  const user = userEvent.setup()
  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  await user.click(await screen.findByRole('button', { name: 'More actions for HD Bloat' }))
  await user.click(await screen.findByRole('menuitem', { name: label('formats.remove') }))
  await user.click(await screen.findByRole('button', { name: label('formats.remove.confirm') }))

  await waitFor(() => expect(screen.queryByTestId('format-hd-bloat')).not.toBeInTheDocument())
  await waitFor(() => {
    expect(document.activeElement).not.toBe(document.body)
    expect(screen.getByTestId('format-remux')).toContainElement(
      document.activeElement as HTMLElement,
    )
  })
})

test('a format covering all known kinds omits the only-restriction badge', async () => {
  const allVideo = { ...hdBloat, key: 'all-video', media_kinds: ['movie', 'tv'], name: 'All Video' }
  const moviesOnly = { ...movieLq, key: 'movies-only', media_kinds: ['movie'], name: 'Movies Only' }
  stubHost({
    '/api/v1/custom-formats': json([allVideo, moviesOnly]),
    '/api/v1/media-kinds': bothKinds,
    '/api/v1/quality-profiles': json(profiles),
  })

  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  const allVideoRow = await screen.findByTestId('format-all-video')
  const moviesOnlyRow = await screen.findByTestId('format-movies-only')

  expect(moviesOnlyRow).toHaveTextContent(
    label('formats.mediaKinds.only', { kinds: label('mediaKind.movie') }),
  )
  expect(allVideoRow).not.toHaveTextContent(
    label('formats.mediaKinds.only', {
      kinds: source.formatList([label('mediaKind.movie'), label('mediaKind.tv')]),
    }),
  )
})

test('formats hide the only-restriction badge while media-kinds is pending or fails', async () => {
  const allVideo = { ...hdBloat, key: 'all-video', media_kinds: ['movie', 'tv'], name: 'All Video' }
  const onlyText = label('formats.mediaKinds.only', {
    kinds: source.formatList([label('mediaKind.movie'), label('mediaKind.tv')]),
  })

  stubHost({
    '/api/v1/custom-formats': json([allVideo]),
    '/api/v1/media-kinds': () => new Promise<Response>(() => {}),
    '/api/v1/quality-profiles': json(profiles),
  })

  // Which formats are hidden is not known yet, so the list waits.
  const pendingRender = renderApp(<FormatsPage />, { initialPath: '/settings/formats' })
  expect(await screen.findByRole('heading', { name: label('formats.title') })).toBeInTheDocument()
  expect(screen.queryByTestId('format-all-video')).not.toBeInTheDocument()
  pendingRender.unmount()

  stubHost({
    '/api/v1/custom-formats': json([allVideo]),
    '/api/v1/media-kinds': () => Promise.reject(new Error('network down')),
    '/api/v1/quality-profiles': json(profiles),
  })

  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })
  const failedRow = await screen.findByTestId('format-all-video')
  expect(failedRow).not.toHaveTextContent(onlyText)
})

test('formats do not badge video-domain formats', async () => {
  const allVideo = { ...hdBloat, key: 'all-video', media_kinds: ['movie', 'tv'], name: 'All Video' }
  const moviesOnly = { ...movieLq, key: 'movies-only', media_kinds: ['movie'], name: 'Movies Only' }
  const audiobooksOnly = {
    ...movieLq,
    id: 9,
    key: 'audiobooks-only',
    media_kinds: ['audiobook'],
    name: 'Unabridged',
  }
  const hostKinds = json([
    {
      id: 'audiobook',
      presentation_kind: 'audiobook',
      quality_domain: 'audiobook',
      acquisition_enabled: false,
      cover_aspect: 'square',
      default_library_views: {
        list_facts: ['author', 'narrator', 'runtime', 'files', 'missing'],
        poster_facts: ['author', 'narrator', 'runtime'],
        table_columns: ['author', 'narrator', 'runtime', 'year', 'files', 'monitored'],
      },
      enabled: true,
      optional: true,
    },
    {
      id: 'movie',
      presentation_kind: 'movie',
      quality_domain: 'video',
      acquisition_enabled: true,
      cover_aspect: 'poster',
      default_library_views: defaultLibraryViews,
      enabled: true,
      optional: false,
    },
    {
      id: 'tv',
      presentation_kind: 'series',
      quality_domain: 'video',
      acquisition_enabled: true,
      cover_aspect: 'poster',
      default_library_views: defaultLibraryViews,
      enabled: true,
      optional: false,
    },
  ])
  const { requests } = stubHost({
    '/api/v1/custom-formats': (request) =>
      request.method === 'POST'
        ? Response.json({ ...allVideo, id: 10, key: 'video-default', name: 'Video Default' })
        : Response.json([allVideo, moviesOnly, audiobooksOnly]),
    '/api/v1/custom-formats/translate': json({ formats: [dolbyVisionTranslated] }),
    '/api/v1/media-kinds': hostKinds,
    '/api/v1/quality-profiles': json(profiles),
  })
  const user = userEvent.setup()

  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  const allVideoRow = await screen.findByTestId('format-all-video')
  const moviesOnlyRow = screen.getByTestId('format-movies-only')
  const audiobooksOnlyRow = screen.getByTestId('format-audiobooks-only')

  expect(allVideoRow).not.toHaveTextContent(
    label('formats.mediaKinds.only', {
      kinds: source.formatList([label('mediaKind.movie'), label('mediaKind.tv')]),
    }),
  )
  expect(moviesOnlyRow).toHaveTextContent(
    label('formats.mediaKinds.only', { kinds: label('mediaKind.movie') }),
  )
  expect(audiobooksOnlyRow).toHaveTextContent(
    label('formats.mediaKinds.only', { kinds: 'Audiobooks' }),
  )

  await user.click(screen.getByRole('button', { name: label('formats.create') }))
  await user.type(screen.getByLabelText(label('formats.name'), { exact: false }), 'Video Default')
  expect(screen.getByRole('checkbox', { name: label('mediaKind.movie') })).toBeChecked()
  expect(screen.getByRole('checkbox', { name: label('mediaKind.tv') })).toBeChecked()
  expect(screen.getByRole('checkbox', { name: 'Audiobooks' })).not.toBeChecked()
  await user.click(screen.getByRole('button', { name: label('formats.save') }))

  expect(
    await screen.findByText(label('formats.saved', { name: 'Video Default' })),
  ).toBeInTheDocument()
  expect(await sent(requests, 'POST', '/api/v1/custom-formats')).toMatchObject({
    media_kinds: ['movie', 'tv'],
    name: 'Video Default',
  })

  pasteDocument([dolbyVision])
  await user.click(screen.getByRole('button', { name: label('formats.import.submit') }))
  await screen.findByTestId('format-import-report')
  expect(await sent(requests, 'POST', '/api/v1/custom-formats/translate')).toMatchObject({
    media_kinds: ['movie', 'tv'],
  })
})

test('renders flat list when only one quality domain is enabled (audiobooks off)', async () => {
  stubHost({
    '/api/v1/custom-formats': json([hdBloat, remux]),
    '/api/v1/media-kinds': json(mediaKindsWithoutAudiobooks),
    '/api/v1/quality-profiles': json(profiles),
  })

  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  expect((await screen.findByTestId('formats-list')).children).toHaveLength(2)
  expect(screen.getByRole('heading', { name: label('formats.title') })).toBeInTheDocument()
  expect(screen.queryByRole('heading', { name: 'Video formats' })).not.toBeInTheDocument()
  expect(screen.queryByRole('heading', { name: 'Audio formats' })).not.toBeInTheDocument()
  expect(screen.queryByRole('heading', { name: 'Shared formats' })).not.toBeInTheDocument()
})

test('groups custom formats into Video formats, Audio formats, and Shared formats when audiobooks is enabled', async () => {
  const videoFormat = {
    ...hdBloat,
    id: 1,
    key: 'video-only',
    media_kinds: ['movie', 'tv'],
    name: 'HDR10',
  }
  const audioFormat = {
    ...movieLq,
    id: 2,
    key: 'audio-only',
    media_kinds: ['audiobook'],
    name: 'Unabridged',
  }
  const bothFormat = {
    ...movieLq,
    id: 3,
    key: 'both-domains',
    media_kinds: ['movie', 'audiobook'],
    name: 'Preferred Group',
  }
  const globalFormat = {
    ...movieLq,
    id: 4,
    key: 'global-format',
    media_kinds: [],
    name: 'Global Rule',
  }

  stubHost({
    '/api/v1/custom-formats': json([videoFormat, audioFormat, bothFormat, globalFormat]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-profiles': json(profiles),
  })

  const { container } = renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  const videoPanel = await screen.findByRole('region', { name: 'Video formats' })
  const audioPanel = screen.getByRole('region', { name: 'Audio formats' })
  const sharedPanel = screen.getByRole('region', { name: 'Shared formats' })

  expect(within(videoPanel).getByTestId('format-video-only')).toBeInTheDocument()
  expect(within(videoPanel).queryByTestId('format-audio-only')).not.toBeInTheDocument()
  expect(within(videoPanel).queryByTestId('format-both-domains')).not.toBeInTheDocument()

  expect(within(audioPanel).getByTestId('format-audio-only')).toBeInTheDocument()
  expect(within(audioPanel).queryByTestId('format-video-only')).not.toBeInTheDocument()

  expect(within(sharedPanel).getByTestId('format-both-domains')).toBeInTheDocument()
  const globalFormatRow = within(sharedPanel).getByTestId('format-global-format')
  expect(globalFormatRow).toBeInTheDocument()
  expect(globalFormatRow).not.toHaveTextContent(
    label('formats.mediaKinds.only', { kinds: '' }).trim(),
  )
  expect(within(sharedPanel).queryByTestId('format-video-only')).not.toBeInTheDocument()
  expect(within(sharedPanel).queryByTestId('format-audio-only')).not.toBeInTheDocument()

  await expectNoAccessibilityViolations(container)
})

test('omits Shared formats panel when no format spans both domains', async () => {
  const videoFormat = {
    ...hdBloat,
    id: 1,
    key: 'video-only',
    media_kinds: ['movie', 'tv'],
    name: 'HDR10',
  }
  const audioFormat = {
    ...movieLq,
    id: 2,
    key: 'audio-only',
    media_kinds: ['audiobook'],
    name: 'Unabridged',
  }

  stubHost({
    '/api/v1/custom-formats': json([videoFormat, audioFormat]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/quality-profiles': json(profiles),
  })

  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  const videoPanel = await screen.findByRole('region', { name: 'Video formats' })
  const audioPanel = screen.getByRole('region', { name: 'Audio formats' })

  expect(within(videoPanel).getByTestId('format-video-only')).toBeInTheDocument()
  expect(within(audioPanel).getByTestId('format-audio-only')).toBeInTheDocument()
  expect(screen.queryByRole('region', { name: 'Shared formats' })).not.toBeInTheDocument()
})

test('preserves disabled audiobook scope member when editing a shared format while audiobooks is switched off', async () => {
  const sharedFormat = {
    ...hdBloat,
    id: 1,
    key: 'shared-format',
    media_kinds: ['movie', 'tv', 'audiobook'],
    name: 'Shared Rule',
  }
  const { requests } = stubHost({
    '/api/v1/custom-formats': json([sharedFormat]),
    '/api/v1/custom-formats/shared-format': json({
      ...sharedFormat,
      media_kinds: ['movie', 'audiobook'],
      name: 'Shared Rule v2',
    }),
    '/api/v1/media-kinds': json(mediaKindsWithoutAudiobooks),
    '/api/v1/quality-profiles': json(profiles),
  })
  const user = userEvent.setup()

  renderApp(<FormatsPage />, { initialPath: '/settings/formats' })

  expect(await screen.findByTestId('format-shared-format')).toBeInTheDocument()
  expect(screen.queryByRole('region', { name: 'Shared formats' })).not.toBeInTheDocument()

  await user.click(
    screen.getByRole('button', { name: label('formats.edit.label', { name: 'Shared Rule' }) }),
  )
  const fields = within(await screen.findByTestId('format-media-kinds'))
  expect(fields.queryByRole('checkbox', { name: 'Audiobooks' })).not.toBeInTheDocument()
  const name = screen.getByLabelText(label('formats.name'), { exact: false })
  await user.clear(name)
  await user.type(name, 'Shared Rule v2')
  await user.click(fields.getByRole('checkbox', { name: label('mediaKind.tv') }))
  await user.click(screen.getByRole('button', { name: label('formats.save') }))

  expect(
    await screen.findByText(label('formats.saved', { name: 'Shared Rule v2' })),
  ).toBeInTheDocument()
  expect(await sent(requests, 'PUT', '/api/v1/custom-formats/shared-format')).toMatchObject({
    key: 'shared-format',
    media_kinds: ['movie', 'audiobook'],
    name: 'Shared Rule v2',
  })
})
