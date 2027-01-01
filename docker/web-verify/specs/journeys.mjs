/**
 * The critical journeys, driven the way a person drives them.
 *
 * Every step here goes through the rendered page: a control is found by the
 * name a screen reader would announce, and what the host did is read back from
 * what the page says afterwards. Nothing in this file calls the native API to
 * make a journey succeed — the API is read only where the browser is asked to
 * confirm something the page does not itself display.
 */

import { readdirSync, rmSync, statSync } from 'node:fs'
import { join } from 'node:path'

const LONG = 120_000

/** The library the host writes into, as this container sees it. */
const LIBRARY = process.env.WEB_VERIFY_LIBRARY ?? '/library'

/** The controlled stack, as the browser container reaches it. */
export const stack = {
  fixture: process.env.FIXTURE_URL ?? 'http://fixture:9080',
  fixtureKey: process.env.FIXTURE_API_KEY ?? 'fixture-key',
  // Artwork alone is served over TLS: the host refuses a provider image over
  // plain HTTP, so this is what makes the fetch-and-cache path real here.
  fixtureTls: process.env.FIXTURE_TLS_URL ?? 'https://fixture:9443',
  qbittorrent: process.env.QBITTORRENT_URL ?? 'http://qbittorrent:8080',
  solarr: process.env.SOLARR_URL ?? 'http://solarr:8989',
  solarrKey: process.env.SOLARR_API_KEY ?? 'verify-key',
  // The browser signs in as an account (ADR-0054); the key only seeds and reads back.
  solarrUsername: process.env.SOLARR_USERNAME ?? 'verify-admin',
  solarrPassword: process.env.SOLARR_PASSWORD ?? 'verify-password',
  tmdbToken: process.env.FIXTURE_TMDB_TOKEN ?? 'fixture-tmdb-token',
  tvdbKey: process.env.FIXTURE_TVDB_API_KEY ?? 'fixture-tvdb-key',
}

