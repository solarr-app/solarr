import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { expectNoAccessibilityViolations } from '../test/axe'
import { mediaKinds } from '../test/media-kinds'
import { renderApp } from '../test/render'
import { ImportPage } from './import-page'

/** Scan, review, correct and import existing files (ADR-0047). */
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

afterEach(() => {
  vi.unstubAllGlobals()
})

const FOLDER = '/downloads/incoming'

function candidate(target: string, title: string, year: number | null, keys: string[]) {
  const [owner = '', key = ''] = target.split('/', 2)
  return {
    group:
      owner === 'movie'
        ? null
        : { key: 'season-1', kind: 'season', label: 'Season 1', number: 1, order: 1 },
    item_keys: keys,
    item_labels: keys.map((value) => (value === 'default' ? title : value.toUpperCase())),
    item_summary: keys
      .filter((value) => value !== 'default')
      .map((value) => value.toUpperCase())
      .join(', '),
    key,
    kind: owner === 'movie' ? 'movie' : 'series',
    owner,
    target,
    title,
    year,
  }
}

function preview(path: string, target: string, keys: string[], destination: string) {
  return {
    destination,
    destinations: [] as string[],
    item_keys: keys,
    path,
    quality: 'bluray-1080p',
    reason: '',
    status: 'ready',
    target,
  }
}

const heatPath = 'Heat.1995.1080p.BluRay.mkv'
const heatDestination = '/media/movies/Heat (1995)/Heat (1995).mkv'
const episodePath = 'Show.S01/Show.S01E01.mkv'
const episodeDestination = '/media/tv/Show/Season 01/Show - S01E01.mkv'

const scan = {
  files: [
    {
      candidates: [candidate('movie/heat', 'Heat', 1995, ['default'])],
      match: 'matched',
      parts: [],
      reason: '',
      path: heatPath,
      proposal: preview(heatPath, 'movie/heat', ['default'], heatDestination),
      reading: null,
      size: 1_000,
    },
    {
      candidates: [candidate('tv/show', 'Show', null, ['s01e01'])],
      match: 'matched',
      parts: [],
      reason: '',
      path: episodePath,
      proposal: preview(episodePath, 'tv/show', ['s01e01'], episodeDestination),
      reading: null,
      size: 2_000,
    },
    {
      candidates: [
        candidate('movie/heat', 'Heat', 1995, ['default']),
        candidate('movie/heat-1986', 'Heat', 1986, ['default']),
      ],
      match: 'ambiguous',
      parts: [],
      reason: '',
      path: 'Heat.mkv',
      proposal: null,
      reading: null,
      size: 3_000,
    },
    {
      candidates: [],
      match: 'unmatched',
      parts: [],
      reason: '',
      path: 'holiday.mp4',
      proposal: null,
      reading: null,
      size: 4_000,
    },
  ],
  folder: FOLDER,
  truncated: false,
}

function movieDetail(key: string, title: string, year: number) {
  return {
    aired: null,
    assigned_profile: null,
    release: null,
    details: { added: null, monitored: true, path: null },
    effective_profile: 'any',
    future_items: null,
    file_count: 0,
    item_count: 1,
    items: [
      {
        acquisition: null,
        dated: null,
        file: null,
        group: null,
        key: 'default',
        label: title,
        monitored: true,
        ordering: [0],
        wanted_reason: 'no file is present',
      },
    ],
    key,
    kind: 'movie',
    metadata: null,
    missing_count: 1,
    monitored: true,
    owner: 'movie',
    poster: false,
    target: `movie/${key}`,
    title,
    year,
  }
}

async function scanFolder(user: ReturnType<typeof userEvent.setup>): Promise<void> {
  await user.type(await screen.findByLabelText('Folder to scan'), FOLDER)
  await user.click(screen.getByRole('button', { name: 'Scan folder' }))
  await screen.findByRole('heading', { name: 'Review files' })
}

function row(path: string): HTMLElement {
  return screen.getByRole('row', { name: (name) => name.includes(`Import ${path}`) })
}

/** A file's path, destination and match editor are a fold away. */
async function details(user: ReturnType<typeof userEvent.setup>, path: string): Promise<void> {
  await user.click(screen.getByRole('button', { name: `Details and match for ${path}` }))
}

async function unfold(user: ReturnType<typeof userEvent.setup>, group: RegExp): Promise<void> {
  await user.click(screen.getByRole('button', { name: group }))
}

