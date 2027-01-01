/**
 * Audiobooks through the browser. The kind starts off, so no page names it;
 * switched on in General settings they all do, without a reload. Then a book is
 * found by a stubbed Audible, added, imported from folders (one book of forty
 * files, loose files grouped by hand) and read back with a file missing, the
 * settings pages that name it are pictured, and one is searched for by hand and
 * grabbed from a stubbed indexer into a stubbed download client. Last, Cleanup
 * reviews the books against a stubbed Audiobookshelf.
 *
 * Pictures are for a person to look at; what a picture cannot settle is asserted.
 */

import { mkdirSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { dirname } from 'node:path'

import { admin as send, stack } from './journeys.mjs'
import { open, overflowWidth } from './quality.mjs'

const SAGA = 'The Way of Kings: The First Book of the Stormlight Archive, Complete and Unabridged'

function product(asin, title, authors, narrators, series) {
  return {
    asin,
    title,
    authors: authors.map((name) => ({ name })),
    narrators: narrators.map((name) => ({ name })),
    format_type: 'unabridged',
    language: 'english',
    release_date: '2010-08-31',
    runtime_length_min: 2730,
    content_delivery_type: 'MultiPartBook',
    publisher_summary: 'A recording this browser check made up.',
    ...(series ? { series: [{ asin: 'B00SERIES', title: series, sequence: '1' }] } : {}),
  }
}

const PRODUCTS = [
  product('B002V1OF70', 'Dune', ['Frank Herbert'], ['Scott Brick'], 'Dune'),
  product('B00CAST0001', 'Dune', ['Frank Herbert'], ['Full Cast'], 'Dune'),
  product(
    'B003ZWFO7E',
    SAGA,
    ['Brandon Sanderson'],
    ['Michael Kramer', 'Kate Reading', 'Alexandrina Featherstonehaugh-Montgomery', 'Bartholomew Oyelaran'],
    'The Stormlight Archive',
  ),
]

/** A second of silent 128 kbps MP3, so a host with ffprobe reads it as audio; `mark` tells files apart. */
function mp3(mark) {
  const frame = Buffer.alloc(417)
  frame.set([0xff, 0xfb, 0x90, 0x00])
  return Buffer.concat([...Array.from({ length: 40 }, () => frame), Buffer.from(mark)])
}

async function catalog() {
  const server = createServer((request, response) => {
    const path = new URL(request.url, 'http://stub').pathname
    const one = PRODUCTS.find((item) => path === `/1.0/catalog/products/${item.asin}`)
    const keywords = new URL(request.url, 'http://stub').searchParams.get('keywords') ?? ''
    const body = path === '/1.0/catalog/products'
      ? { products: PRODUCTS.filter((item) => item.title.includes(keywords)) }
      : one ? { product: one } : null
    response.writeHead(body === null ? 404 : 200, { 'Content-Type': 'application/json' })
    response.end(JSON.stringify(body ?? {}))
  })
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  return { close: () => server.close(), url: `http://127.0.0.1:${server.address().port}` }
}

async function listening(handler) {
  const server = createServer(handler)
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  return { close: () => server.close(), url: `http://127.0.0.1:${server.address().port}` }
}

const WANTED = 'Frank Herbert - Dune (Unabridged) read by Scott Brick [M4B]'
const SEQUEL = 'Frank Herbert - Dune Messiah (Unabridged) read by Scott Brick [M4B]'

/** A Newznab indexer holding the book and its sequel, noting the categories it was asked for. */
async function newznab() {
  const asked = []
  // A post date stays what it was, however often it is read.
  const posted = new Date(Date.now() - 86_400_000).toUTCString()
  const server = await listening((request, response) => {
    const url = new URL(request.url, 'http://stub')
    response.writeHead(200, { 'Content-Type': 'application/xml' })
    if (url.searchParams.get('t') === 'caps') {
      response.end('<caps><searching><search available="yes"/></searching></caps>')
      return
    }
    asked.push(url.searchParams.get('cat'))
    const items = [WANTED, SEQUEL].map((title, index) => `<item><title>${title}</title>
      <guid>${server.url}/nzb/${index}</guid><link>${server.url}/nzb/${index}</link>
      <pubDate>${posted}</pubDate>
      <enclosure url="${server.url}/nzb/${index}" length="1200000000" type="application/x-nzb"/>
      <newznab:attr name="category" value="3030"/></item>`)
    response.end(`<rss xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/"><channel>${items.join('')}</channel></rss>`)
  })
  return { ...server, asked }
}

/** A SABnzbd that takes one job and reports it half downloaded. */
async function sabnzbd() {
  const added = []
  const server = await listening((request, response) => {
    const query = new URL(request.url, 'http://stub').searchParams
    const mode = query.get('mode')
    const slots = added.map((name) => ({
      nzo_id: 'SABnzbd_nzo_verify', filename: name, status: 'Downloading', cat: 'solarr',
      percentage: '50', mb: '1144', mbleft: '572', timeleft: '0:10:00',
    }))
    if (mode === 'addurl') added.push(query.get('nzbname'))
    const body = {
      addurl: { status: true, nzo_ids: ['SABnzbd_nzo_verify'] },
      get_cats: { categories: ['*', 'solarr'] },
      get_files: { files: [] },
      history: { history: { slots: [] } },
      queue: { queue: { paused: false, slots } },
      version: { version: '4.3.0' },
    }[mode] ?? { status: true }
    response.writeHead(200, { 'Content-Type': 'application/json' })
    response.end(JSON.stringify(body))
  })
  return { ...server, added }
}

const SHELF_KEY = 'synthetic-audiobookshelf-key'

/** An Audiobookshelf holding two of the books, one finished by an account since disabled. */
async function audiobookshelf() {
  const methods = []
  const added = Date.now() - 120 * 86_400_000
  const book = (number, asin, title) => ({
    id: `item-${number}`, addedAt: added, isMissing: false, isInvalid: false,
    media: { id: `media-${number}`, numAudioFiles: 3, tags: [], metadata: { title, asin } },
  })
  const books = [book(1, 'B00CAST0001', 'Dune'), book(2, 'B003ZWFO7E', SAGA)]
  const finished = {
    id: 'progress-1', libraryItemId: 'item-2', mediaItemId: 'media-2', mediaItemType: 'book',
    isFinished: true, finishedAt: added, currentTime: 0, progress: 1,
  }
  const answers = {
    '/api/me': { id: 'user-1', type: 'admin' },
    '/api/users': { users: [{ id: 'user-1' }, { id: 'user-2' }] },
    '/api/users/user-1': { id: 'user-1', mediaProgress: [] },
    '/api/users/user-2': { id: 'user-2', isActive: false, mediaProgress: [finished] },
    '/api/libraries': { libraries: [{ id: 'library-1', mediaType: 'book' }] },
    '/api/libraries/library-1/items': { total: books.length, results: books },
    '/api/sessions': { total: 0, sessions: [] },
  }
  const server = await listening((request, response) => {
    methods.push(request.method)
    const body = answers[new URL(request.url, 'http://stub').pathname]
    const refused = request.method !== 'GET' || request.headers.authorization !== `Bearer ${SHELF_KEY}`
    response.writeHead(refused ? 401 : body ? 200 : 404, { 'Content-Type': 'application/json' })
    response.end(JSON.stringify(refused || !body ? {} : body))
  })
  return { ...server, methods }
}

export async function audiobooks(page, outDirectory) {
  const library = process.env.WEB_VERIFY_LIBRARY
  if (!library) throw new Error('audiobooks needs WEB_VERIFY_LIBRARY')
  const phone = page.viewportSize().width < 640
  const overflowing = []
  const size = page.viewportSize()
  async function shot(name, { fullPage = true } = {}) {
    // The page column scrolls, not the document: a tall window shows all of it.
    if (fullPage) await page.setViewportSize({ width: size.width, height: phone ? 3200 : 1800 })
    // The document, or the column that scrolls in its place.
    const wide = await overflowWidth(page)
    if (wide > 0) overflowing.push(`${name} by ${wide}px`)
    await page.screenshot({ path: `${outDirectory}/audiobooks-${name}.png`, animations: 'disabled' })
    if (fullPage) await page.setViewportSize(size)
  }
  async function press(control, key = 'Enter') {
    await control.focus()
    await page.keyboard.press(key)
  }

  // A keyboard user must not be dropped to the top of the page by a row that goes.
  const lost = []
  async function focused(after) {
    await page.waitForTimeout(300)
    if (await page.evaluate(() => document.activeElement === document.body)) lost.push(after)
  }

  // Expected, and no business of this check: the browser logs the refused search
  // it provokes and the covers the seeded titles do not have, and every load logs
  // the Content Security Policy refusing one inline script, on any page.
  const errors = []
  const onConsole = (message) => {
    if (message.type() !== 'error') return
    const at = message.location().url
    if (/status of 404/.test(message.text()) && /\/api\/v1\/(releases\?|library\/.*\/poster)/.test(at)) return
    if (message.text().startsWith('Executing inline script violates')) return
    errors.push(`${message.text()} (${at})`)
  }
  const onPageError = (error) => errors.push(String(error))
  page.on('console', onConsole)
  page.on('pageerror', onPageError)

  /** To another page of the running app, as a link does: no reload. */
  async function go(path) {
    await page.evaluate((to) => window.history.pushState(null, '', to), path)
    await page.waitForURL((url) => url.pathname === path)
  }
  /** What the underline media-kind tablist offers on Discover or Library. */
  async function mediaTabs() {
    const tablist = page.getByRole('main').getByRole('tablist', { name: 'Media type', exact: true })
    await tablist.waitFor()
    const names = await tablist.getByRole('tab').allInnerTexts()
    return names.map((name) => name.trim())
  }
  async function silent(where) {
    const said = await page.getByRole('main').innerText()
    if (/audiobook/i.test(said)) throw new Error(`${where} names audiobooks while they are off: ${said.match(/.*audiobook.*/i)[0]}`)
  }
  /** The five places that show a kind, each as it stands with audiobooks on or off. */
  async function places(on) {
    const state = on ? 'on' : 'off'
    const main = page.getByRole('main')

    await go('/discover')
    await page.getByRole('searchbox', { name: 'Search', exact: true }).waitFor()
    const discoverTablist = page.getByRole('main').getByRole('tablist', { name: 'Media type', exact: true })
    await discoverTablist.getByRole('tab', { name: 'Audiobooks', exact: true }).waitFor({
      state: on ? 'visible' : 'hidden',
    })
    const discoverTabs = await mediaTabs()
    if (discoverTabs.includes('Audiobooks') !== on) {
      throw new Error(`Discover offers tabs ${discoverTabs.join(', ')} with audiobooks ${state}`)
    }
    if (!on) await silent('Discover')
    await shot(`kind-${state}-discover`, { fullPage: false })

    await go('/library')
    await main.getByRole('link', { name: /Aurora 00000|Bounded Series|Synthetic/ }).first().waitFor()
    const libraryTablist = main.getByRole('tablist', { name: 'Media type', exact: true })
    await libraryTablist.getByRole('tab', { name: 'Audiobooks', exact: true }).waitFor({
      state: on ? 'visible' : 'hidden',
    })
    const tabs = await mediaTabs()
    if (tabs.includes('Audiobooks') !== on) {
      throw new Error(`Library offers tabs ${tabs.join(', ')} with audiobooks ${state}`)
    }
    if (!on) await silent('Library')
    await shot(`kind-${state}-library`, { fullPage: false })

    await go('/settings/media-management')
    await page.getByRole('form', { name: /Movies/ }).waitFor()
    await page.getByRole('form', { name: /Audiobooks/ }).waitFor({
      state: on ? 'visible' : 'hidden',
    })
    const schemes = await page.getByRole('form', { name: /Audiobooks/ }).count()
    if (schemes !== (on ? 1 : 0)) throw new Error(`${schemes} audiobook naming schemes with audiobooks ${state}`)
    if (!on) await silent('Naming')
    await shot(`kind-${state}-naming`)

    await go('/settings/profiles')
    const adding = page.getByRole('button', {
      name: on ? 'Add a profile for Audiobook' : 'Add a profile',
      exact: true,
    })
    await adding.waitFor()
    if (!on) await silent('Quality profiles')
    await shot(`kind-${state}-profiles`)
    await press(adding)
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('Name', { exact: true }).waitFor()
    const type = dialog.getByRole('button', { name: /Quality type/ })
    // With one quality type on the host, there is nothing to choose between.
    let types = []
    if (await type.count() > 0) {
      await press(type)
      types = await page.getByRole('listbox').getByRole('option').allInnerTexts()
      await page.keyboard.press('Escape')
      await page.getByRole('listbox').waitFor({ state: 'hidden' })
      // Escape again only once the dialog has its focus back.
      await page.waitForFunction(() => document.activeElement?.closest('[role="dialog"]') !== null)
      await page.waitForTimeout(100)
    }
    if (types.some((name) => name.trim() === 'Audiobook') !== on) {
      throw new Error(`a new profile offers the types ${types.join(', ')} with audiobooks ${state}`)
    }
    if (!on && /audiobook/i.test(await dialog.innerText())) throw new Error('a new profile names audiobooks while they are off')
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'hidden' })

    await go('/settings/formats')
    await main.getByText('Verify Video', { exact: true }).first().waitFor()
    await main.getByText('Verify Spoken', { exact: true }).first().waitFor({
      state: on ? 'visible' : 'hidden',
    })
    const spoken = await main.getByText('Verify Spoken', { exact: true }).count()
    if ((spoken > 0) !== on) throw new Error(`the audiobook format shows ${spoken} times with audiobooks ${state}`)
    if (!on) await silent('Custom formats')
    await shot(`kind-${state}-formats`)
  }

  const audible = await catalog()
  const indexer = await newznab()
  const client = await sabnzbd()
  const shelf = await audiobookshelf()
  try {
    for (const [name, mediaKinds] of [['Verify Video', ['movie', 'tv']], ['Verify Spoken', ['audiobook']]]) {
      await send('POST', '/custom-formats', {
        name,
        media_kinds: mediaKinds,
        specifications: [{ kind: 'release-title', parameters: { pattern: 'verify' } }],
      })
    }

    // Off, as a host starts: nothing names the kind.
    await open(page, `${stack.solarr}/library`)
    await page.evaluate(() => { window.verifyNotReloaded = true })
    await places(false)

    await go('/settings/general')
    const kindSwitch = page.getByRole('checkbox', { name: 'Audiobooks (beta)', exact: true })
    await kindSwitch.waitFor()
    if (await kindSwitch.isChecked()) throw new Error('audiobooks start switched on')
    await shot('general-off')
    await press(kindSwitch, 'Space')
    await press(page.getByRole('main').getByRole('button', { name: 'Save', exact: true }))
    await page.getByText('Setting saved.', { exact: true }).first().waitFor()
    await focused('switching audiobooks on')
    await shot('general-on')

    // Switching on brought Audible with it.
    await go('/settings/metadata-sources')
    await page.getByRole('main').getByText('Audible', { exact: true }).first().waitFor()
    await shot('metadata-sources')
    const brought = (await send('GET', '/metadata-providers')).filter((one) => one.plugin_id === 'org.solarr.audible')
    if (brought.length !== 1) throw new Error(`switching on left ${brought.length} Audible sources`)

    // And a quality profile, on a page that listed the profiles before, without a reload.
    await go('/settings/profiles')
    await page.getByRole('main').getByText('Any Audiobook', { exact: true }).first().waitFor()

    await places(true)
    if (!await page.evaluate(() => window.verifyNotReloaded === true)) throw new Error('the page was reloaded')

    const root = `${library}/audiobooks`
    mkdirSync(root, { recursive: true })
    await send('POST', '/root-folders', { path: root })
    // The check asks its own catalogue in Audible's place, and no one outside.
    for (const provider of await send('GET', '/metadata-providers')) {
      await send('DELETE', `/metadata-providers/${provider.key}`)
    }
    await send('POST', '/metadata-providers', {
      key: 'verify-audible',
      name: 'Verify Audible',
      plugin_id: 'org.solarr.audible',
      config_schema_version: 1,
      configuration: { region: 'com', base_url: audible.url },
    })

    // A profile of the audiobook quality type, made in its dialog.
    await open(page, `${stack.solarr}/settings/profiles`)
    await press(page.getByRole('button', { name: 'Add a profile for Audiobook', exact: true }))
    const profile = page.getByRole('dialog')
    await profile.getByRole('button', { name: /Quality type/ }).click()
    await page.getByRole('option', { name: 'Audiobook', exact: true }).click()
    await profile.getByRole('button', { name: /^Any format/ }).click()
    await profile.getByLabel('Name', { exact: true }).fill('Spoken word')
    await shot('profile-dialog', { fullPage: false })
    await press(profile.getByRole('button', { name: 'Save profile', exact: true }))
    await profile.waitFor({ state: 'hidden' })
    await page.getByText('Spoken word', { exact: true }).first().waitFor()
    await shot('profiles')

    // Configure audiobook default destination so Discover's compact Add modal opens pre-filled.
    const spokenProfile = (await send('GET', '/quality-profiles')).find((one) => one.name === 'Spoken word')
    if (!spokenProfile) throw new Error('Spoken word profile was not created')
    await send('PUT', '/requests/defaults', {
      kind: 'audiobook',
      root_folder_key: root,
      profile_key: spokenProfile.key,
    })

    // The command palette belongs to the Manage shell (excluded from Frontend RequestsShell).
    await open(page, `${stack.solarr}/library`)
    await page.getByRole('main').getByRole('tablist', { name: 'Media type', exact: true }).waitFor()
    await page.keyboard.press('Control+k')
    await page.keyboard.type('Dune')
    await page.getByRole('dialog').getByText(/Read by Full Cast/).waitFor()
    await shot('palette', { fullPage: false })
    await page.keyboard.press('Escape')
    await page.getByRole('dialog').waitFor({ state: 'hidden' })

    // Found on Discover under Audiobooks, with who wrote and read each inside QuickInspect.
    await open(page, `${stack.solarr}/discover?kind=audiobook`)
    const term = page.getByRole('searchbox', { name: 'Search', exact: true })
    async function openRecording(searchFor, narrator) {
      await term.fill(searchFor)
      await term.press('Enter')
      await page.waitForURL((url) => url.searchParams.get('query') === searchFor)
      const results = page.getByTestId('request-search-results')
      await results.getByText(searchFor, { exact: false }).first().waitFor()
      const cards = results.getByRole('button')
      const total = await cards.count()
      for (let index = 0; index < total; index += 1) {
        await press(cards.nth(index))
        const inspect = page.getByRole('dialog')
        await inspect.waitFor()
        await inspect.getByRole('button', { name: 'Add audiobook', exact: true })
          .or(inspect.getByRole('link', { name: 'Open in Library', exact: true }))
          .waitFor()
        if ((await inspect.getByText(new RegExp(narrator)).count()) > 0) return inspect
        await press(inspect.getByRole('button', { name: 'Dismiss', exact: true }))
        await inspect.waitFor({ state: 'hidden' })
      }
      throw new Error(`no ${searchFor} card matched narrator ${narrator}`)
    }
    const duneInspect = await openRecording('Dune', 'Scott Brick')
    await duneInspect.getByText('Read by Scott Brick', { exact: true }).waitFor()
    await shot('discover-results', { fullPage: false })
    await press(duneInspect.getByRole('button', { name: 'Dismiss', exact: true }))
    await duneInspect.waitFor({ state: 'hidden' })

    const sagaInspect = await openRecording('The Way of Kings', 'Michael Kramer')
    await sagaInspect.getByText(/Michael Kramer/).waitFor()
    await shot('discover-long-result', { fullPage: false })
    await press(sagaInspect.getByRole('button', { name: 'Dismiss', exact: true }))
    await sagaInspect.waitFor({ state: 'hidden' })

    async function add(searchFor, narrator, picture) {
      const inspect = await openRecording(searchFor, narrator)
      // Let any background SSE resolution refetch from a previous add settle.
      await page.waitForTimeout(400)
      const addButton = inspect.getByRole('button', { name: 'Add audiobook', exact: true })
      await addButton.and(page.locator(':enabled')).waitFor()
      await press(addButton)
      const modal = page.getByRole('dialog').filter({ has: page.getByRole('button', { name: /Root folder/ }) })
      const submit = modal.getByRole('button', { name: 'Add audiobook', exact: true })
      await submit.and(page.locator(':enabled')).waitFor()
      if (picture) await shot(picture, { fullPage: false })
      await page.waitForTimeout(200)
      await submit.and(page.locator(':enabled')).waitFor()
      await press(submit)
      await modal.waitFor({ state: 'hidden' })
      if (!phone) {
        await inspect.getByRole('link', { name: 'Open in Library', exact: true }).waitFor()
        await page.keyboard.press('Escape')
        await inspect.waitFor({ state: 'hidden' })
      } else {
        await inspect.waitFor({ state: 'hidden' })
      }
      await page.waitForTimeout(400)
    }
    await add('The Way of Kings', 'Michael Kramer', 'add-dialog')
    await add('Dune', 'Scott Brick')
    await add('Dune', 'Full Cast')
    const titles = (await send('GET', '/library?page_size=200')).items.filter((row) => row.kind === 'audiobook')
    if (titles.length !== 3) throw new Error(`expected 3 audiobooks, found ${titles.length}`)
    const saga = titles.find((row) => row.title === SAGA)

    // A book of forty files, one file of an ambiguous title, and loose chapters.
    const source = `${library}/book-source`
    const sagaFolder = `${source}/${SAGA.replaceAll(':', ' -')} [Unabridged, narrated by Michael Kramer and Kate Reading]`
    mkdirSync(sagaFolder, { recursive: true })
    for (let number = 1; number <= 40; number += 1) {
      writeFileSync(
        `${sagaFolder}/${String(number).padStart(2, '0')} - ${SAGA.replaceAll(':', ' -')}.mp3`,
        mp3(`chapter ${number}`),
      )
    }
    for (const name of [
      'Arrakis.mp3',
      'Prologue_in_which_an_unusually_long_and_unbroken_chapter_name_is_given_to_a_file_on_disk_2007_remaster.mp3',
      'The Gom Jabbar.mp3',
    ]) writeFileSync(`${source}/${name}`, mp3(name))

    await open(page, `${stack.solarr}/import`)
    await page.getByLabel('Folder to scan').fill(source)
    await press(page.getByLabel('Folder to scan'))
    await page.getByRole('heading', { name: 'Review files', exact: true }).waitFor()
    await shot('import-review')
    for (const fold of await page.getByRole('region').getByRole('button', { expanded: false }).all()) {
      if (/(Audiobooks|Loose|No title|Way of Kings)/.test(await fold.innerText())) await fold.click()
    }
    await shot('import-review-open')
    const details = page.getByRole('button', { name: /^Details and match for The Way of Kings/ }).first()
    await press(details)
    await page.getByRole('list', { name: /^Files of / }).waitFor()
    await shot('import-book-details')
    await press(details)

    await press(page.getByRole('checkbox', { name: 'All loose files', exact: true }), 'Space')
    const together = page.getByRole('button', { name: 'Match 3 files together', exact: true })
    await shot('import-loose-ticked')
    const byHand = async (pictures) => {
      await press(together)
      await focused('grouping')
      // A detail left open below has an editor of its own.
      const editor = page.getByRole('list', { name: 'Files in this order', exact: true }).locator('..')
      const search = editor.getByLabel('Find a library title')
      await search.waitFor()
      if (pictures) await shot('import-hand-editor')
      await search.focus()
      await page.keyboard.type('Dune')
      const recording = page.getByRole('option', { name: /\{Full Cast\}/ })
      await recording.waitFor()
      if (pictures) await shot('import-hand-options', { fullPage: false })
      // By keyboard: down to the other recording, then its one item.
      const order = await page.getByRole('option').allInnerTexts()
      for (let step = 0; step <= order.findIndex((text) => text.includes('{Full Cast}')); step += 1) {
        await page.keyboard.press('ArrowDown')
      }
      await page.keyboard.press('Enter')
      const item = editor.getByRole('checkbox', { name: 'Dune', exact: true })
      await item.waitFor()
      if (!await item.isChecked()) await press(item, 'Space')
      await press(editor.getByRole('button', { name: 'Use this match', exact: true }))
      await focused('matching')
    }
    await byHand(true)
    // Taken apart again, then put together once more.
    await press(page.getByRole('button', { name: 'Details and match for Arrakis.mp3', exact: true }))
    await press(page.getByRole('button', { name: 'Separate these files', exact: true }))
    await page.getByRole('checkbox', { name: 'All loose files', exact: true }).waitFor()
    await focused('separating')
    await press(page.getByRole('checkbox', { name: 'All loose files', exact: true }), 'Space')
    await byHand(false)
    await page.getByRole('button', { name: /^Import \d+ files$/ }).waitFor()
    await shot('import-hand-matched')
    await press(page.getByRole('button', { name: 'Import 43 files', exact: true }))
    await page.getByText('Imported 43 files, already imported 0, failed 0.', { exact: true }).waitFor()
    await shot('import-done')

    // Two discs beside a loose file: the host is unsure, so a person takes them apart.
    const unsure = `${library}/unsure-source`
    const parts = ['Dune/CD1/01.mp3', 'Dune/CD2/01.mp3', 'Dune/Interview.mp3']
    for (const part of parts) {
      mkdirSync(dirname(`${unsure}/${part}`), { recursive: true })
      writeFileSync(`${unsure}/${part}`, mp3(`unsure ${part}`))
    }
    await page.getByLabel('Folder to scan').fill(unsure)
    await press(page.getByLabel('Folder to scan'))
    await page.getByRole('button', { name: `Details and match for ${parts[0]}`, exact: true }).waitFor()
    await shot('import-unsure')
    await press(page.getByRole('button', { name: `Details and match for ${parts[0]}`, exact: true }))
    await press(page.getByRole('button', { name: 'Separate these files', exact: true }))
    for (const part of parts) await page.getByRole('checkbox', { name: `Group ${part}`, exact: true }).waitFor()
    await focused('separating a unit')
    await shot('import-unsure-separated')
    for (const part of parts.slice(0, 2)) {
      await press(page.getByRole('checkbox', { name: `Group ${part}`, exact: true }), 'Space')
    }
    await press(page.getByRole('button', { name: 'Match 2 files together', exact: true }))
    // The open detail of the first file has an editor of its own.
    const grouped = page.getByRole('list', { name: 'Files in this order', exact: true }).locator('..')
    await grouped.getByLabel('Find a library title').focus()
    await page.keyboard.type('Dune')
    await page.getByRole('option', { name: /\{Scott Brick\}/ }).click()
    const recorded = grouped.getByRole('checkbox', { name: 'Dune', exact: true })
    await recorded.waitFor()
    if (!await recorded.isChecked()) await press(recorded, 'Space')
    await press(grouped.getByRole('button', { name: 'Use this match', exact: true }))
    await page.getByRole('button', { name: 'Import 2 files', exact: true }).waitFor()
    await focused('regrouping')
    await shot('import-unsure-regrouped')

    // One chapter goes missing and the title says so.
    const files = (await send('GET', `/item-files?target=audiobook/${saga.key}`))[0]
    rmSync(files.parts[16].path)
    await send('POST', `/library/audiobook/${saga.key}/refresh`)
    await open(page, `${stack.solarr}/library/audiobook/${saga.key}`)
    await page.getByText('Incomplete', { exact: true }).first().waitFor()
    await shot('title-incomplete')
    await page.getByText('Missing', { exact: true }).waitFor()

    await open(page, `${stack.solarr}/library`)
    await press(page.getByRole('tab', { name: 'Audiobooks', exact: true }))
    await page.getByRole('link', { name: /Way of Kings/ }).first().waitFor()
    await shot('library')
    await open(page, `${stack.solarr}/wanted`)
    await page.getByRole('heading', { level: 1 }).waitFor()
    // The book nothing searches for stands among titles that are searched.
    const book = page.getByText('Dune', { exact: true }).first()
    await page.getByRole('heading', { level: 1 }).waitFor()
    await page.getByText(/^No file$/).first().waitFor()
    while (!await book.count()) {
      await page.getByRole('button', { name: 'Next page', exact: true }).click()
      await page.waitForTimeout(500)
    }
    await shot('wanted')
    // A row with no box starts its title where the rows with one do.
    const starts = await page.getByTestId('wanted-rows').getByRole('link').evaluateAll(
      (links) => [...new Set(links.map((link) => Math.round(link.getBoundingClientRect().left)))],
    )
    if (starts.length !== 1) throw new Error(`wanted titles start at different places: ${starts.join(', ')}`)
    await open(page, `${stack.solarr}/settings/formats`)
    await page.getByRole('heading', { level: 1 }).waitFor()
    await shot('formats')
    await open(page, `${stack.solarr}/settings/media-management`)
    const naming = page.getByRole('form', { name: /Audiobooks/ })
    await naming.waitFor()
    await naming.scrollIntoViewIfNeeded()
    await shot('naming')
    // Tall, so the sticky top bar does not lie across the panel.
    await page.setViewportSize({ width: size.width, height: phone ? 3200 : 1800 })
    await naming.screenshot({ path: `${outDirectory}/audiobooks-naming-panel.png`, animations: 'disabled' })
    await page.setViewportSize(size)

    // A book with no file is searched for by hand. The indexer stands as a
    // synced one does, searching no audiobooks until a person says which.
    let wanted = null
    for (const row of titles.filter((one) => one.title === 'Dune')) {
      if ((await send('GET', `/item-files?target=audiobook/${row.key}`)).length === 0) wanted = row
    }
    if (wanted === null) throw new Error('no Dune without a file is left to search for')
    await send('POST', '/indexers', {
      name: 'Verify Newznab',
      plugin_id: 'org.solarr.newznab',
      configuration: { url: indexer.url, api_key: 'unused', audiobook_categories: 'none' },
    })
    await send('POST', '/download-clients', {
      name: 'Verify SABnzbd',
      plugin_id: 'org.solarr.sabnzbd',
      configuration: { url: client.url, api_key: 'unused', category: 'solarr' },
    })
    const bookPath = `/library/audiobook/${wanted.key}`
    await open(page, `${stack.solarr}${bookPath}`)
    const byHandButton = page.getByRole('button', { name: 'Search by hand', exact: true })
    const search = page.getByRole('dialog', { name: /^Search by hand for Dune/ })
    await press(byHandButton)
    await search.getByText('no indexer searches for this kind of title; set its categories in Settings', { exact: false }).waitFor()
    const toIndexers = search.getByRole('link', { name: 'Open indexer settings', exact: true })
    await shot('search-no-indexer', { fullPage: false })
    await press(toIndexers)
    await page.waitForURL((url) => url.pathname === '/settings/indexers')

    await press(page.getByRole('button', { name: /^Edit Verify Newznab/ }))
    const editor = page.getByRole('dialog')
    const categories = editor.getByLabel('Audiobook categories')
    if (await categories.inputValue() !== 'none') throw new Error('the indexer does not show it searches no audiobooks')
    await categories.fill('3030')
    await categories.evaluate((node) => node.scrollIntoView({ block: 'center' }))
    await shot('indexer-categories', { fullPage: false })
    await press(editor.getByRole('button', { name: 'Save', exact: true }))
    await editor.waitFor({ state: 'hidden' })

    await go(bookPath)
    await press(byHandButton)
    const releases = search.getByTestId('release-candidates')
    const grab = search.getByRole('button', { name: `Grab ${WANTED}`, exact: true })
    await grab.waitFor()
    const said = async (title) => releases
      .locator('li, tr')
      .filter({ has: page.getByRole('button', { name: `Grab ${title}`, exact: true }) })
      .first()
      .innerText()
    for (const [title, verdict] of [[WANTED, 'Accepted'], [SEQUEL, 'Not what was asked for']]) {
      const row = await said(title)
      if (!row.includes(verdict)) throw new Error(`${title} is not ${verdict}: ${row}`)
    }
    if (indexer.asked.some((asked) => asked !== '3030')) {
      throw new Error(`the indexer was asked for categories ${indexer.asked.join(' | ')}`)
    }
    const why = search.getByRole('button', { name: `Details for ${SEQUEL}`, exact: true })
    await press(why)
    await search.getByText('the name also says: messiah', { exact: true }).waitFor()
    await shot('search-releases', { fullPage: false })
    const sideways = await search.evaluate((node) =>
      [node, ...node.querySelectorAll('*')].some(
        (one) => ['auto', 'scroll'].includes(getComputedStyle(one).overflowX) && one.scrollWidth > one.clientWidth + 1,
      ),
    )
    if (sideways) throw new Error('the releases scroll sideways inside the dialog')

    await press(grab)
    const download = search.getByRole('link', { name: `Open in Downloads: ${WANTED}`, exact: true })
    await download.waitFor()
    await page.waitForTimeout(300)
    if (!await download.evaluate((node) => node === document.activeElement)) lost.push('grabbing')
    if (client.added.join() !== WANTED) throw new Error(`the client was given ${client.added.join(' | ')}`)
    await shot('search-grabbed', { fullPage: false })
    await page.keyboard.press('Enter')
    await page.waitForURL((url) => url.pathname === '/queue')
    await page.getByRole('main').getByText(WANTED, { exact: false }).first().waitFor()
    await shot('queue')

    // What has been listened to, asked of a stubbed Audiobookshelf.
    await open(page, `${stack.solarr}/settings/media-servers`)
    await press(page.getByRole('button', { name: 'Add a media server', exact: true }))
    const connection = page.getByRole('dialog')
    await press(connection.getByRole('button', { name: 'Audiobookshelf', exact: true }))
    await connection.getByRole('textbox', { name: 'Name', exact: true }).fill('Verify Shelf')
    await connection.getByRole('textbox', { name: 'Server URL', exact: true }).fill(shelf.url)
    await connection.getByLabel('API key', { exact: true }).fill(SHELF_KEY)
    const probed = page.waitForResponse((response) => response.url().endsWith('/media-servers/test'))
    await press(connection.getByRole('button', { name: 'Test', exact: true }))
    const probe = await (await probed).json()
    if (!probe.ok) throw new Error(`the Audiobookshelf test failed: ${probe.message}`)
    await shot('media-server', { fullPage: false })
    await press(connection.getByRole('button', { name: 'Save', exact: true }))
    await connection.waitFor({ state: 'hidden' })

    await open(page, `${stack.solarr}/cleanup`)
    await page.getByText(/every Audiobookshelf account/).first().waitFor()
    await press(page.getByRole('button', { name: 'Scan', exact: true }))
    // A row names who reads the book, which tells the two recordings apart.
    const candidate = page.getByRole('main').getByRole('link', { name: 'Dune (Full Cast)', exact: true })
    await candidate.waitFor()
    const kindFilter = page.getByRole('main').getByRole('button', { name: /Library/ })
    if (!await kindFilter.isVisible()) await press(page.getByRole('main').getByRole('button', { name: /^Filters/ }))
    await press(kindFilter)
    await press(page.getByRole('option', { name: 'Audiobooks', exact: true }))
    await page.waitForURL((url) => url.searchParams.get('preset') === 'audiobooks')
    await candidate.waitFor()
    // A phone folds the facts away, as it does for films.
    if (!phone) await page.getByRole('main').getByText(/Added to Audiobookshelf/).first().waitFor()
    const listened = `${SAGA} (Michael Kramer and others)`
    if (await page.getByRole('main').getByRole('link', { name: listened, exact: true }).count()) {
      throw new Error('a book that was listened to is offered for cleanup')
    }
    await shot('cleanup')

    // Every verdict, as the host holds them: books only, and why the rest are not candidates.
    const [scan] = (await send('GET', '/cleanup/scans')).scans
    const verdicts = (await send('GET', `/cleanup/candidates?scan_id=${scan.id}&status=all&limit=200`)).items
    if (verdicts.some((row) => row.preset !== 'audiobooks')) {
      throw new Error('an Audiobookshelf scan judged something other than books')
    }
    const held = titles.find((row) => row.title === 'Dune' && row.key !== wanted.key)
    for (const [key, status] of [[held.key, 'candidate'], [saga.key, 'watched'], [wanted.key, 'unmatched']]) {
      const row = verdicts.find((one) => one.target.key === key)
      if (row?.status !== status) throw new Error(`${key} is not ${status}: ${JSON.stringify(row)}`)
    }
    if (!shelf.methods.length || shelf.methods.some((method) => method !== 'GET')) {
      throw new Error(`Audiobookshelf was sent ${shelf.methods.join(', ')}`)
    }

    await press(candidate)
    await page.waitForURL((url) => decodeURIComponent(url.pathname) === `/library/audiobook/${held.key}`)
    await page.getByRole('main').getByText(/Dune \{Full Cast\}/).first().waitFor()
    await shot('cleanup-opened')

    if (errors.length > 0) throw new Error(`browser errors: ${errors.join(' | ')}`)
    if (lost.length > 0) throw new Error(`focus was lost after ${[...new Set(lost)].join(', ')}`)
    if (overflowing.length > 0) throw new Error(`pages overflow: ${overflowing.join(', ')}`)
    return { books: titles.length, phone, imported: true, incomplete: true, grabbed: WANTED, asked: indexer.asked, reviewed: verdicts.length }
  } finally {
    page.off('console', onConsole)
    page.off('pageerror', onPageError)
    audible.close()
    indexer.close()
    client.close()
    shelf.close()
  }
}