/** The native API with the host's key, which a check's admin work goes through. */
export async function admin(method, path, body) {
  const answer = await fetch(`${stack.solarr}/api/v1${path}`, {
    method,
    headers: { 'X-Api-Key': stack.solarrKey, 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!answer.ok) throw new Error(`native ${method} ${path} answered ${answer.status}: ${await answer.text()}`)
  return answer.status === 204 ? null : answer.json()
}

export class JourneyError extends Error {}

function expect(condition, message) {
  if (!condition) throw new JourneyError(message)
}

/** A React Aria select: open it by its label, then choose by option name. */
async function choose(page, label, option, scope = page) {
  await scope.getByRole('button', { name: label }).first().click()
  // The listbox is portalled to the document, so the option is found on the
  // page even when the control that opened it was found inside a panel.
  await page.getByRole('option', { name: option, exact: true }).first().click()
}

/**
 * Tick a checkbox or radio the way the keyboard ticks it.
 *
 * React Aria renders the real control visually hidden behind its own box, so a
 * pointer click is aimed at something Playwright will not consider visible.
 * Focus and Space is what a person without a mouse does anyway.
 */
async function tick(control) {
  await control.focus()
  await control.press(' ')
}

async function seeText(page, text) {
  await page.getByText(text, { exact: false }).first().waitFor({ state: 'visible', timeout: LONG })
}

async function native(path) {
  const response = await fetch(`${stack.solarr}/api/v1${path}`, {
    headers: { 'X-Api-Key': stack.solarrKey },
  })
  if (!response.ok) throw new JourneyError(`native GET ${path} answered ${response.status}`)
  return response.json()
}

/** Every video file under a directory, deleted, and what was deleted. */
function removeVideos(root) {
  const removed = []
  const walk = (directory) => {
    for (const entry of readdirSync(directory)) {
      const path = join(directory, entry)
      if (statSync(path).isDirectory()) walk(path)
      else if (path.endsWith('.mkv')) {
        rmSync(path)
        removed.push(path)
      }
    }
  }
  walk(root)
  return removed
}

/** What one rendered image is pointing at, and whether it decoded. */
async function posterState(image) {
  return image.evaluate((node) => ({ src: node.getAttribute('src'), width: node.naturalWidth }))
}

/**
 * One rendered cover, decoded and served by the route it should be.
 *
 * The route is asserted beside the pixels: an image that decodes is not proof
 * of anything if it is the image from the page before it.
 *
 * Polled rather than awaited on `load`: an `<img>` whose `src` the client has
 * not set yet is already `complete`, and listening for an event that fired
 * before the listener existed waits forever. Both conditions are polled under
 * one deadline, because the wrong image decoding is not progress.
 */
async function decoded(page, title, route) {
  // Re-located every poll rather than held: a client-side navigation leaves
  // the previous page mounted for a moment, and its cover carries the same
  // accessible name as the one this is about to measure.
  const image = () => page.locator(`img[alt="${title}"]`).first()
  await image().waitFor({ state: 'visible', timeout: LONG })
  const deadline = Date.now() + 30_000
  let state = await posterState(image())
  while ((!route.test(state.src ?? '') || state.width === 0) && Date.now() < deadline) {
    await page.waitForTimeout(500)
    state = await posterState(image())
  }
  expect(route.test(state.src ?? ''), `the cover for ${title} came from ${state.src}, not ${route}`)
  expect(state.width > 0, `the cover for ${title} did not decode: ${JSON.stringify(state)}`)
  return state
}

export async function signIn(page) {
  await page.goto(`${stack.solarr}/`, { waitUntil: 'domcontentloaded' })
  const username = page.getByLabel('Username')
  const password = page.getByLabel('Password', { exact: true })
  const submit = page.getByRole('button', { name: 'Sign in', exact: true })
  await submit.waitFor({ state: 'visible', timeout: LONG })
  // The login form is server-rendered. A very fast browser can fill that HTML
  // before React attaches its input handler, leaving the visible fields filled
  // while the state-backed submit button stays disabled. Refill until the
  // hydrated form observes the values instead of waiting a minute on click.
  const deadline = Date.now() + 10_000
  do {
    await username.fill('')
    await username.fill(stack.solarrUsername)
    await password.fill('')
    await password.fill(stack.solarrPassword)
    if (await submit.isEnabled()) break
    await page.waitForTimeout(100)
  } while (Date.now() < deadline)
  if (!(await submit.isEnabled())) throw new Error('login form did not hydrate within 10000ms')
  await submit.click()
  // The root address opens the home: Discover or Library.
  await page.waitForURL(/\/(discover|library)(?:[?#]|$)/, { timeout: LONG })
  return { landed: page.url() }
}

/**
 * Configure: a root folder, a quality profile, and the three providers this
 * host has to talk to before anything can be acquired.
 */
export async function configure(page) {
  await page.goto(`${stack.solarr}/settings/media-management`, { waitUntil: 'domcontentloaded' })
  // The path is the folder; a name is an optional label shown beside it.
  await page.getByLabel('Path').fill('/library/movies')
  await page.getByLabel('Name').fill('Movies')
  await page.getByRole('button', { name: 'Add', exact: true }).click()
  await seeText(page, '/library/movies is now a root folder.')

  // Both media kinds are added from this UI, so both get a folder to be filed
  // under; one folder for everything would not say which is which. This one
  // stays unnamed, so it is offered by its path alone.
  await page.getByLabel('Path').fill('/library/shows')
  await page.getByRole('button', { name: 'Add', exact: true }).click()
  await seeText(page, '/library/shows is now a root folder.')

  await page.goto(`${stack.solarr}/settings/profiles`, { waitUntil: 'domcontentloaded' })
  await page.getByRole('button', { name: 'Add a profile' }).click()
  await page.getByLabel('Name', { exact: true }).fill('Web')
  // Exact: "Bluray-1080p Remux" is offered beside it. Ticked by keyboard, as
  // React Aria's own box covers the real input from a pointer.
  const bluray = page.getByRole('checkbox', { name: 'Bluray-1080p', exact: true })
  if (!(await bluray.isChecked())) await tick(bluray)
  expect(await bluray.isChecked(), 'Bluray-1080p did not tick')
  await choose(page, /Upgrade until/, 'Bluray-1080p')
  await page.getByRole('button', { name: 'Save profile' }).click()
  // The editor closes on a successful save, so the profile's own card in the
  // list is what says it was stored.
  await page
    .getByRole('list', { name: 'Configured quality profiles' })
    .getByRole('heading', { name: 'Web', exact: true })
    .first()
    .waitFor({ state: 'visible', timeout: LONG })

  const providers = [
    {
      // Fields are found by the words the form labels them with.
      fields: {
        'API read access token': stack.tmdbToken,
        'API URL': `${stack.fixture}/tmdb/3`,
        'Image URL': `${stack.fixtureTls}/images`,
        Timeout: '10',
      },
      add: 'Add a metadata source',
      key: 'fixture-tmdb',
      section: 'Metadata sources',
      name: 'Fixture TMDB',
      plugin: 'TMDB',
    },
    {
      fields: {
        'API key': stack.tvdbKey,
        'API URL': `${stack.fixture}/tvdb/v4`,
        Timeout: '10',
      },
      add: 'Add a metadata source',
      key: 'fixture-tvdb',
      section: 'Metadata sources',
      name: 'Fixture TVDB',
      plugin: 'TheTVDB',
    },
    {
      fields: { 'API key': stack.fixtureKey, URL: `${stack.fixture}/torznab` },
      add: 'Add an indexer',
      key: 'controlled-fixture',
      section: 'Indexers',
      name: 'Controlled fixture',
      plugin: 'Torznab',
    },
    {
      fields: { Password: 'solarr-tracer', 'Web UI URL': stack.qbittorrent, Username: 'admin' },
      add: 'Add a download client',
      key: 'qbittorrent',
      section: 'Download clients',
      name: 'qBittorrent',
      plugin: 'qBittorrent',
    },
  ]
  const tested = {}
  for (const provider of providers) {
    // Each plugin kind is its own Settings section, reached from the
    // landing page by the name Sonarr and Radarr give it.
    await page.goto(`${stack.solarr}/settings`, { waitUntil: 'domcontentloaded' })
    await page.getByRole('link', { name: new RegExp(`^${provider.section} `) }).click()
    // The page heading is the settings group; the section is the
    // current tab and its panel's heading.
    await page.getByRole('heading', { level: 2, name: provider.section, exact: true }).waitFor()
    await page.getByRole('button', { name: provider.add, exact: true }).click()
    // Everything below is asked of the editor rather than of the page: the
    // instance table beside it carries the same words in its column headings.
    // A kind with several plugins starts by picking one by its own name
    // (ADR-0065); the form then asks for what that plugin declares.
    const editor = page.getByRole('dialog')
    await editor
      .getByRole('list', { name: 'Installed plugins' })
      .getByRole('button', { name: provider.plugin, exact: true })
      .click()
    await editor.getByRole('heading', { name: `Add ${provider.plugin}`, exact: true }).waitFor()
    // The host keys the instance from its name; `key` below only
    // names the provider in this run's results.
    await editor.getByLabel('Name', { exact: true }).fill(provider.name)
    for (const [field, value] of Object.entries(provider.fields)) {
      await editor.getByLabel(field, { exact: true }).fill(value)
    }
    // The plugin's own probe, run from the page, before anything is stored.
    await editor.getByRole('button', { name: 'Test', exact: true }).click()
    await seeText(page, 'Reached it')
    tested[provider.key] = true
    await editor.getByRole('button', { name: 'Save', exact: true }).click()
    // Saved is done: the editor closes and the list carries the new row.
    await editor.waitFor({ state: 'hidden' })
    await page
      .getByTestId('provider-instances')
      .getByRole('button', { name: `Edit ${provider.name}`, exact: true })
      .waitFor({ state: 'visible', timeout: LONG })
  }
  // The one deliberate use of the old catch-all address: links and bookmarks
  // that still say /settings/providers?kind=... land on the kind's section.
  await page.goto(`${stack.solarr}/settings/providers?kind=download-client`, {
    waitUntil: 'domcontentloaded',
  })
  await page.waitForURL(`${stack.solarr}/settings/download-clients`)
  await page.getByRole('heading', { level: 2, name: 'Download clients', exact: true }).waitFor()
  // Sections that were merged or moved keep their old
  // addresses the same way.
  for (const [old, landing] of [
    ['/settings/root-folders', '/settings/media-management'],
    ['/settings/naming', '/settings/media-management'],
    ['/settings/search-sweep', '/settings/indexers'],
    ['/settings/parse', '/system/parse'],
    ['/settings/interface', '/preferences'],
  ]) {
    await page.goto(`${stack.solarr}${old}`, { waitUntil: 'domcontentloaded' })
    await page.waitForURL(`${stack.solarr}${landing}`)
  }
  // Configure Default add destinations for Discover operator intake.
  await page.goto(`${stack.solarr}/settings/general`, { waitUntil: 'domcontentloaded' })
  const defaults = page.locator('#requests')
  await defaults.getByRole('heading', { name: 'Default add destinations', exact: true }).waitFor()
  await choose(page, /Root folder for Movies/, 'Movies (/library/movies)', defaults)
  await choose(page, /Quality profile for Movies/, 'Web', defaults)
  await choose(page, /Root folder for TV/, '/library/shows', defaults)
  await choose(page, /Quality profile for TV/, 'Web', defaults)
  await defaults.getByRole('button', { name: 'Save request defaults', exact: true }).click()
  await seeText(page, 'Request defaults saved.')
  return {
    providers: Object.keys(tested),
    profile: 'web',
    rootFolders: ['/library/movies', '/library/shows'],
  }
}

/**
 * Add: one search on Discover, QuickInspect, and the compact Add modal.
 *
 * Operators add movies and TV from the single `/discover` Frontend surface,
 * picking the destination folder and profile inside the compact modal that
 * opens pre-filled from Default add destinations.
 */
export async function add(
  page,
  title = 'Blade Runner',
  rootFolder = 'Movies — /library/movies',
  kind = 'movie',
) {
  await page.goto(`${stack.solarr}/discover?kind=${kind}`, { waitUntil: 'domcontentloaded' })
  await page.getByRole('searchbox', { name: 'Search', exact: true }).fill(title)
  await page.locator('main').getByRole('button', { name: 'Search', exact: true }).click()
  await page
    .getByTestId('request-search-results')
    .getByRole('button', { name: new RegExp(title) })
    .first()
    .click({ timeout: LONG })
  const inspect = page.getByRole('dialog')
  await inspect.waitFor({ state: 'visible', timeout: LONG })

  // The candidate's cover, still on Discover: served through the Frontend
  // artwork route before anything is added to the library.
  const candidate = await decoded(page, title, /\/api\/v1\/requests\/titles\//)

  if (kind === 'series') {
    const chooseSeasons = inspect.getByRole('link', { name: 'Choose seasons', exact: true })
    if ((await chooseSeasons.count()) > 0) {
      await chooseSeasons.click()
    } else {
      await inspect.getByRole('link', { name: /Full page|Episodes & info/ }).click()
    }
    await page.waitForURL(/\/discover\/series\//, { timeout: LONG })
    await page.getByRole('checkbox', { name: 'Include Season 1 in request', exact: true }).focus()
    await page.keyboard.press(' ')
    await page.getByRole('button', { name: 'Add Season 1', exact: true }).click()
  } else {
    await inspect.getByRole('button', { name: 'Add movie', exact: true }).click()
  }

  const modal = page.getByRole('dialog').filter({ has: page.getByRole('button', { name: /Root folder/ }) })
  await modal.waitFor({ state: 'visible', timeout: LONG })
  // A root folder is offered by its name beside its path, or its path alone.
  await choose(page, /Root folder/, rootFolder, modal)
  await choose(page, /Quality profile/, 'Web', modal)
  await modal.getByRole('button', { name: kind === 'series' ? 'Add Season 1' : 'Add movie', exact: true }).click()
  await modal.waitFor({ state: 'hidden', timeout: LONG })
  await seeText(page, kind === 'series' ? `Added 1 season of ${title}.` : `Added ${title}.`)

  await page.getByRole('link', { name: 'Open in Library', exact: true }).first().click()
  // Waited for by URL rather than by heading so the cover measured belongs to
  // the library title page.
  await page.waitForURL(/\/library\/[^/]+\/[^/]+$/, { timeout: LONG })
  await page.getByRole('heading', { name: title, exact: false }).first().waitFor({
    timeout: LONG,
  })
  // The cover the host fetched from the provider and now serves itself
  // (ADR-0038), asked of the rendered image rather than of the route: a
  // decoded image has a natural width, a broken one does not.
  const artwork = await decoded(page, title, /\/api\/v1\/library\/.*\/poster$/)
  return { artwork, candidate, target: new URL(page.url()).pathname, title }
}

/** Choose an item to search for; null for a one-item title, which has no choice. */
async function chooseItem(page, item) {
  if (item === null) {
    await page.getByRole('button', { name: 'Search', exact: true }).waitFor({ timeout: LONG })
    return
  }
  const chosen = page.getByRole('checkbox', { name: item }).first()
  await chosen.waitFor({ state: 'attached', timeout: LONG })
  await tick(chosen)
}

/**
 * Search: what the host would consider, shown before anything is grabbed.
 *
 * ``item`` names the item to search for. A movie has one edition and the
 * default finds it; a series has episodes, and which one matters — the
 * fixture's decoy is built by moving the wanted episode's number, so asking
 * for a different episode would return two releases nobody can tell apart.
 */
export async function search(page, target, item = null) {
  await page.goto(`${stack.solarr}${target}`, { waitUntil: 'domcontentloaded' })
  await chooseItem(page, item)
  await page.getByRole('button', { name: 'Search by hand' }).click()
  const tableRows = page.getByRole('row')
  await page.getByRole('region', { name: /^Releases found/ }).waitFor({ timeout: LONG })
  // Releases for other titles, such as the decoy, wait behind a counted
  // disclosure below this title's own.
  const foreign = page.getByRole('button', { name: /^\d+ releases? for (?:another title|other titles)/ })
  if (await foreign.count() > 0 && (await foreign.first().getAttribute('aria-expanded')) !== 'true') {
    await foreign.first().click()
  }
  const titles = await page.locator('button[aria-label^="Grab "]').evaluateAll((buttons) =>
    buttons.map((button) => ({
      grabbable: !button.hasAttribute('disabled'),
      title: (button.getAttribute('aria-label') ?? '').slice('Grab '.length),
    })),
  )
  expect(titles.length >= 2, `the fixture feed should offer a decoy and a match: ${JSON.stringify(titles)}`)
  expect(
    titles.some((entry) => !entry.grabbable),
    `the decoy release must not be grabbable: ${JSON.stringify(titles)}`,
  )
  return { candidates: titles, tableRows: await tableRows.count() }
}

/**
 * A provider-backed automatic search survives navigation and reload, is
 * cancelled from another tab, then completes once when deliberately retried.
 */
export async function durableSearch(page, target, item = null) {
  const targetDetail = await native(target)
  const viewport = process.env.WEB_VERIFY_VIEWPORT ?? 'desktop'
  let submissions = 0
  let lostFirstResponse = false
  const countSubmission = (request) => {
    if (request.method() === 'POST' && request.url().includes('/api/v1/search-operations')) {
      submissions += 1
    }
  }
  const loseFirstResponse = async (route) => {
    if (route.request().method() !== 'POST' || lostFirstResponse) {
      await route.continue()
      return
    }
    lostFirstResponse = true
    await route.fetch()
    await route.abort('connectionfailed')
  }
  const refuseStatus = async (route) => {
    if (route.request().method() === 'GET') {
      await route.abort('connectionfailed')
      return
    }
    await route.continue()
  }
  page.on('request', countSubmission)
  await page.route('**/api/v1/search-operations', loseFirstResponse)
  try {
    await page.goto(`${stack.solarr}${target}`, { waitUntil: 'domcontentloaded' })
    await chooseItem(page, item)
    await page.getByRole('button', { name: 'Search', exact: true }).click()
    await page.getByText(/^(Waiting to search|Searching)$/).first().waitFor({ timeout: LONG })
    await page.unroute('**/api/v1/search-operations', loseFirstResponse)

    await page.goto(`${stack.solarr}/wanted`, { waitUntil: 'domcontentloaded' })
    await page.goto(`${stack.solarr}${target}`, { waitUntil: 'domcontentloaded' })
    await page.reload({ waitUntil: 'domcontentloaded' })
    await page.getByRole('button', { name: 'Cancel search' }).waitFor({ timeout: LONG })
    // The operation is recovered from the host; the local selection is not.
    // Asked of the checkbox rather than of the "No items chosen" count line,
    // which a single-item target (the movie here) does not render.
    if (item !== null) {
      const reloaded = page.getByRole('checkbox', { name: item }).first()
      await reloaded.waitFor({ state: 'attached', timeout: LONG })
      expect(!(await reloaded.isChecked()), 'the item selection survived a reload')
    }
    await page.screenshot({ fullPage: true, path: `/work/out/bug01-active-${viewport}.png` })

    const other = await page.context().newPage()
    await other.goto(`${stack.solarr}${target}`, { waitUntil: 'domcontentloaded' })
    await other.getByRole('button', { name: 'Cancel search' }).click()
    await seeText(other, 'Search cancelled')
    await other.close()

    // The original tab learns the cross-tab cancellation from focus recovery.
    await page.bringToFront()
    await seeText(page, 'Search cancelled')
    await chooseItem(page, item)
    await page.getByRole('button', { name: 'Search', exact: true }).click()
    await page.getByText(/^(Waiting to search|Searching)$/).first().waitFor({ timeout: LONG })

    // Completion happens while this page is away. Wanted uses one bounded
    // target batch read and recovers the same operation without local
    // selection, and watches it finish.
    await page.goto(`${stack.solarr}/wanted`, { waitUntil: 'domcontentloaded' })
    await seeText(page, 'Download started')
    // What a reload recovers is the host's record and the download it
    // started, not the finished row: the status panel shows a finished search
    // only to the view that watched it finish. So the durable outcome
    // is asked of the Downloads page, where a person looks for a download.
    const finished = (
      await native(`/search-operations?target=${encodeURIComponent(targetDetail.target)}&limit=20`)
    ).find((operation) => operation.outcome === 'started')
    expect(finished?.acquisition, 'the watched search left no acquisition behind')
    await page.reload({ waitUntil: 'domcontentloaded' })
    await page.goto(`${stack.solarr}/queue`, { waitUntil: 'domcontentloaded' })
    await page
      .locator(`[data-acquisition="${finished.acquisition}"]`)
      .waitFor({ state: 'attached', timeout: LONG })
    await page.goto(`${stack.solarr}${target}`, { waitUntil: 'domcontentloaded' })
    await page.reload({ waitUntil: 'domcontentloaded' })
    await page.getByRole('button', { name: 'Search', exact: true }).waitFor({ timeout: LONG })
    expect(
      (await page.getByRole('button', { name: 'Cancel search' }).count()) === 0,
      'a finished search still offered Cancel after reload',
    )
    await page.screenshot({ fullPage: true, path: `/work/out/bug01-restored-${viewport}.png` })

    // A deliberate status-read transport fault leaves the last-known operation
    // visible and keeps a newly selected automatic search gated. It never
    // intercepts the POST surface and must not add another submission.
    await page.route('**/api/v1/search-operations?*', refuseStatus)
    await page.reload({ waitUntil: 'domcontentloaded' })
    await seeText(page, 'Automatic search status unavailable')
    await chooseItem(page, item)
    expect(
      !(await page.getByRole('button', { name: 'Search', exact: true }).isEnabled()),
      'automatic Search remained enabled while host status was unavailable',
    )
    await page.screenshot({
      fullPage: true,
      path: `/work/out/bug01-status-unavailable-${viewport}.png`,
    })
    await page.unroute('**/api/v1/search-operations?*', refuseStatus)

    expect(submissions === 2, `automatic search submitted ${submissions} times, expected cancel + retry`)
    expect(lostFirstResponse, 'the controlled lost-response fault did not run')
    const operations = await native(
      `/search-operations?target=${encodeURIComponent(targetDetail.target)}&limit=20`,
    )
    const cancelled = operations.find((operation) => operation.outcome === 'cancelled')
    const completed = operations.find((operation) => operation.outcome === 'started')
    expect(cancelled !== undefined, `cancelled operation was not durable: ${JSON.stringify(operations)}`)
    expect(completed?.acquisition, `completed operation has no acquisition: ${JSON.stringify(operations)}`)
    return {
      cancelled: cancelled.id,
      completed: completed.id,
      submissions,
      statusFailureBlocked: true,
      acquisition: completed.acquisition,
    }
  } finally {
    await page.unroute('**/api/v1/search-operations?*', refuseStatus)
    await page.unroute('**/api/v1/search-operations', loseFirstResponse)
    page.off('request', countSubmission)
  }
}

/** Grab: the one release the profile accepted, sent to the download client. */
export async function grab(page) {
  const grabbable = page.locator('button[aria-label^="Grab "]:not([disabled])').first()
  const title = (await grabbable.getAttribute('aria-label')).slice('Grab '.length)
  await grabbable.click()
  await seeText(page, 'Downloading')
  return { release: title }
}

/**
 * Ask the queue to import whatever it is holding, if it is offering to.
 *
 * This journey imports explicitly from the queue, which is what its Import
 * control is for. `isVisible` alone is a snapshot, so the control is waited
 * for first — a queue that has not rendered yet is not a queue with nothing
 * to import.
 */
async function nudgeImport(page) {
  await page.goto(`${stack.solarr}/queue`, { waitUntil: 'domcontentloaded' })
  const control = page.locator('[data-acquisition]').getByRole('button', { name: /^Import / }).first()
  await control.waitFor({ state: 'visible', timeout: 30_000 }).catch(() => {})
  if (!(await control.isEnabled().catch(() => false))) return false
  await control.click()
  // The outcome line, not the bare word: the state filter beside it carries
  // "Imported" as one of its options, which is text a person cannot see. Any
  // state is a real answer — a transfer that has not finished is told to wait,
  // not treated as a failure — so what is returned is whether it imported.
  const outcome = page.getByText(/^(Imported|Downloading|Failed): /).first()
  await outcome.waitFor({ state: 'visible', timeout: 60_000 }).catch(() => {})
  const said = (await outcome.textContent().catch(() => '')) ?? ''
  return said.trim().startsWith('Imported: ')
}

/**
 * Nudge the queue until the target holds a file, and say what the page said.
 *
 * The host imports when it is told to and the transfer takes as long as it
 * takes, so both the asking and the waiting belong to whoever is watching —
 * which is this, for the first import and for the re-acquisition alike.
 */
async function untilFiled(page, target, lost) {
  const deadline = Date.now() + 300_000
  let asked = 0
  while (Date.now() < deadline) {
    if (await nudgeImport(page)) asked += 1
    await page.goto(`${stack.solarr}${target}`, { waitUntil: 'domcontentloaded' })
    // A title that is its one item has a File section; others count theirs.
    const counts = page.getByText(/^\d+ of \d+ with files$/).first()
    const file = page.getByRole('region', { name: 'File', exact: true })
    await counts.or(file).first().waitFor({ timeout: LONG })
    if (await file.isVisible()) {
      if (await file.getByRole('button', { name: /^Remove file: / }).isVisible()) {
        return { asked, summary: 'has a file' }
      }
    } else {
      const summary = (await counts.textContent()).trim()
      if (Number(summary.split(' ')[0]) > 0) return { asked, summary }
    }
    await page.waitForTimeout(5_000)
  }
  throw new JourneyError(lost)
}

/**
 * Import: the transfer finishes and the file lands under the target.
 *
 * Driven from the queue, because that is where a person watching a transfer
 * is. The assertion is what the target says afterwards: an item that had no
 * file has one.
 */
export async function importDownload(page, target) {
  const filed = await untilFiled(
    page,
    target,
    'the grabbed release never became a file under the target',
  )
  return { ...filed, imported: true }
}

export async function recover(page, target) {
  // The failure this journey recovers from: the file is gone. A disk that lost
  // it, a restore that missed it, a person who deleted it — from the host's
  // side they are the same event, and none of them are things a button in this
  // UI does. Everything after this line is done through the page.
  const lost = removeVideos(LIBRARY)
  if (lost.length === 0) throw new JourneyError(`no imported file under ${LIBRARY} to lose`)

  await page.goto(`${stack.solarr}${target}`, { waitUntil: 'domcontentloaded' })
  // A film is its one item: a File section, and the header's own search.
  const file = page.getByRole('region', { name: 'File', exact: true })
  const remove = file.getByRole('button', { name: /^Remove file: / })
  await remove.click({ timeout: LONG })
  await page.getByRole('button', { name: 'Remove it' }).click()
  await remove.waitFor({ state: 'detached', timeout: LONG })

  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await seeText(page, 'Download started')

  const filed = await untilFiled(page, target, 'the forgotten file was never re-acquired')
  // The host's own record of what it just did, read where a person reads it.
  await page.goto(`${stack.solarr}/history`, { waitUntil: 'domcontentloaded' })
  await page
    .getByRole('region', { name: 'What happened to each download' })
    .getByText('Imported', { exact: true })
    .first()
    .waitFor({ state: 'visible', timeout: LONG })
  return { lost, recovered: true, summary: filed.summary }
}