test('a scan proposes matches, previews destinations and imports only the chosen files', async () => {
  const { requests } = stubHost({
    '/api/v1/manual-import': (request) =>
      request.method === 'GET'
        ? Response.json(scan)
        : Response.json({
            already_imported: 0,
            failed: 1,
            imported: 1,
            results: [
              {
                destination: heatDestination,
                item_keys: ['default'],
                message: 'imported',
                path: heatPath,
                status: 'imported',
                target: 'movie/heat',
              },
              {
                destination: episodeDestination,
                item_keys: ['s01e01'],
                message: `a different file already exists at ${episodeDestination}; refusing to overwrite it`,
                path: episodePath,
                status: 'failed',
                target: 'tv/show',
              },
            ],
          }),
  })
  const user = userEvent.setup()
  const { container } = renderApp(<ImportPage />, { initialPath: '/import' })

  expect(await screen.findByText('Choose a folder to review')).toBeInTheDocument()
  await scanFolder(user)
  const [scanned] = sent(requests, 'GET', '/api/v1/manual-import')
  expect(new URL(scanned?.url ?? '').searchParams.get('folder')).toBe(FOLDER)

  // What needs a person is first and open; what is ready is one line per
  // title and season, with the folder it goes to.
  expect(
    screen
      .getAllByRole('region', { name: /attention|Ready|Already/ })
      .map((region) => region.getAttribute('aria-label')),
  ).toEqual(['Needs attention', 'Ready to import'])
  const ready = within(screen.getByRole('region', { name: 'Ready to import' }))
  expect(ready.getByText('/media/tv/Show/Season 01')).toBeInTheDocument()
  expect(ready.queryByRole('row')).toBeNull()
  await unfold(user, /^Movies/)
  await unfold(user, /^Show — Season 1/)

  // Matched files are proposed and preselected; the others wait for a person.
  expect(within(row(heatPath)).getByText('Heat (1995)')).toBeInTheDocument()
  expect(within(row(episodePath)).getByText('S01E01')).toBeInTheDocument()
  await details(user, heatPath)
  expect(screen.getByText(heatDestination)).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: `Import ${heatPath}` })).toBeChecked()
  expect(screen.getByRole('checkbox', { name: `Import ${episodePath}` })).toBeChecked()
  expect(
    within(row('Heat.mkv')).getByText('More than one title matches. Choose one.'),
  ).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: 'Import Heat.mkv' })).toBeDisabled()
  expect(within(row('holiday.mp4')).getByText('No match')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)

  await user.click(screen.getByRole('button', { name: 'Import 2 files' }))
  expect(
    await screen.findByText('Imported 1 file, already imported 0, failed 1.'),
  ).toBeInTheDocument()
  const [posted] = sent(requests, 'POST', '/api/v1/manual-import')
  expect(await posted?.json()).toEqual({
    files: [
      { item_keys: ['default'], path: heatPath, target: 'movie/heat' },
      { item_keys: ['s01e01'], path: episodePath, target: 'tv/show' },
    ],
    folder: FOLDER,
  })

  // Each file reports its own outcome; a failure stays selected for a retry.
  expect(within(row(heatPath)).getByText('Imported')).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: `Import ${heatPath}` })).toBeDisabled()
  expect(within(row(episodePath)).getByText('Failed')).toBeInTheDocument()
  expect(within(row(episodePath)).getByText(/refusing to overwrite it/)).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: `Import ${episodePath}` })).toBeChecked()
  expect(screen.getByRole('button', { name: 'Import 1 file' })).toBeEnabled()
})

test('a proposal over a live download carries the host warning beside its destination', async () => {
  const warning =
    'a download for these items is still in progress; when it completes it replaces this file only if it is an upgrade'
  const [first] = scan.files
  stubHost({
    '/api/v1/manual-import': json({
      ...scan,
      files: [
        {
          ...first,
          proposal: { ...preview(heatPath, 'movie/heat', ['default'], heatDestination), warning },
        },
      ],
    }),
  })
  const user = userEvent.setup()
  const { container } = renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)

  // The only group there is stands open.
  expect(within(row(heatPath)).getByText(warning)).toBeInTheDocument()
  // The selection is unchanged: a warning informs, it does not block.
  expect(screen.getByRole('checkbox', { name: `Import ${heatPath}` })).toBeChecked()
  await expectNoAccessibilityViolations(container)
})

test('an ambiguous file is corrected by keyboard, previewed by the host, then selectable', async () => {
  const { requests } = stubHost({
    '/api/v1/library/movie/heat-1986': json(movieDetail('heat-1986', 'Heat', 1986)),
    '/api/v1/manual-import': json(scan),
    '/api/v1/manual-import/preview': json([
      preview(
        'Heat.mkv',
        'movie/heat-1986',
        ['default'],
        '/media/movies/Heat (1986)/Heat (1986).mkv',
      ),
    ]),
  })
  const user = userEvent.setup()
  renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)

  screen.getByRole('button', { name: 'Details and match for Heat.mkv' }).focus()
  await user.keyboard('{Enter}')
  const choice = screen.getByRole('button', { name: 'Use Heat (1986)' })
  choice.focus()
  await user.keyboard('{Enter}')
  expect(await screen.findByRole('checkbox', { name: 'Heat' })).toBeChecked()
  screen.getByRole('button', { name: 'Use this match' }).focus()
  await user.keyboard('{Enter}')

  expect(await screen.findByText('/media/movies/Heat (1986)/Heat (1986).mkv')).toBeInTheDocument()
  const [asked] = sent(requests, 'POST', '/api/v1/manual-import/preview')
  expect(await asked?.json()).toEqual({
    files: [{ item_keys: ['default'], path: 'Heat.mkv', target: 'movie/heat-1986' }],
    folder: FOLDER,
  })
  expect(screen.getByRole('checkbox', { name: 'Import Heat.mkv' })).toBeChecked()
  expect(sent(requests, 'POST', '/api/v1/manual-import')).toHaveLength(0)

  // It is listed first, but takes no title from a file the scan lists before it.
  await user.click(screen.getByRole('button', { name: 'Import 3 files' }))
  const [posted] = sent(requests, 'POST', '/api/v1/manual-import')
  const body: { files: { path: string }[] } = await posted?.json()
  expect(body.files.map((file) => file.path)).toEqual([heatPath, episodePath, 'Heat.mkv'])
})

test('a correction the host refuses says why and leaves the file unselected', async () => {
  stubHost({
    '/api/v1/library': json({
      items: [
        {
          file_count: 0,
          item_count: 1,
          key: 'alien',
          kind: 'movie',
          missing_count: 1,
          monitored: true,
          owner: 'movie',
          poster: false,
          target: 'movie/alien',
          title: 'Alien',
          year: 1979,
        },
      ],
      page: 1,
      page_size: 20,
      pages: 1,
      total: 1,
    }),
    '/api/v1/library/movie/alien': json(movieDetail('alien', 'Alien', 1979)),
    '/api/v1/manual-import': json(scan),
    '/api/v1/manual-import/preview': json([
      {
        destination: null,
        item_keys: ['default'],
        path: 'holiday.mp4',
        quality: null,
        reason: 'default already has a file at /media/movies/Alien (1979)/Alien (1979).mkv',
        status: 'blocked',
        target: 'movie/alien',
      },
    ]),
  })
  const user = userEvent.setup()
  renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)

  await details(user, 'holiday.mp4')
  await user.type(screen.getByLabelText('Find a library title'), 'Alien')
  await user.click(await screen.findByRole('option', { name: /Alien \(1979\)/ }))
  await user.click(await screen.findByRole('checkbox', { name: 'Alien' }))
  await user.click(screen.getByRole('button', { name: 'Use this match' }))

  expect(
    await screen.findByText(
      'This match cannot be imported: default already has a file at /media/movies/Alien (1979)/Alien (1979).mkv',
    ),
  ).toBeInTheDocument()
  expect(within(row('holiday.mp4')).getByText(/^default already has a file at/)).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: 'Import holiday.mp4' })).toBeDisabled()
})

test('a film matched by hand is no longer called unmatched, and its match can be cleared', async () => {
  stubHost({
    '/api/v1/library': json({
      ...libraryDune,
      items: [{ ...libraryDune.items[0], kind: 'movie', owner: 'movie', target: 'movie/dune' }],
    }),
    '/api/v1/library/movie/dune': json(movieDetail('dune', 'Dune', 1965)),
    '/api/v1/manual-import': json({ ...scan, files: [scan.files[3]] }),
    '/api/v1/manual-import/preview': json([
      preview('holiday.mp4', 'movie/dune', ['default'], '/media/movies/Dune (1965)/Dune.mkv'),
    ]),
  })
  const user = userEvent.setup()
  renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)
  expect(screen.getByRole('checkbox', { name: 'No files ready to import' })).toBeDisabled()
  expect(screen.getByText(/Nothing in the library matches/)).toBeInTheDocument()

  await details(user, 'holiday.mp4')
  await chooseDune(user)
  expect(await screen.findByRole('button', { name: 'Import 1 file' })).toBeEnabled()
  expect(screen.queryByText(/Nothing in the library matches/)).not.toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Clear match' }))
  expect(screen.getByRole('checkbox', { name: 'Import holiday.mp4' })).toBeDisabled()
  expect(screen.getByText(/Nothing in the library matches/)).toBeInTheDocument()
  expect(screen.getByLabelText('Find a library title')).toBeInTheDocument()
})

test('an empty folder and an unreadable folder each say what happened', async () => {
  let answer: Response = Response.json({ files: [], folder: FOLDER, truncated: true })
  stubHost({ '/api/v1/manual-import': () => answer })
  const user = userEvent.setup()
  renderApp(<ImportPage />, { initialPath: '/import' })

  await user.type(await screen.findByLabelText('Folder to scan'), FOLDER)
  await user.click(screen.getByRole('button', { name: 'Scan folder' }))
  expect(await screen.findByText('No media files found')).toBeInTheDocument()
  expect(screen.getByText(/Only part of this folder was scanned/)).toBeInTheDocument()

  answer = Response.json({ detail: 'folder cannot be read' }, { status: 403 })
  await user.click(screen.getByRole('button', { name: 'Scan folder' }))
  expect(await screen.findByText('folder cannot be read')).toBeInTheDocument()
})

test('a title nobody has is added from its files, which then match, and nothing settled is lost', async () => {
  const unheld = ['01', '02'].map((number) => ({
    candidates: [],
    match: 'unmatched',
    parts: [],
    reason: '',
    path: `Severance.S01E${number}.mkv`,
    proposal: null,
    reading: { title: 'Severance', year: null },
    size: 5_000,
  }))
  let isHeld = false
  let isAway = false
  const { requests } = stubHost({
    '/api/v1/manual-import': () => {
      if (isAway) {
        isAway = false
        return Response.json({ detail: 'folder cannot be read' }, { status: 403 })
      }
      return Response.json({
        ...scan,
        files: [
          ...scan.files,
          ...unheld.map((file) =>
            isHeld
              ? {
                  ...file,
                  candidates: [candidate('tv/severance', 'Severance', 2022, ['s01e01'])],
                  match: 'matched',
                  parts: [],
                  reason: '',
                  proposal: preview(
                    file.path,
                    'tv/severance',
                    ['s01e01'],
                    `/media/tv/${file.path}`,
                  ),
                  reading: null,
                }
              : file,
          ),
        ],
      })
    },
    '/api/v1/metadata/search': json({
      candidates: [
        {
          held: null,
          id: '371980',
          kind: 'series',
          namespace: 'tvdb',
          abridged: null,
          authors: [],
          narrators: [],
          original_title: '',
          overview: '',
          poster: false,
          title: 'Severance',
          year: 2022,
        },
      ],
      term: 'Severance',
      unavailable: [],
    }),
    '/api/v1/quality-profiles': json([
      {
        cutoff: null,
        cutoff_format_score: 0,
        domain: 'video',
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
    ]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/root-folders': json([{ id: 1, name: 'Library', path: '/library' }]),
    '/api/v1/library': () => {
      isHeld = true
      isAway = true
      return Response.json(
        { created: true, key: 'severance', kind: 'series', owner: 'tv', target: 'tv/severance' },
        { status: 201 },
      )
    },
  })
  const user = userEvent.setup()
  renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)
  await unfold(user, /^Movies/)
  await user.click(screen.getByRole('checkbox', { name: `Import ${heatPath}` }))

  // Both files are one group, so the title is added once, with its name filled in.
  await user.click(screen.getByRole('button', { name: 'Add this title: Severance' }))
  const dialog = within(await screen.findByRole('dialog'))
  expect(dialog.getByLabelText('Title')).toHaveValue('Severance')
  await user.click(await dialog.findByRole('button', { name: /^Add Severance/ }))
  // Its files are about to be imported, so nothing offers to search for them.
  const submit = await screen.findByRole('button', { name: 'Add to library' })
  expect(screen.queryByRole('checkbox', { name: /Search/ })).toBeNull()
  await user.click(submit)

  expect(await screen.findByText('Severance (2022) was added.')).toBeInTheDocument()
  // The folder could not be read again: the review stays, and so does the way on.
  await user.click(await screen.findByRole('button', { name: 'Try again' }))
  const ready = within(screen.getByRole('region', { name: 'Ready to import' }))
  expect(
    await ready.findByRole('button', { name: /^Severance \(2022\) — Season 1/ }),
  ).toBeInTheDocument()
  expect(sent(requests, 'GET', '/api/v1/manual-import')).toHaveLength(3)
  // Still unchecked: reading the folder again kept what was decided.
  expect(screen.getByRole('checkbox', { name: `Import ${heatPath}` })).not.toBeChecked()
  expect(document.body).not.toHaveFocus()
})

const BOOK = 'audiobook/dune'
const UNSURE = 'not told apart by their names; choose what they are'

function book() {
  return {
    ...candidate(BOOK, 'Dune', 1965, ['default']),
    group: null,
    item_summary: '',
    kind: 'audiobook',
  }
}

function bookDetail() {
  return {
    ...movieDetail('dune', 'Dune', 1965),
    kind: 'audiobook',
    owner: 'audiobook',
    target: BOOK,
  }
}

/** A scan row standing for several files, in the order the host listed them. */
function unit(paths: readonly string[], over: Readonly<Record<string, unknown>> = {}) {
  return {
    candidates: [] as unknown[],
    match: 'unmatched',
    parts: paths.map((path, index) => ({ path, position: index + 1, size: 1_000_000 })),
    path: paths[0] ?? '',
    proposal: null as unknown,
    reading: null as unknown,
    reason: '',
    size: paths.length * 1_000_000,
    ...over,
  }
}

function loose(path: string, over: Readonly<Record<string, unknown>> = {}) {
  return { ...unit([path]), parts: [], reason: UNSURE, ...over }
}

const chapters = Array.from(
  { length: 40 },
  (_, index) => `Dune/${String(index + 1).padStart(2, '0')} - Dune.mp3`,
)
const shelved = chapters.map((path) => `/library/Frank Herbert/${path}`)

const libraryDune = {
  items: [
    {
      file_count: 0,
      item_count: 1,
      key: 'dune',
      kind: 'audiobook',
      missing_count: 1,
      monitored: true,
      owner: 'audiobook',
      poster: false,
      target: BOOK,
      title: 'Dune',
      year: 1965,
    },
  ],
  page: 1,
  page_size: 20,
  pages: 1,
  total: 1,
}

function outcome(
  path: string,
  destinations: readonly string[],
  over: { message?: string; status?: string } = {},
) {
  const failed = over.status === 'failed' ? 1 : 0
  return {
    already_imported: 0,
    failed,
    imported: 1 - failed,
    results: [
      {
        destination: destinations[0],
        destinations,
        item_keys: ['default'],
        message: 'imported',
        path,
        status: 'imported',
        target: BOOK,
        ...over,
      },
    ],
  }
}

async function chooseDune(user: ReturnType<typeof userEvent.setup>): Promise<void> {
  await user.type(screen.getByLabelText('Find a library title'), 'Dune')
  await user.click(await screen.findByRole('option', { name: /Dune \(1965\)/ }))
  await user.click(await screen.findByRole('checkbox', { name: 'Dune' }))
  await user.click(screen.getByRole('button', { name: 'Use this match' }))
}

test('a book of many files is one row that lists them and is imported with every path', async () => {
  const first = chapters[0] ?? ''
  const { requests } = stubHost({
    '/api/v1/manual-import': (request) =>
      request.method === 'GET'
        ? Response.json({
            folder: FOLDER,
            truncated: false,
            files: [
              unit(chapters, {
                candidates: [book()],
                match: 'matched',
                proposal: {
                  ...preview(first, BOOK, ['default'], shelved[0] ?? ''),
                  destinations: shelved,
                },
              }),
            ],
          })
        : Response.json(
            outcome(first, shelved, {
              message: 'the import is unfinished; repeat it',
              status: 'failed',
            }),
          ),
  })
  const user = userEvent.setup()
  const { container } = renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)

  expect(within(row(first)).getByText('40 files')).toBeInTheDocument()
  expect(within(row(first)).getByText('Dune')).toBeInTheDocument()
  expect(within(row(first)).getByText('38.1MB')).toBeInTheDocument()
  // The list of files is asked for, and a long one is not drawn all at once.
  expect(screen.queryByText('40 - Dune.mp3')).not.toBeInTheDocument()
  await details(user, first)
  const listed = within(screen.getByRole('list', { name: `Files of ${first}` }))
  expect(listed.getAllByRole('listitem')[1]).toHaveTextContent('02 - Dune.mp3')
  expect(listed.getAllByRole('listitem')).toHaveLength(40)
  // Said on the group's line and in the detail.
  expect(screen.getAllByText('/library/Frank Herbert/Dune')).toHaveLength(2)
  expect(screen.getByText('01 - Dune.mp3 to 40 - Dune.mp3')).toBeInTheDocument()
  expect(screen.queryByText(shelved[1] ?? '')).not.toBeInTheDocument()
  // A book the host proposed is not taken apart.
  expect(screen.queryByRole('button', { name: 'Separate these files' })).not.toBeInTheDocument()
  await expectNoAccessibilityViolations(container)

  await user.click(screen.getByRole('button', { name: 'Import 40 files' }))
  expect(await screen.findByText('the import is unfinished; repeat it')).toBeInTheDocument()
  expect(screen.getByText('Imported 0 files, already imported 0, failed 40.')).toBeInTheDocument()
  const [posted] = sent(requests, 'POST', '/api/v1/manual-import')
  expect(await posted?.json()).toEqual({
    files: [{ item_keys: ['default'], path: first, paths: chapters, target: BOOK }],
    folder: FOLDER,
  })
})

test('a unit the host is unsure of says why and is matched with all its files', async () => {
  const paths = ['Dune/01 - The Desert.mp3', 'Dune/02 - The Spice.mp3']
  const { requests } = stubHost({
    '/api/v1/library/audiobook/dune': json(bookDetail()),
    '/api/v1/manual-import': json({
      folder: FOLDER,
      truncated: false,
      files: [unit(paths, { candidates: [book()], match: 'ambiguous', reason: UNSURE })],
    }),
    '/api/v1/manual-import/preview': json([
      preview(paths[0] ?? '', BOOK, ['default'], '/library/Dune/01.mp3'),
    ]),
  })
  const user = userEvent.setup()
  renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)

  const first = paths[0] ?? ''
  expect(within(row(first)).getByText(UNSURE)).toBeInTheDocument()
  expect(screen.queryByText('More than one title matches. Choose one.')).not.toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: `Import ${first}` })).toBeDisabled()
  await details(user, first)
  await user.click(screen.getByRole('button', { name: 'Use Dune (1965)' }))
  expect(await screen.findByRole('checkbox', { name: 'Dune' })).toBeChecked()
  await user.click(screen.getByRole('button', { name: 'Use this match' }))

  expect(await screen.findByRole('button', { name: 'Import 2 files' })).toBeEnabled()
  const [asked] = sent(requests, 'POST', '/api/v1/manual-import/preview')
  expect(await asked?.json()).toEqual({
    files: [{ item_keys: ['default'], path: first, paths, target: BOOK }],
    folder: FOLDER,
  })
})

test('two recordings of one book are told apart by their folders in the title search', async () => {
  const recording = (key: string, narrator: string) => ({
    ...libraryDune.items[0],
    details: {
      added: null,
      monitored: true,
      path: `/library/Frank Herbert/Dune {${narrator}}`,
      root_folder: '/library',
    },
    key,
    target: `audiobook/${key}`,
  })
  stubHost({
    '/api/v1/library': json({
      ...libraryDune,
      items: [recording('a', 'Scott Brick'), recording('b', 'Full Cast')],
      total: 2,
    }),
    '/api/v1/manual-import': json({
      folder: FOLDER,
      truncated: false,
      files: [unit(['Dune/01.mp3', 'Dune/02.mp3'], { reason: UNSURE })],
    }),
  })
  const user = userEvent.setup()
  renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)
  await details(user, 'Dune/01.mp3')
  await user.type(screen.getByLabelText('Find a library title'), 'Dune')

  await screen.findAllByRole('option', { name: /Dune \(1965\)/ })
  const options = screen.getAllByRole('option')
  expect(options.map((option) => option.textContent)).toEqual([
    'Dune (1965)Dune {Scott Brick}',
    'Dune (1965)Dune {Full Cast}',
  ])
})

test('loose files are ticked and matched together, in the natural order of their names', async () => {
  // As the host lists them: by path, where 10 comes before 2.
  const listed = ['Dune/Part 1.mp3', 'Dune/Part 10.mp3', 'Dune/Part 2.mp3']
  const ordered = ['Dune/Part 1.mp3', 'Dune/Part 2.mp3', 'Dune/Part 10.mp3']
  const lead = ordered[0] ?? ''
  const destinations = [1, 2, 3].map((number) => `/library/Dune/Dune - ${number}.mp3`)
  const { requests } = stubHost({
    '/api/v1/library': json(libraryDune),
    '/api/v1/library/audiobook/dune': json(bookDetail()),
    '/api/v1/manual-import': (request) =>
      request.method === 'GET'
        ? Response.json({
            folder: FOLDER,
            truncated: false,
            files: listed.map((path, index) =>
              // Each file name reads as a title of its own.
              loose(path, { reading: { title: `Part ${index}`, year: null } }),
            ),
          })
        : Response.json(outcome(lead, destinations)),
    '/api/v1/manual-import/preview': json([
      { ...preview(lead, BOOK, ['default'], destinations[0] ?? ''), destinations },
    ]),
  })
  const user = userEvent.setup()
  const { container } = renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)

  const together = screen.getByRole('button', { name: 'Match selected files together' })
  expect(together).toBeDisabled()
  for (const path of listed) {
    await user.click(screen.getByRole('checkbox', { name: `Group ${path}` }))
  }
  await user.click(screen.getByRole('button', { name: 'Match 3 files together' }))
  const order = within(screen.getByRole('list', { name: 'Files in this order' }))
  expect(order.getAllByRole('listitem').map((item) => item.textContent)).toEqual([
    'Part 1.mp3',
    'Part 2.mp3',
    'Part 10.mp3',
  ])
  await expectNoAccessibilityViolations(container)
  await chooseDune(user)

  // One row now, chosen for import.
  expect(await screen.findByRole('checkbox', { name: `Import ${lead}` })).toBeChecked()
  expect(screen.queryByText(/Nothing in the library matches/)).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /^Add / })).not.toBeInTheDocument()
  expect(screen.getAllByRole('row')).toHaveLength(2)
  expect(within(row(lead)).getByText('3 files')).toBeInTheDocument()
  const [asked] = sent(requests, 'POST', '/api/v1/manual-import/preview')
  const body = {
    files: [{ item_keys: ['default'], path: lead, paths: ordered, target: BOOK }],
    folder: FOLDER,
  }
  expect(await asked?.json()).toEqual(body)

  await user.click(screen.getByRole('button', { name: 'Import 3 files' }))
  expect(await screen.findByText('Imported')).toBeInTheDocument()
  expect(screen.getByText('Imported 3 files, already imported 0, failed 0.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: /^Dune 3 files .* 3 imported$/ })).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: 'No files ready to import' })).toBeDisabled()
  const [posted] = sent(requests, 'POST', '/api/v1/manual-import')
  expect(await posted?.json()).toEqual(body)
})

test('a group made by hand can be taken apart again', async () => {
  const paths = ['Dune/Arrakis.mp3', 'Dune/Prologue.mp3']
  stubHost({
    '/api/v1/library': json(libraryDune),
    '/api/v1/library/audiobook/dune': json(bookDetail()),
    '/api/v1/manual-import': json({
      folder: FOLDER,
      truncated: false,
      files: paths.map((path) => loose(path)),
    }),
    '/api/v1/manual-import/preview': json([
      preview(paths[0] ?? '', BOOK, ['default'], '/library/Dune/1.mp3'),
    ]),
  })
  const user = userEvent.setup()
  renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)
  for (const path of paths) {
    await user.click(screen.getByRole('checkbox', { name: `Group ${path}` }))
  }
  await user.click(screen.getByRole('button', { name: 'Match 2 files together' }))
  await chooseDune(user)

  await details(user, paths[0] ?? '')
  await user.click(screen.getByRole('button', { name: 'Separate these files' }))

  expect(screen.getByRole('checkbox', { name: `Group ${paths[0]}` })).not.toBeChecked()
  expect(screen.getByRole('checkbox', { name: `Group ${paths[1]}` })).not.toBeChecked()
  // The detail stayed open, and offers a match for the file it now is.
  expect(screen.getByLabelText('Find a library title')).toBeInTheDocument()
  expect(screen.getByText(/Nothing in the library matches/)).toBeInTheDocument()
})

test('a book added from its files matches, keeps what was settled and drops the ticks', async () => {
  const paths = ['Dune/01.mp3', 'Dune/02.mp3']
  const others = ['misc/Arrakis.mp3', 'misc/Prologue.mp3']
  let isHeld = false
  const { requests } = stubHost({
    '/api/v1/manual-import': (request) => {
      if (request.method === 'POST') return Response.json(outcome(paths[0] ?? '', []))
      return Response.json({
        folder: FOLDER,
        truncated: false,
        files: [
          scan.files[0],
          unit(paths, {
            reading: { title: 'Dune', year: null },
            ...(isHeld
              ? {
                  candidates: [book()],
                  match: 'matched',
                  proposal: preview(paths[0] ?? '', BOOK, ['default'], '/library/Dune/1.mp3'),
                  reading: null,
                }
              : {}),
          }),
          ...others.map((path) => loose(path)),
          unit(['tape/01.mp3', 'tape/02.mp3'], { reason: UNSURE }),
        ],
      })
    },
    '/api/v1/metadata/search': json({
      candidates: [
        {
          abridged: null,
          authors: ['Frank Herbert'],
          held: null,
          id: 'com:A',
          kind: 'audiobook',
          namespace: 'audible',
          narrators: ['Simon Vance'],
          original_title: '',
          overview: '',
          poster: false,
          title: 'Dune',
          year: 1965,
        },
      ],
      term: 'Dune',
      unavailable: [],
    }),
    '/api/v1/quality-profiles': json([
      {
        cutoff: null,
        cutoff_format_score: 0,
        domain: 'audiobook',
        format_scores: {},
        groups: [['mp3-standard']],
        id: 1,
        key: 'spoken',
        language: null,
        min_format_score: 0,
        min_upgrade_format_score: 1,
        name: 'Spoken',
        upgrade_allowed: true,
      },
    ]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/root-folders': json([{ id: 1, name: 'Library', path: '/library' }]),
    '/api/v1/library': () => {
      isHeld = true
      return Response.json(
        { created: true, key: 'dune', kind: 'audiobook', owner: 'audiobook', target: BOOK },
        { status: 201 },
      )
    },
  })
  const user = userEvent.setup()
  renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)
  await unfold(user, /^Movies/)
  await user.click(screen.getByRole('checkbox', { name: `Import ${heatPath}` }))
  await user.click(screen.getByRole('checkbox', { name: `Group ${others[0]}` }))
  await details(user, 'tape/01.mp3')
  await user.click(screen.getByRole('button', { name: 'Separate these files' }))
  expect(screen.getByRole('checkbox', { name: 'Group tape/02.mp3' })).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Add this title: Dune' }))
  const dialog = within(await screen.findByRole('dialog'))
  await user.click(await dialog.findByRole('button', { name: /^Add Dune/ }))
  await user.click(await screen.findByRole('button', { name: 'Add to library' }))

  expect(await screen.findByText('Dune (1965) was added.')).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: `Import ${heatPath}` })).not.toBeChecked()
  expect(screen.getByRole('checkbox', { name: `Group ${others[0]}` })).not.toBeChecked()
  // Read again, the folder is grouped as the host groups it.
  expect(screen.queryByRole('checkbox', { name: 'Group tape/02.mp3' })).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Import 2 files' }))
  const [posted] = sent(requests, 'POST', '/api/v1/manual-import')
  expect(await posted?.json()).toEqual({
    files: [{ item_keys: ['default'], path: paths[0], paths, target: BOOK }],
    folder: FOLDER,
  })
})

/** What adding the title *Dune* from the review asks the host. */
function addingDune(onAdd: () => void): Readonly<Record<string, Handler>> {
  return {
    '/api/v1/library': (request) => {
      if (request.method === 'GET') return Response.json(libraryDune)
      onAdd()
      return Response.json(
        { created: true, key: 'dune', kind: 'audiobook', owner: 'audiobook', target: BOOK },
        { status: 201 },
      )
    },
    '/api/v1/library/audiobook/dune': json(bookDetail()),
    '/api/v1/metadata/search': json({
      candidates: [
        {
          abridged: null,
          authors: ['Frank Herbert'],
          held: null,
          id: 'com:A',
          kind: 'audiobook',
          namespace: 'audible',
          narrators: ['Simon Vance'],
          original_title: '',
          overview: '',
          poster: false,
          title: 'Dune',
          year: 1965,
        },
      ],
      searched: ['audiobook'],
      term: 'Dune',
      unavailable: [],
    }),
    '/api/v1/quality-profiles': json([
      {
        cutoff: null,
        cutoff_format_score: 0,
        domain: 'audiobook',
        format_scores: {},
        groups: [['mp3-standard']],
        id: 1,
        key: 'spoken',
        language: null,
        min_format_score: 0,
        min_upgrade_format_score: 1,
        name: 'Spoken',
        upgrade_allowed: true,
      },
    ]),
    '/api/v1/media-kinds': json(mediaKinds),
    '/api/v1/root-folders': json([{ id: 1, name: 'Library', path: '/library' }]),
  }
}

/** Add *Dune* from the group of files that say they are it, which reads the folder again. */
async function addDune(user: ReturnType<typeof userEvent.setup>): Promise<void> {
  await user.click(screen.getByRole('button', { name: 'Add this title: Dune' }))
  const dialog = within(await screen.findByRole('dialog'))
  await user.click(await dialog.findByRole('button', { name: /^Add Dune/ }))
  await user.click(await screen.findByRole('button', { name: 'Add to library' }))
  expect(await screen.findByText('Dune (1965) was added.')).toBeInTheDocument()
}

const fresh = unit(['new/01.mp3', 'new/02.mp3'], { reading: { title: 'Dune', year: null } })

test('a file taken from a unit and matched alone is named as a choice of that file', async () => {
  const paths = ['Dune/Arrakis.mp3', 'Dune/Prologue.mp3']
  const first = paths[0] ?? ''
  const { requests } = stubHost({
    '/api/v1/library': json(libraryDune),
    '/api/v1/library/audiobook/dune': json(bookDetail()),
    '/api/v1/manual-import': (request) =>
      request.method === 'GET'
        ? Response.json({
            folder: FOLDER,
            truncated: false,
            files: [unit(paths, { reason: UNSURE })],
          })
        : Response.json(outcome(first, ['/library/Dune/1.mp3'])),
    '/api/v1/manual-import/preview': json([
      preview(first, BOOK, ['default'], '/library/Dune/1.mp3'),
    ]),
  })
  const user = userEvent.setup()
  renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)
  await details(user, first)
  await user.click(screen.getByRole('button', { name: 'Separate these files' }))
  await chooseDune(user)
  await user.click(await screen.findByRole('button', { name: 'Import 1 file' }))
  expect(await screen.findByText('Imported')).toBeInTheDocument()

  const body = {
    files: [{ item_keys: ['default'], path: first, paths: [first], target: BOOK }],
    folder: FOLDER,
  }
  const [asked] = sent(requests, 'POST', '/api/v1/manual-import/preview')
  expect(await asked?.json()).toEqual(body)
  const [posted] = sent(requests, 'POST', '/api/v1/manual-import')
  expect(await posted?.json()).toEqual(body)
})

test('a group made by hand from a unit taken apart survives reading the folder again', async () => {
  const lead = 'Dune/01.mp3'
  const parts = ['Dune/02.mp3', 'Dune/03.mp3']
  stubHost({
    ...addingDune(() => {}),
    '/api/v1/manual-import': json({
      folder: FOLDER,
      truncated: false,
      files: [loose(lead), unit(parts, { reason: UNSURE }), fresh],
    }),
    '/api/v1/manual-import/preview': json([
      preview(lead, BOOK, ['default'], '/library/Dune/1.mp3'),
    ]),
  })
  const user = userEvent.setup()
  renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)
  await details(user, parts[0] ?? '')
  await user.click(screen.getByRole('button', { name: 'Separate these files' }))
  await user.click(screen.getByRole('checkbox', { name: `Group ${lead}` }))
  await user.click(screen.getByRole('checkbox', { name: `Group ${parts[0]}` }))
  await user.click(screen.getByRole('button', { name: 'Match 2 files together' }))
  const editor = screen.getByRole('list', { name: 'Files in this order' }).parentElement
  if (editor === null) throw new Error('no editor')
  await user.type(within(editor).getByLabelText('Find a library title'), 'Dune')
  await user.click(await screen.findByRole('option', { name: /Dune \(1965\)/ }))
  await user.click(await within(editor).findByRole('checkbox', { name: 'Dune' }))
  await user.click(within(editor).getByRole('button', { name: 'Use this match' }))
  expect(await screen.findByRole('button', { name: 'Import 2 files' })).toBeEnabled()

  await addDune(user)

  expect(screen.getByRole('button', { name: 'Import 2 files' })).toBeEnabled()
  expect(within(row(lead)).getByText('2 files')).toBeInTheDocument()
})

test('a match is dropped when a read of the folder finds other files under it', async () => {
  const paths = ['Dune/01.mp3', 'Dune/02.mp3']
  const first = paths[0] ?? ''
  let listed = paths
  stubHost({
    ...addingDune(() => {
      listed = [...paths, 'Dune/03.mp3']
    }),
    '/api/v1/manual-import': () =>
      Response.json({
        folder: FOLDER,
        truncated: false,
        files: [unit(listed, { reason: UNSURE }), fresh],
      }),
    '/api/v1/manual-import/preview': json([
      preview(first, BOOK, ['default'], '/library/Dune/1.mp3'),
    ]),
  })
  const user = userEvent.setup()
  renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)
  await details(user, first)
  await chooseDune(user)
  expect(await screen.findByRole('button', { name: 'Import 2 files' })).toBeEnabled()

  await addDune(user)

  // What was previewed is not what the row now stands for.
  expect(within(row(first)).getByText('3 files')).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: `Import ${first}` })).toBeDisabled()
  expect(screen.getByRole('checkbox', { name: 'No files ready to import' })).toBeDisabled()
  expect(screen.queryByRole('button', { name: 'Clear match' })).not.toBeInTheDocument()
})

test('two recordings offered for one row are told apart by their folders', async () => {
  const recording = (key: string) => ({ ...book(), key, target: `audiobook/${key}` })
  const detail = (key: string, narrator: string) =>
    json({
      ...bookDetail(),
      details: { added: null, monitored: true, path: `/library/Frank Herbert/Dune {${narrator}}` },
      key,
      target: `audiobook/${key}`,
    })
  stubHost({
    '/api/v1/library/audiobook/a': detail('a', 'Scott Brick'),
    '/api/v1/library/audiobook/b': detail('b', 'Full Cast'),
    '/api/v1/manual-import': json({
      folder: FOLDER,
      truncated: false,
      files: [
        unit(['Dune/01.mp3', 'Dune/02.mp3'], {
          candidates: [recording('a'), recording('b')],
          match: 'ambiguous',
        }),
      ],
    }),
  })
  const user = userEvent.setup()
  renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)
  await details(user, 'Dune/01.mp3')

  expect(
    await screen.findByRole('button', { name: 'Use Dune (1965) · Dune {Scott Brick}' }),
  ).toBeInTheDocument()
  expect(
    await screen.findByRole('button', { name: 'Use Dune (1965) · Dune {Full Cast}' }),
  ).toBeInTheDocument()
})

test.each([
  {
    name: 'discs beside a loose file',
    unsure: ['Dune/CD1/01.mp3', 'Dune/CD2/01.mp3', 'Dune/Interview.mp3'],
    singles: [] as string[],
    ticked: ['Dune/CD1/01.mp3', 'Dune/CD2/01.mp3'],
  },
  {
    name: 'chapters beside loose files of their folder',
    unsure: ['Dune/01.mp3', 'Dune/02.mp3'],
    singles: ['Dune/Epilogue.mp3', 'Dune/Prologue.mp3'],
    ticked: ['Dune/01.mp3', 'Dune/02.mp3', 'Dune/Epilogue.mp3', 'Dune/Prologue.mp3'],
  },
])('an unsure unit is taken apart and matched as chosen: $name', async (made) => {
  const lead = made.ticked[0] ?? ''
  const { requests } = stubHost({
    '/api/v1/library': json(libraryDune),
    '/api/v1/library/audiobook/dune': json(bookDetail()),
    '/api/v1/manual-import': json({
      folder: FOLDER,
      truncated: false,
      files: [
        unit(made.unsure, { reason: UNSURE, reading: { title: 'Dune', year: null } }),
        ...made.singles.map((path) => loose(path)),
      ],
    }),
    '/api/v1/manual-import/preview': json([
      preview(lead, BOOK, ['default'], '/library/Dune/1.mp3'),
    ]),
  })
  const user = userEvent.setup()
  renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)

  await details(user, made.unsure[0] ?? '')
  await user.click(screen.getByRole('button', { name: 'Separate these files' }))
  // Every file is a row of one group, to be ticked; focus follows the lead.
  const every = [...made.unsure, ...made.singles]
  for (const path of every) {
    expect(screen.getByRole('checkbox', { name: `Group ${path}` })).not.toBeChecked()
  }
  expect(screen.getAllByRole('table')).toHaveLength(1)
  expect(screen.getByRole('checkbox', { name: `Group ${made.unsure[0]}` })).toHaveFocus()
  expect(screen.getByLabelText('Find a library title')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Separate these files' })).not.toBeInTheDocument()
  // Ticked in reverse, matched in the order of the names.
  for (const path of [...made.ticked].reverse()) {
    await user.click(screen.getByRole('checkbox', { name: `Group ${path}` }))
  }
  await user.click(
    screen.getByRole('button', { name: `Match ${made.ticked.length} files together` }),
  )
  const editor = screen.getByRole('list', { name: 'Files in this order' }).parentElement
  if (editor === null) throw new Error('no editor')
  await user.type(within(editor).getByLabelText('Find a library title'), 'Dune')
  await user.click(await screen.findByRole('option', { name: /Dune \(1965\)/ }))
  await user.click(await within(editor).findByRole('checkbox', { name: 'Dune' }))
  await user.click(within(editor).getByRole('button', { name: 'Use this match' }))

  expect(await screen.findByRole('checkbox', { name: `Import ${lead}` })).toBeChecked()
  const [asked] = sent(requests, 'POST', '/api/v1/manual-import/preview')
  expect(await asked?.json()).toEqual({
    files: [{ item_keys: ['default'], path: lead, paths: made.ticked, target: BOOK }],
    folder: FOLDER,
  })
})

test('a match the host refuses leaves a loose file to be grouped', async () => {
  const paths = ['Dune/Arrakis.mp3', 'Dune/Prologue.mp3']
  const first = paths[0] ?? ''
  stubHost({
    '/api/v1/library': json(libraryDune),
    '/api/v1/library/audiobook/dune': json(bookDetail()),
    '/api/v1/manual-import': json({
      folder: FOLDER,
      truncated: false,
      files: paths.map((path) => loose(path)),
    }),
    '/api/v1/manual-import/preview': json([
      {
        ...preview(first, BOOK, ['default'], ''),
        destination: null,
        reason: 'the book already has files',
        status: 'blocked',
      },
    ]),
  })
  const user = userEvent.setup()
  renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)
  await details(user, first)
  await chooseDune(user)

  expect(
    await screen.findByText('This match cannot be imported: the book already has files'),
  ).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: `Group ${first}` })).toBeEnabled()
  await user.click(screen.getByRole('button', { name: 'Clear match' }))
  expect(screen.queryByText(/the book already has files/)).not.toBeInTheDocument()
  await user.click(screen.getByRole('checkbox', { name: 'All loose files' }))
  expect(screen.getByRole('button', { name: 'Match 2 files together' })).toBeEnabled()
})

test('a row grouped past the row limit does not take the focus later', async () => {
  const candidates = [book(), { ...book(), key: 'other', target: 'audiobook/other' }]
  const settled = Array.from({ length: 50 }, (_, index) =>
    loose(`a/${String(index).padStart(2, '0')}.mp3`, {
      candidates,
      match: 'ambiguous',
      reason: '',
    }),
  )
  const paths = ['z/1.mp3', 'z/2.mp3']
  stubHost({
    '/api/v1/library': json(libraryDune),
    '/api/v1/library/audiobook/dune': json(bookDetail()),
    '/api/v1/manual-import': json({
      folder: FOLDER,
      truncated: false,
      files: [...settled, ...paths.map((path) => loose(path, { candidates, match: 'ambiguous' }))],
    }),
    '/api/v1/manual-import/preview': json([
      preview(paths[0] ?? '', BOOK, ['default'], '/library/Dune/1.mp3'),
    ]),
  })
  const user = userEvent.setup()
  renderApp(<ImportPage />, { initialPath: '/import' })
  await scanFolder(user)
  // Both loose files are past the rows shown; they are ticked and matched as one.
  await user.click(screen.getByRole('checkbox', { name: 'All loose files' }))
  await user.click(screen.getByRole('button', { name: 'Match 2 files together' }))
  await chooseDune(user)
  expect(await screen.findByRole('button', { name: 'Import 2 files' })).toBeEnabled()
  const more = screen.getByRole('button', { name: 'Show 1 more file' })
  // The row is not on screen, so focus goes to what would show it.
  expect(more).toHaveFocus()
  await user.click(more)
  expect(screen.getByRole('checkbox', { name: `Import ${paths[0]}` })).not.toHaveFocus()
})
