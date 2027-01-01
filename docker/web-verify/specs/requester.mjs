/**
 * The Requester role through the browser: the four things a Requester sees, and
 * the three places an admin meets the role. The household they run against is
 * built by requester-fixture.mjs; each check signs in as who it needs.
 *
 * Pictures are for a person to look at; what a picture cannot settle is asserted.
 * Every picture is also checked for sideways scroll and serious axe findings.
 */

import { admin, stack } from './journeys.mjs'
import { fatalFindings, open, overflowWidth } from './quality.mjs'
import {
  book,
  household,
  movie,
  PASSWORD,
  sessionOf,
  show,
  titlePath,
  DIRECTOR_NAME,
  PERSON_ID,
  PERSON_NAME,
  TRAILER_ID,
  UNAVAILABLE_ID,
  UNAVAILABLE_READ,
  UNAVAILABLE_TERM,
  UNLISTED_SHOW,
} from './requester-fixture.mjs'

/** What the browser logs for what these checks provoke, and for nothing else. */
const EXPECTED = [
  { status: 503, at: UNAVAILABLE_READ },
  { status: 409, at: /\/api\/v1\/requests$/ },
]

function fail(message) {
  throw new Error(message)
}

/**
 * One check's page: signed in as `who`, its pictures and keys, and at the end
 * no unexpected browser error and nothing wider than the screen. The page is
 * handed back where it was and signed in as it came, for the checks that follow.
 */
async function journey(page, outDirectory, who, body) {
  const world = await household(page)
  const size = page.viewportSize()
  const phone = size.width < 640
  const errors = []
  const overflowing = []
  const onConsole = (message) => {
    if (message.type() !== 'error') return
    const at = message.location().url
    if (EXPECTED.some((one) => message.text().includes(`status of ${one.status}`) && one.at.test(at))) return
    // Every load logs the Content Security Policy refusing one inline script.
    if (message.text().startsWith('Executing inline script violates')) return
    errors.push(`${message.text()} (${at})`)
  }
  const onPageError = (error) => errors.push(String(error))

  const tools = {
    page,
    phone,
    world,
    main: page.getByRole('main'),
    async signIn(username) {
      // The last page polls; it must be gone before its session is.
      await page.goto('about:blank')
      await page.context().clearCookies()
      const answer = await page.request.post(`${stack.solarr}/api/v1/session`, {
        data: { username, password: PASSWORD },
        headers: { Origin: stack.solarr },
      })
      if (!answer.ok()) fail(`${username} could not sign in: ${answer.status()}`)
    },
    async go(path) {
      await open(page, `${stack.solarr}${path}`)
    },
    async press(control, key = 'Enter') {
      await control.focus()
      await page.keyboard.press(key)
    },
    async focused(control, after) {
      await page.waitForFunction((node) => node === document.activeElement, await control.elementHandle(), { timeout: 5000 })
        .catch(() => fail(`focus is not where it belongs after ${after}`))
    },
    /**
     * A picture of the whole page as it stands. A wide window scrolls the page
     * column and a phone the document; either way the window is made as tall
     * as the content.
     */
    async shot(name) {
      await page.mouse.move(0, 0)
      // Toasts and pending marks settle before a picture.
      await page.waitForTimeout(400)
      // An open dialog or drawer is the subject, not the page behind it.
      const extra = await page.evaluate(() => {
        const dialog = document.querySelector('[role="dialog"]')
        const within = (node) => dialog
          ? dialog.contains(node) || node.contains(dialog)
          : node.closest('main') || node.querySelector('main')
        return Math.max(
          0,
          dialog ? 0 : document.documentElement.scrollHeight - innerHeight,
          ...[...document.querySelectorAll('*')]
            .filter((node) => within(node) && ['auto', 'scroll'].includes(getComputedStyle(node).overflowY))
            .map((node) => node.scrollHeight - node.clientHeight),
        )
      })
      if (extra > 0) await page.setViewportSize({ width: size.width, height: size.height + extra + 24 })
      await page.waitForTimeout(200)
      const wide = await overflowWidth(page)
      if (wide > 0) overflowing.push(`${name} by ${wide}px`)
      const findings = []
      for (const found of await fatalFindings(page)) {
        // React Aria's announcer, hidden, keeps for a few seconds a message
        // naming a button that has since gone; no page can reach it.
        const announced = found.id === 'role-img-alt' && await page.evaluate(
          (selectors) => selectors.every((one) => document.querySelector(one)?.closest('[data-live-announcer]')),
          found.nodes,
        )
        if (!announced) findings.push(found)
      }
      if (findings.length > 0) fail(`axe on ${name}: ${JSON.stringify(findings)}`)
      await page.screenshot({ path: `${outDirectory}/requester-${name}.png`, animations: 'disabled' })
      if (extra > 0) await page.setViewportSize(size)
    },
    /** The navigation's link names; on a phone it is behind Sections. */
    async menu(picture) {
      const trigger = page.getByRole('button', { name: 'Sections', exact: true })
      if (phone) await tools.press(trigger)
      const nav = page.getByRole('navigation', { name: 'Sections', exact: true })
      await nav.waitFor()
      const names = (await nav.getByRole('link').allInnerTexts()).map((name) => name.trim()).filter(Boolean)
      if (picture) await tools.shot(picture)
      if (phone) {
        await page.keyboard.press('Escape')
        await nav.waitFor({ state: 'hidden' })
      }
      return names
    },
  }

  const came = { at: page.url(), cookies: await page.context().cookies() }
  page.on('console', onConsole)
  page.on('pageerror', onPageError)
  try {
    await tools.signIn(who)
    const result = await body(tools)
    if (errors.length > 0) fail(`browser errors: ${errors.join(' | ')}`)
    if (overflowing.length > 0) fail(`pages overflow: ${overflowing.join(', ')}`)
    return { ...result, phone }
  } finally {
    page.off('console', onConsole)
    page.off('pageerror', onPageError)
    await page.goto('about:blank')
    await page.context().clearCookies()
    await page.context().addCookies(came.cookies)
    await page.setViewportSize(size)
    await page.goto(came.at)
  }
}

/** What the household's state makes of each of sam's requests. */
const STATUSES = [
  ['The Lighthouse Keeper', 'Available'],
  ['Morning Coast', 'Available so far', 'Season 2'],
  ['Morning Coast', 'Partly available', 'Season 1'],
  ['Tidewater', 'Not found yet', 'Season 3'],
  ['The Salt Road', 'Not found yet'],
  ['Paper Harbour', 'Not found yet'],
  ['Second Summer', /^Not out yet · /],
  ['Night Ferry', 'Downloading'],
  ['The Quiet Orchard', 'On hold · Ask your admin.'],
  ['Glass Meridian', 'Removed'],
  ['Copper Valley', 'Searching'],
]

/** The start page: the menu, the feeds, every status, the search and its marks, preferences. */
export function requests(page, outDirectory) {
  return journey(page, outDirectory, 'sam', async ({ focused, go, main, menu, phone, press, shot, world }) => {
    await go('/')
    await page.waitForURL((url) => url.pathname === '/discover')
    if (await page.locator('header').getByText('Requests', { exact: true }).count() > 0) {
      fail('the Frontend header shows a Requests pill')
    }
    const links = await menu('menu')
    if (
      links
        .filter((name) => !/Solarr/.test(name))
        .map((name) => name.replace(/\s+\d+$/, ''))
        .join() !== 'Discover,My requests,Calendar'
    ) {
      fail(`a Requester's menu offers ${links.join(', ')}`)
    }
    const openMyRequests = async () => {
      if (phone) await press(page.getByRole('button', { name: 'Sections', exact: true }))
      await press(
        page
          .getByRole('navigation', { name: 'Sections', exact: true })
          .getByRole('link', { name: /^My requests/ }),
      )
    }
    if (await page.getByTestId('shell-search').count() > 0) fail('a Requester is offered the quick search')

    const box = await main.getByRole('searchbox', { name: 'Search', exact: true }).boundingBox()
    if (box.width < 200) fail(`the search field is ${Math.round(box.width)}px wide`)

    // A search that is still running, for as long as its indexer keeps it waiting.
    world.newznab.hold('Copper Valley')
    const list = page.getByTestId('my-requests-list')
    try {
      const sam = await sessionOf('sam')
      await sam('POST', '/requests', movie('copper'))
      await world.until('the running search', async () =>
        (await world.mine()).some((row) => row.status === 'searching'))
      await go('/discover')
      await openMyRequests()
      await list.waitFor()
      /** The row of one title, or of one season of it: a table row, on a phone a card. */
      const row = (title, part) => {
        const titled = list.locator('tr, li[data-row-key]')
          .filter({ has: page.getByRole('link', { name: new RegExp(`^${title} \\(`) }) })
        return part ? titled.filter({ has: page.getByText(part) }) : titled
      }
      for (const [title, status, part] of STATUSES) {
        await row(title, part).getByText(status, { exact: typeof status === 'string' }).waitFor()
      }
      if (await row('Lantern Street').count() > 0) fail("sam's list shows what robin asked for")
      if (phone) {
        // Swiped to the next status, its list opens and the search and tabs stay put.
        await page.getByTestId('swipe-pager').evaluate((pager) => {
          window.scrollTo(0, 400)
          pager.scrollLeft = pager.clientWidth
        })
        await page.getByRole('tab', { name: 'In progress', exact: true, selected: true }).waitFor()
        await row('Night Ferry').waitFor()
        if (await row('Glass Meridian').count() > 0) fail('a swipe left the removed title among those in progress')
        await press(page.getByRole('tab', { name: 'In progress', exact: true }), 'Home')
        await row('Glass Meridian').waitFor()
      }
      await shot('my-requests')
    } finally {
      world.newznab.release()
    }

    // The feed, its marks, and another feed by keyboard.
    await go('/discover')
    const feed = page.getByTestId('discovery-grid').first()
    const card = (within, title) => within.getByRole('button', { name: new RegExp(title) })
    await card(feed, 'Night Ferry').getByText('Downloading', { exact: true }).waitFor()
    await page.getByTestId('requests-quota').getByText(/movies left this week/).waitFor()
    const discoverTabs = await page
      .locator('[role="tablist"][aria-label="Media type"]')
      .evaluate((el) => ({
        overflowY: getComputedStyle(el).overflowY,
        scrollHeight: el.scrollHeight,
        clientHeight: el.clientHeight,
      }))
    if (discoverTabs.overflowY !== 'hidden' || discoverTabs.scrollHeight > discoverTabs.clientHeight) {
      fail(`Discover Media type tablist overflows vertically: ${JSON.stringify(discoverTabs)}`)
    }
    await shot('start')
    if (phone) {
      // Scrolled, the search stays under the top bar and the feed tabs under the search.
      const stuck = await page.getByTestId('discovery-bar').evaluate((bar) => {
        window.scrollTo(0, 700)
        const box = (node) => node.getBoundingClientRect()
        return {
          scrolled: window.scrollY,
          underTop: box(bar).top - box(document.querySelector('header')).bottom,
          tabsUnder: box(document.querySelector('[role="tablist"][aria-label="Feed"]')).top - box(bar).bottom,
        }
      })
      if (stuck.scrolled < 300 || Math.abs(stuck.underTop) > 1 || stuck.tabsUnder < 0 || stuck.tabsUnder > 16) {
        fail(`the search or the feed tabs do not stay at the top: ${JSON.stringify(stuck)}`)
      }
      // Typing in it leaves the page where it is.
      const field = page.getByTestId('discovery-bar').getByRole('searchbox')
      // Pressed where it is: the locator's own click scrolls first.
      const at = await field.boundingBox()
      await page.mouse.click(at.x + at.width / 2, at.y + at.height / 2)
      const before = await page.evaluate(() => window.scrollY)
      await page.keyboard.type('dune', { delay: 60 })
      await page.waitForTimeout(200)
      const after = await page.evaluate(() => window.scrollY)
      if (await field.inputValue() !== 'dune') fail('the stuck search field did not take the typing')
      if (Math.abs(before - stuck.scrolled) > 1 || after !== before) fail(`typing a search moves the page: ${stuck.scrolled}, ${before}, ${after}`)
      await field.fill('')
      await field.blur()
      // Swiped in from far down the open feed, the next one starts under the tabs.
      const gap = await page.getByTestId('swipe-pager').evaluate((pager) => new Promise((resolve) => {
        window.scrollTo(0, 700)
        pager.style.scrollSnapType = 'none'
        pager.addEventListener('scroll', () => {
          const first = pager.children[1].querySelector('[data-testid="discovery-grid"]')
          const tabs = document.querySelector('[role="tablist"][aria-label="Feed"]')
          resolve({ gap: first.getBoundingClientRect().top - tabs.getBoundingClientRect().bottom, scrolled: window.scrollY })
          pager.style.scrollSnapType = ''
        }, { once: true })
        pager.scrollLeft = pager.clientWidth * 0.4
      }))
      if (gap.scrolled < 300 || gap.gap < 0 || gap.gap > 40) fail(`a swiped-in feed does not start under the tabs: ${JSON.stringify(gap)}`)
      await go('/discover')
    }
    await press(main.getByRole(phone ? 'tab' : 'radio', { name: 'Trending', exact: true }), 'ArrowRight')
    await page.waitForURL((url) => url.searchParams.get('feed') === 'popular')
    await press(main.getByRole(phone ? 'tab' : 'radio', { name: 'Popular', exact: true }), 'ArrowRight')
    await page.waitForURL((url) => url.searchParams.get('feed') === 'upcoming')
    await card(phone ? page.getByRole('tabpanel', { name: 'Coming soon' }) : feed, 'Second Summer').waitFor()
    await go('/discover')

    const term = main.getByRole('searchbox', { name: 'Search', exact: true })
    const results = page.getByTestId('request-search-results')
    /** A result's row, and the marks on it. */
    const marks = async (title) => {
      const row = results.getByRole('listitem').filter({ has: page.getByRole('button', { name: new RegExp(title) }) })
      await row.waitFor()
      return (await row.innerText()).match(/Available so far|Partly available|Available/g) ?? []
    }
    const search = async (words) => {
      await term.fill(words)
      await press(term)
    }
    await search('harbour')
    if ((await marks('Harbour at Dawn')).join() !== 'Available') fail('a held film is not marked Available')
    for (const title of ['Harbour Lights', 'Paper Harbour']) {
      if ((await marks(title)).length > 0) fail(`${title} is marked though it has no file`)
    }
    await shot('search-movies')

    // The search is in the address: it is there again after a result, both by
    // the browser's Back and by the page's own way back, and after a reload.
    const searched = async (after) => {
      await page.waitForURL((url) => url.pathname === '/discover' && url.searchParams.get('query') === 'harbour')
      if ((await marks('Harbour at Dawn')).join() !== 'Available') fail(`the results are gone after ${after}`)
      if (await term.inputValue() !== 'harbour') fail(`the search field is empty after ${after}`)
    }
    for (const [after, back] of [
      ["the browser's Back", () => page.goBack()],
      ['Back to results', () => press(main.getByRole('link', { name: 'Back to results', exact: true }))],
    ]) {
      await press(results.getByRole('button', { name: /Harbour at Dawn/ }))
      const fullPage = page.getByRole('link', { name: /^Full (page|details)/ })
      await fullPage.waitFor()
      if (after === "the browser's Back") {
        await shot('inspect')
        await page.keyboard.press('Escape')
        await fullPage.waitFor({ state: 'detached' })
        await focused(results.getByRole('button', { name: /Harbour at Dawn/ }), 'closing the inspector')
        await press(results.getByRole('button', { name: /Harbour at Dawn/ }))
      }
      await press(fullPage)
      await page.waitForURL((url) => url.pathname === titlePath(movie('dawn')))
      await main.getByRole('heading', { level: 1, name: /^Harbour at Dawn/ }).waitFor()
      await back()
      await searched(after)
    }
    await page.reload()
    await searched('a reload')

    // Switch media types via the single-select underline tabs while keeping the
    // active search query; no "All" tab or multi-select popover exists on Discover.
    const mediaTabs = main.getByRole('tablist', { name: 'Media type' })
    if (await mediaTabs.getByRole('tab', { name: 'All', exact: true }).count() > 0) {
      fail('Discover media type tabs offer All')
    }
    await press(mediaTabs.getByRole('tab', { name: 'Movies', exact: true }), 'ArrowRight')
    await focused(mediaTabs.getByRole('tab', { name: 'TV', exact: true }), 'ArrowRight on Media type tabs')
    if (await mediaTabs.getByRole('tab', { name: 'Movies', exact: true }).getAttribute('aria-selected') !== 'true') {
      fail('ArrowRight activated TV before pressing Space (manual activation broken)')
    }
    await page.keyboard.press('Space')
    await page.waitForURL(
      (url) => url.searchParams.get('kind') === 'series' && url.searchParams.get('query') === 'harbour',
    )
    if (await mediaTabs.getByRole('tab', { name: 'TV', exact: true }).getAttribute('aria-selected') !== 'true') {
      fail('TV tab did not become selected')
    }
    if (phone) {
      const toggle = page.getByTestId('discovery-bar').getByRole('button', { name: 'Hide available', exact: true })
      await press(toggle)
      await page.waitForURL((url) => url.searchParams.get('hideAvailable') === 'true')
      await press(toggle)
      await page.waitForURL((url) => !url.searchParams.has('hideAvailable'))
    }
    await shot('switch-kind-tv')
    await main.getByText(/seasons? left this week$/).waitFor()
    await search('tide')
    if ((await marks('Tidewater')).join() !== 'Partly available') fail('Tidewater is not Partly available')
    if ((await marks('High Tide House')).join() !== 'Available') fail('High Tide House is not Available')
    if ((await marks('Tide Tables')).length > 0) fail('a series that is not held is marked')
    await shot('search-tv')

    // Switching to Audiobooks updates the search placeholder and lists audiobooks.
    await press(mediaTabs.getByRole('tab', { name: 'Audiobooks', exact: true }))
    await page.waitForURL((url) => url.searchParams.get('kind') === 'audiobook')
    await press(main.getByRole('button', { name: 'Clear search', exact: true }))
    await card(page.getByTestId('discovery-grid').first(), 'The Salt Road').waitFor()
    if (await main.getByRole('searchbox', { name: 'Search', exact: true }).getAttribute('placeholder') !== 'Search audiobooks…') {
      fail('Audiobooks search placeholder did not adapt')
    }
    await shot('audiobooks')
    await press(mediaTabs.getByRole('tab', { name: 'TV', exact: true }))
    await page.waitForURL((url) => url.searchParams.get('kind') === 'series')

    await search(UNAVAILABLE_TERM)
    await main.getByText('The metadata source is unavailable right now. Try again later.', { exact: true }).waitFor()
    await shot('search-unavailable')

    // Back to the feed via the search clear button, and from my requests into a title, by keyboard.
    await press(main.getByRole('button', { name: 'Clear search', exact: true }))
    await focused(phone ? main.getByRole('tab', { name: 'Trending', exact: true }) : term, 'going back to discovery')
    await openMyRequests()
    await list.waitFor()
    const first = list.getByRole('link', { name: /^The Lighthouse Keeper/ })
    await press(first)
    await page.waitForURL((url) => url.pathname === titlePath(movie('lighthouse')))

    await go('/preferences')
    await main.getByRole('region', { name: 'Appearance' }).waitFor()
    for (const absent of ['Start page', 'Notices']) {
      if (await main.getByText(absent, { exact: true }).count() > 0) fail(`a Requester is offered ${absent}`)
    }
    await shot('preferences')
    return { statuses: STATUSES.length, links }
  })
}

/** Title pages: what can be requested and what cannot, by keyboard, to the limit's edge. */
export function requestTitle(page, outDirectory) {
  return journey(page, outDirectory, 'sam', async ({ focused, go, main, phone, press, shot, signIn, world }) => {
    const cantFind = main.getByText("Can't find it? Ask your admin.", { exact: true })
    const requestMovie = main.getByRole('button', { name: 'Request movie', exact: true })
    const announced = main.locator('[role="status"][tabindex="-1"]')
    const heading = (name) => main.getByRole('heading', { level: 1, name: new RegExp(`^${name} \\(`) })
    const visit = async (title, name) => {
      await go(titlePath(title))
      await heading(name).waitFor()
      await main.locator('img').first().evaluate((node) => node.decode())
    }

    await visit(movie('lights'), 'Harbour Lights')
    await main.getByText(/movies left this week$/).waitFor()
    const releases = await main.getByRole('region', { name: 'Release dates' }).getByRole('listitem').allInnerTexts()
    if (releases.map((one) => one.split('\n')[0]).join() !== 'Theatrical,Digital,Physical') fail(`the release dates read ${releases.join(' | ')}`)
    // The words stand below the art, whatever it shows.
    const [art, title] = await Promise.all([
      main.locator('img[src$="/backdrop"]').boundingBox(),
      main.getByRole('heading', { level: 1 }).boundingBox(),
    ])
    if (title.y < art.y + art.height) fail('the title lies on the art')
    // Poster, title, request: side by side in that order, on a phone the request beneath.
    const [poster, ask] = await Promise.all([main.locator('img[src$="/poster"]').first().boundingBox(), requestMovie.boundingBox()])
    if (poster.x + poster.width > title.x) fail('the title is not beside its poster')
    if (phone ? ask.y < title.y + title.height : ask.x < title.x + title.width) fail('the request is not where it belongs')
    await shot('film-requestable')

    // Exploration shelves below the fold: cast & crew, collection, recommendations/similar, details.
    const castPanel = main.getByRole('region', { name: 'Cast & crew' })
    await castPanel.waitFor()
    await castPanel.getByRole('link', { name: DIRECTOR_NAME }).waitFor()
    const claraLink = castPanel.getByRole('link', { name: new RegExp(PERSON_NAME) })
    await claraLink.waitFor()
    const collectionPanel = main.getByRole('region', { name: 'Part of Harbour Collection' })
    const currentEntry = collectionPanel.getByRole('link', { name: /Harbour Lights/ })
    if ((await currentEntry.getAttribute('aria-current')) !== 'page') fail('the current film is not marked in its collection')
    const relatedPanel = main.getByRole('region', { name: 'More like this' })
    await relatedPanel.getByRole('link', { name: /Paper Harbour/ }).waitFor()
    const relatedOverflows = await relatedPanel
      .locator('[data-strip-scroller]')
      .evaluate((node) => node.scrollWidth > node.clientWidth)
    if (!relatedOverflows) fail('expected More like this strip to overflow horizontally')
    const recommendedOverflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    if (recommendedOverflow > 1) fail(`title explore recommendations overflow horizontally by ${recommendedOverflow}px`)
    await press(relatedPanel.getByRole('radio', { name: 'Similar', exact: true }))
    await relatedPanel.getByRole('link', { name: /Glass Meridian/ }).waitFor()
    const detailsPanel = main.getByRole('region', { name: 'Details' })
    await detailsPanel.getByText('Every beacon tells a story.', { exact: true }).waitFor()
    await detailsPanel.getByRole('link', { name: 'IMDb' }).waitFor()
    await main.locator(`img[src$="/people/tmdb/${PERSON_ID}/image"]`).evaluate((node) => node.decode())
    const exploreOverflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    if (exploreOverflow > 1) fail(`title explore overflows horizontally by ${exploreOverflow}px`)
    await shot('film-explore')

    // Follow cast member to the Person page and back through a credit.
    await press(claraLink)
    await main.getByRole('heading', { level: 1, name: PERSON_NAME }).waitFor()
    await main.getByRole('link', { name: 'Back to Harbour Lights' }).waitFor()
    await main.locator(`img[src$="/people/tmdb/${PERSON_ID}/image"]`).evaluate((node) => node.decode())
    await press(main.getByRole('button', { name: 'Show full biography', exact: true }))
    await main.getByRole('button', { name: 'Show less', exact: true }).waitFor()
    const creditsGrid = main.getByTestId('person-credits-grid')
    const dawnCredit = creditsGrid.getByRole('link', { name: /Harbour at Dawn/ })
    await dawnCredit.getByText('Available', { exact: true }).waitFor()
    const personOverflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    if (personOverflow > 1) fail(`person page overflows horizontally by ${personOverflow}px`)
    await shot('person-detail')

    await press(dawnCredit)
    await heading('Harbour at Dawn').waitFor()
    await main.getByRole('link', { name: `Back to ${PERSON_NAME}` }).waitFor()
    await visit(movie('lights'), 'Harbour Lights')

    // Nothing is asked of YouTube before Play, and then the page's policy lets the player in.
    const beyond = []
    const record = (request) => {
      const url = new URL(request.url())
      if (url.protocol.startsWith('http') && url.origin !== new URL(stack.solarr).origin) beyond.push(url.href)
    }
    const player = 'https://www.youtube-nocookie.com/**'
    page.on('request', record)
    await page.route(player, (route) => route.fulfill({ contentType: 'text/html', body: '<p>player</p>' }))
    try {
      const watch = main.getByRole('button', { name: 'Watch trailer', exact: true })
      await press(watch)
      const play = page.getByRole('button', { name: 'Play trailer', exact: true })
      await play.waitFor()
      await shot('trailer')
      if (await page.locator('iframe').count() > 0 || beyond.length > 0) fail(`the trailer loads before Play: ${beyond.join(', ')}`)
      await press(play)
      await page.frameLocator('iframe').getByText('player', { exact: true }).waitFor()
      if (beyond.join() !== `https://www.youtube-nocookie.com/embed/${TRAILER_ID}?autoplay=1`) fail(`playing asked for ${beyond.join(', ')}`)
      await page.keyboard.press('Escape')
      await play.waitFor({ state: 'detached' })
      await page.locator('iframe').waitFor({ state: 'detached' })
      await focused(watch, 'closing the trailer')
    } finally {
      page.off('request', record)
      await page.unroute(player)
    }
    await press(requestMovie)
    await announced.getByText('Requested Harbour Lights.', { exact: true }).waitFor()
    await focused(announced, 'requesting a film')
    // The page reads the title again, and offers it no longer.
    await requestMovie.waitFor({ state: 'detached' })
    // The search that follows the request has found nothing.
    await world.until('its status', async () =>
      (await world.mine()).some((row) => row.title === 'Harbour Lights' && row.status === 'not_found_yet'))
    await visit(movie('lights'), 'Harbour Lights')
    await main.getByText('Not found yet', { exact: true }).waitFor()
    await shot('film-requested')

    await visit(movie('dawn'), 'Harbour at Dawn')
    await cantFind.waitFor()
    await main.getByText('Available', { exact: true }).waitFor()
    if (await requestMovie.count() > 0) fail('a complete film offers to be requested')
    await shot('film-available')

    // Two seasons are left of five: the third one ticked is over the limit.
    await visit(show('tidewater'), 'Tidewater')
    const reads = []
    const recordRead = (request) => {
      const part = /\/parts\/([^/]+)\/items$/.exec(new URL(request.url()).pathname)
      if (part) reads.push(decodeURIComponent(part[1]))
    }
    const box = (number) => main.getByRole('checkbox', { name: `Include Season ${number} in request`, exact: true })
    const row = (number) => main.getByRole('listitem')
      .filter({ has: page.getByRole('heading', { name: `Season ${number}`, exact: true }) })
    /** Opens one season's episodes, by keyboard. */
    const look = async (number) => {
      await press(main.getByRole('button', { name: `Show episodes for Season ${number}`, exact: true }))
      await row(number).locator('ol > li').first().waitFor()
    }
    if (await main.getByRole('button', { name: /^Hide episodes/ }).count() > 0) fail('a season is open before it is asked for')
    page.on('request', recordRead)
    try {
      for (const [number, offered] of [[1, false], [3, false], [4, true], [5, true], [2, true]]) {
        await look(number)
        if ((await box(number).count() > 0) !== offered) fail(`season ${number} ${offered ? 'lacks' : 'has'} a box`)
        if (number === 5) await row(number).getByText('Available so far', { exact: true }).waitFor()
      }
    } finally {
      page.off('request', recordRead)
    }
    // Each season was read when opened, once.
    if (new Set(reads).size !== reads.length || reads.length !== 5) fail(`the episodes were read as ${reads.join(', ')}`)
    await row(2).getByText('6 of 10 episodes', { exact: true }).waitFor()
    // Stills come from the host, and an episode without one keeps its room.
    const stills = row(2).locator('ol img')
    await stills.first().scrollIntoViewIfNeeded()
    await stills.first().evaluate((node) => node.decode())
    if (await stills.count() !== 8) fail(`${await stills.count()} of 8 episode stills are shown`)
    await shot('series-episodes')
    await press(main.getByRole('button', { name: 'Choose seasons', exact: true }))
    await focused(box(2), 'choosing seasons')

    const bar = page.getByTestId('season-request-bar')
    const submit = (phone ? bar : main).getByRole('button', { name: /^Request (Season \d+|\d+ seasons)$/ })
    if (await submit.count() > 0) fail('seasons can be requested with none chosen')
    await press(box(2), 'Space')
    await press(box(4), 'Space')
    if (await submit.isDisabled()) fail('as many seasons as are left cannot be requested')
    await press(main.getByRole('button', { name: 'Select all missing', exact: true }))
    await (phone
      ? bar.getByText('Only 2 left this week.', { exact: true })
      : main.getByText('You only have 2 seasons left this week.', { exact: true })).waitFor()
    if (!await submit.isDisabled()) fail('more seasons than are left can be requested')
    await shot('series-over-limit')
    await press(main.getByRole('button', { name: 'Clear selection', exact: true }))
    await press(box(4), 'Space')
    await shot('series')
    if (phone) {
      // The last episode can be scrolled clear of the bar.
      const gap = await page.evaluate(() => {
        window.scrollTo(0, document.documentElement.scrollHeight)
        const last = [...document.querySelectorAll('main ol > li')].at(-1).getBoundingClientRect()
        return document.querySelector('[data-testid="season-request-bar"]').getBoundingClientRect().top - last.bottom
      })
      if (gap < 0) fail(`the request bar covers the last episode by ${-gap}px`)
    }
    await press(submit)
    await announced.getByText('Requested 1 season of Tidewater.', { exact: true }).waitFor()
    await focused(announced, 'requesting a season')
    await box(4).waitFor({ state: 'detached' })
    await shot('series-requested')

    await go(titlePath(UNLISTED_SHOW))
    await heading(UNLISTED_SHOW.title).waitFor()
    await main.getByText("Can't be requested yet", { exact: true }).waitFor()
    await main.getByRole('button', { name: 'Watch trailer', exact: true }).waitFor()
    if (await main.getByRole('button', { name: /Request|Choose/ }).count() > 0) fail('a title no source lists can be requested')
    await shot('series-unlisted')

    await visit(book('tide'), 'The Long Tide')
    await main.getByText(/Ellis Marlowe/).waitFor()
    await shot('audiobook')

    // A page from before the title arrived still has its button.
    await visit(movie('blue'), 'Blue Hour')
    await requestMovie.waitFor()
    await world.add(movie('blue'))
    await world.give('Blue Hour')
    await press(requestMovie)
    await main.getByText('This is already available.', { exact: true }).waitFor()
    await requestMovie.waitFor({ state: 'detached' })
    await shot('already-available')

    const { audiobook } = world.defaults
    await admin('PUT', '/requests/defaults', { kind: 'audiobook', root_folder_key: null, profile_key: null })
    try {
      const unset = main.getByText('Audiobook requests are not set up yet. Ask your admin.', { exact: true })
      // A Requester sees the unset notice on /discover?kind=audiobook with search hidden.
      await go('/discover?kind=audiobook')
      await unset.waitFor()
      if (await main.getByRole('searchbox', { name: 'Search', exact: true }).count() > 0) fail('a type that is not set up can be searched')
      await shot('not-set-up-start')
      // An operator (discover.browse) can still open the unset title page and sees the defaults prompt.
      await signIn('alex')
      await visit(book('tide'), 'The Long Tide')
      await main.getByText('Default add destinations are not set.', { exact: true }).waitFor()
      await main.getByRole('link', { name: 'Set default add destinations', exact: true }).waitFor()
      await shot('not-set-up')
      await signIn('sam')
    } finally {
      await admin('PUT', '/requests/defaults', audiobook)
    }

    await go(`/discover/movie/tmdb/${UNAVAILABLE_ID}`)
    await main.getByText('The metadata source is unavailable right now. Try again later.', { exact: true }).waitFor()
    await shot('title-unavailable')

    // Robin may ask for one film a week, and has.
    await signIn('robin')
    await visit(movie('lights'), 'Harbour Lights')
    await main.getByText('You have no requests left this week.', { exact: true }).waitFor()
    await main.getByText('0 of 1 movie left this week', { exact: true }).waitFor()
    if (!await requestMovie.isDisabled()) fail('a film can be requested past the limit')
    await shot('limit-reached')
    return { keyboard: true, limit: true }
  })
}

/** The dates of what was requested, with nothing of the library around them. */
export function requestCalendar(page, outDirectory) {
  return journey(page, outDirectory, 'sam', async ({ go, main, phone, press, shot }) => {
    // Both of these have a date in the days the agenda opens on.
    const [start, end] = [0, 6].map((offset) => new Date(Date.now() + offset * 86_400_000).toISOString().slice(0, 10))
    const window = `start=${start}&end=${end}`
    const robin = await sessionOf('robin')
    const dated = [
      ['Lantern Street', await robin('GET', `/requests/calendar?${window}`)],
      ['Tin Roof', (await admin('GET', `/calendar?${window}`)).entries],
    ]
    for (const [title, entries] of dated) {
      if (!entries.some((entry) => entry.title === title)) fail(`${title} is not dated from ${start} to ${end}`)
    }
    const absent = async () => {
      for (const [title] of dated) {
        if (await main.getByText(title).count() > 0) fail(`sam's calendar shows ${title}`)
      }
    }
    await go('/calendar')
    await main.getByRole('group', { name: 'What each colour says' }).waitFor()
    await main.getByRole('link', { name: 'Morning Coast', exact: true }).first().waitFor()
    if (await main.getByRole('button', { name: /search/i }).count() > 0) fail('the calendar offers a search')
    if (await main.getByRole('button', { name: /Media type|Filters|Monitor/ }).count() > 0) fail('the calendar shows library filters')
    await page.getByTestId('calendar-entries').waitFor()
    await absent()
    await shot('calendar')
    // A phone has no month grid: it keeps the agenda and says why.
    await press(main.getByRole('radio', { name: 'Month', exact: true }), 'Space')
    await page.waitForURL((url) => url.searchParams.get('view') === 'month')
    if (phone) await main.getByText(/seven-column grid/).waitFor()
    else await main.getByRole('table').waitFor()
    await main.getByRole('link', { name: /^The Lighthouse Keeper|^Night Ferry|^Morning Coast/ }).first().waitFor()
    await absent()
    await shot('calendar-month')
    const entry = main.getByRole('link', { name: 'Morning Coast', exact: true }).first()
    await press(entry)
    await page.waitForURL((url) => url.pathname === titlePath(show('coast')))
    return { keyboard: true }
  })
}

/** A pasted library address: the same "not found" for what exists and what does not. */
export function requesterLibraryLink(page, outDirectory) {
  return journey(page, outDirectory, 'sam', async ({ go, main, shot, world }) => {
    const held = await world.held('Harbour at Dawn')
    const asked = []
    const record = (request) => {
      const { pathname } = new URL(request.url())
      if (pathname.startsWith('/api/')) asked.push(pathname)
    }
    page.on('request', record)
    const said = []
    try {
      for (const path of [`/library/${held.owner}/${held.key}`, '/library/movie/no-such-title', '/library', '/settings/users', '/add']) {
        await go(path)
        await main.getByRole('heading', { level: 1, name: 'Not found', exact: true }).waitFor()
        said.push(await main.innerText())
        if (path.startsWith(`/library/${held.owner}`)) await shot('library-link')
      }
    } finally {
      page.off('request', record)
    }
    if (new Set(said).size !== 1) fail(`the closed pages do not read alike: ${said.join(' | ')}`)
    if (said[0].includes('Harbour')) fail('a closed page names a title')
    const beyond = asked.filter((path) => !/^\/api\/v1\/(session|requests)(\/|$)/.test(path))
    if (beyond.length > 0) fail(`a pasted link sent ${beyond.join(', ')}`)
    return { closed: said.length, reads: [...new Set(asked)] }
  })
}

/** Settings → Users: adding a Requester, making someone one, editing what they may ask for. */
export function requesterForm(page, outDirectory) {
  return journey(page, outDirectory, 'alex', async ({ focused, go, main, press, shot }) => {
    await go('/settings/users')
    const table = page.getByTestId('users')
    await table.getByText('morgan', { exact: true }).waitFor()
    await shot('users')

    const dialog = page.getByRole('dialog')
    const add = main.getByRole('button', { name: 'Add a user', exact: true })
    await press(add)
    const role = (name) => dialog.getByRole('radio', { name, exact: true })
    const shows = dialog.locator('dl')
    for (const name of ['Viewer', 'Editor', 'Admin']) {
      await press(role(name), 'Space')
      await shows.getByText('They can see', { exact: true }).waitFor()
      if ((await shows.getByText("They can't see", { exact: true }).count() > 0) === (name === 'Admin')) {
        fail(`the ${name} summary says the wrong half`)
      }
      await shot(`add-${name.toLowerCase()}`)
    }
    await press(role('Requester'), 'Space')
    for (const [label, summary] of [['Movies', 'Movies 5/wk'], ['TV', 'TV 3 seasons/wk'], ['Audiobooks', 'Audiobooks off']]) {
      const useDefault = dialog.getByRole('checkbox', { name: `Use host default for ${label}`, exact: true })
      await useDefault.waitFor()
      if (!(await useDefault.isChecked())) fail(`${label} does not start inheriting host default`)
      if (!(await dialog.innerText()).includes(summary)) fail(`${label} does not show host default ${summary}`)
    }
    await dialog.getByLabel('Username', { exact: true }).fill('jamie')
    await dialog.getByLabel('Password', { exact: true }).fill(PASSWORD)
    await dialog.getByLabel('Confirm password', { exact: true }).fill(PASSWORD)
    await shot('add-requester')
    await press(dialog.getByRole('button', { name: 'Add a user', exact: true }))
    await dialog.waitFor({ state: 'hidden' })
    await page.getByText('Added jamie.', { exact: true }).first().waitFor()
    await focused(add, 'adding an account')

    // Morgan is signed in elsewhere, and is not after the change.
    const morgan = await sessionOf('morgan')
    await morgan('GET', '/library?page_size=1')
    const picker = table.getByRole('button', { name: /Role for morgan/ })
    const choose = async () => {
      await press(picker)
      await press(page.getByRole('option', { name: 'Requester', exact: true }))
      await dialog.getByText('Changing morgan to Requester signs them out of every session.', { exact: true }).waitFor()
      await dialog.getByRole('checkbox', { name: 'Use host default for Movies', exact: true }).waitFor()
    }
    await choose()
    await shot('make-requester')
    await press(dialog.getByRole('button', { name: 'Cancel', exact: true }))
    await dialog.waitFor({ state: 'hidden' })
    await focused(picker, 'cancelling')
    if (!(await picker.innerText()).includes('Viewer')) fail('cancelling changed the role')
    await choose()
    await press(dialog.getByRole('button', { name: 'Make Requester', exact: true }))
    await dialog.waitFor({ state: 'hidden' })
    await page.getByText('morgan is now Requester.', { exact: true }).first().waitFor()
    const after = await morgan('GET', '/library?page_size=1').then(() => 'answered', (error) => String(error))
    if (!after.includes('401')) fail(`morgan's old session was not ended: ${after}`)

    const more = table.getByRole('button', { name: /sam/ }).last()
    await press(more)
    await press(page.getByRole('menuitem', { name: 'Edit requests', exact: true }))
    await dialog.getByRole('checkbox', { name: 'Allow Movies requests', exact: true }).waitFor()
    await shot('edit-limits')
    await dialog.getByRole('spinbutton', { name: 'Seasons a week for TV' }).fill('4')
    await press(dialog.getByRole('button', { name: 'Save', exact: true }))
    await dialog.waitFor({ state: 'hidden' })
    await page.getByText('Saved request limits for sam.', { exact: true }).first().waitFor()
    await focused(more, 'saving limits')
    return { added: 'jamie', changed: 'morgan' }
  })
}

/** What an admin reads of requests: the menu entry, everyone's requests, the defaults. */
export function requestsAdmin(page, outDirectory) {
  return journey(page, outDirectory, 'alex', async ({ go, main, menu, phone, press, shot, world }) => {
    await go('/requests')
    const links = await menu('admin-menu')
    const bareLinks = links.map((name) => name.replace(/\s+\d+$/, ''))
    if (!bareLinks.includes('Discover') || !bareLinks.includes('Requests')) {
      fail(`an admin's menu offers ${links.join(', ')}`)
    }
    const list = page.getByTestId('all-requests-list')
    await list.getByText('Asked for by robin', { exact: true }).first().waitFor()
    if (await list.getByRole('button', { name: phone ? /^Actions for / : /^Remove / }).count() === 0) {
      fail("everyone's requests do not offer a Remove button")
    }
    const removed = await list.getByRole('link', { name: /^Glass Meridian/ }).getAttribute('href')
    if (!removed.startsWith('/discover/movie/')) fail(`a removed title opens ${removed}`)
    // The words and the art of what was asked for.
    const lighthouse = list.getByRole('listitem').filter({ has: page.getByRole('link', { name: /^The Lighthouse Keeper/ }) })
    await lighthouse.locator('img').evaluate((node) => node.decode())
    if (!(await lighthouse.innerText()).includes('A story made up')) fail('a request says nothing of its title')
    const libraryLink = lighthouse.locator('a[href^="/library/movie/"]')
    if ((await libraryLink.innerText()).trim() !== 'Library') fail('a held request row lacks its secondary Library link')
    await list.getByText('Removed', { exact: true }).waitFor()
    await shot('all-requests')
    // Pressed on its facts, not its name: the whole row stays in Frontend and opens Discover.
    await lighthouse.scrollIntoViewIfNeeded()
    const facts = await lighthouse.getByText('Asked for by sam', { exact: true }).boundingBox()
    await page.mouse.click(facts.x + facts.width / 2, facts.y + facts.height / 2)
    await page.waitForURL((url) => url.pathname.startsWith('/discover/movie/'))

    await go('/settings/requests')
    await page.locator('#default-limits').getByRole('heading', { name: 'Default request limits', exact: true }).waitFor()
    const panel = page.locator('#destinations')
    await panel.getByRole('heading', { name: 'Default add destinations', exact: true }).waitFor()
    const folder = panel.getByRole('button', { name: /Root folder for anime/ })
    await folder.waitFor()
    if (!(await folder.innerText()).includes('Anime')) fail('the anime folder is not shown as chosen')
    await panel.scrollIntoViewIfNeeded()
    // Each group's name stands clear of its first field's.
    const tight = await panel.locator('legend').evaluateAll((legends) => legends
      .filter((legend) => legend.parentElement.querySelector('label, [id]') !== null)
      .map((legend) => {
        const next = legend.nextElementSibling.getBoundingClientRect()
        return { name: legend.textContent, gap: next.top - legend.getBoundingClientRect().bottom }
      })
      .filter((one) => one.gap < 4))
    if (tight.length > 0) fail(`group names touch their fields: ${JSON.stringify(tight)}`)
    await shot('general-requests')
    const save = panel.getByRole('button', { name: 'Save request defaults', exact: true })
    for (const [option, expected] of [['Same as TV', null], [`Anime (${world.folders.anime})`, world.folders.anime]]) {
      await press(folder)
      await press(page.getByRole('option', { name: option, exact: true }))
      await press(save)
      await world.until(`the anime folder saved as ${expected}`, async () => {
        const series = (await admin('GET', '/requests/defaults')).find((one) => one.kind === 'series')
        return series.variants[0].root_folder_key === expected
      })
    }
    await page.getByText('Request defaults saved.', { exact: true }).first().waitFor()

    // On Discover and Library, Admin sees no vertical tablist scrollbar and no
    // "No weekly limit" label; held titles show Open in Library and unheld titles
    // open the compact Add modal pre-filled with configured defaults.
    await go('/discover')
    const adminDiscoverTabs = await page
      .locator('[role="tablist"][aria-label="Media type"]')
      .evaluate((el) => ({
        overflowY: getComputedStyle(el).overflowY,
        scrollHeight: el.scrollHeight,
        clientHeight: el.clientHeight,
      }))
    if (
      adminDiscoverTabs.overflowY !== 'hidden' ||
      adminDiscoverTabs.scrollHeight > adminDiscoverTabs.clientHeight
    ) {
      fail(`Admin Discover tablist overflows vertically: ${JSON.stringify(adminDiscoverTabs)}`)
    }
    if ((await page.getByTestId('requests-quota').count()) > 0 || (await main.innerText()).includes('No weekly limit')) {
      fail('unlimited quota should not render on Discover')
    }
    await shot('operator-discover')

    await go('/library')
    const libraryTabs = await page
      .locator('[role="tablist"][aria-label="Media type"]')
      .evaluate((el) => ({
        overflowY: getComputedStyle(el).overflowY,
        scrollHeight: el.scrollHeight,
        clientHeight: el.clientHeight,
      }))
    if (libraryTabs.overflowY !== 'hidden' || libraryTabs.scrollHeight > libraryTabs.clientHeight) {
      fail(`Library Media type tablist overflows vertically: ${JSON.stringify(libraryTabs)}`)
    }

    await go(titlePath(movie('dawn')))
    await main.getByRole('link', { name: 'Open in Library', exact: true }).waitFor()
    if ((await main.innerText()).includes('No weekly limit')) {
      fail('unlimited quota should not render on title detail')
    }
    await shot('operator-held')

    await go(titlePath(show('tables')))
    await main.getByRole('checkbox', { name: 'Include Season 1 in request', exact: true }).focus()
    await page.keyboard.press(' ')
    const addSeason = (phone ? page.getByTestId('season-request-bar') : main).getByRole('button', {
      name: 'Add Season 1',
      exact: true,
    })
    await press(addSeason)
    const modal = page.getByRole('dialog')
    await modal.getByRole('button', { name: /Root folder/ }).waitFor()
    if (!(await modal.getByRole('button', { name: /Root folder/ }).innerText()).includes('TV')) {
      fail('compact Add modal did not pre-fill the configured TV root folder')
    }
    if (!(await modal.getByRole('button', { name: /Quality profile/ }).innerText()).includes('HD-1080p')) {
      fail('compact Add modal did not pre-fill the configured quality profile')
    }
    await shot('operator-add-modal')
    await press(modal.getByRole('button', { name: 'Cancel', exact: true }))
    await modal.waitFor({ state: 'hidden' })
    return { links }
  })
}

/** While Household requests is off: admin keeps defaults, /discover and /requests; a Requester sees the one page. */
export function requestsOff(page, outDirectory) {
  return journey(page, outDirectory, 'alex', async ({ go, main, menu, phone, press, shot, signIn, world }) => {
    const held = await world.held('Harbour at Dawn')
    await go('/settings/requests')
    const toggle = main.getByRole('checkbox', { name: 'Household requests', exact: true })
    await toggle.waitFor()
    if (!(await toggle.isChecked())) fail('requests should be on before switching off')
    await press(toggle, 'Space')
    await press(main.getByRole('button', { name: 'Save', exact: true }))
    await page.getByText('Setting saved.', { exact: true }).first().waitFor()
    await page.locator('#destinations').getByRole('heading', { name: 'Default add destinations', exact: true }).waitFor()

    try {
      if (await toggle.isChecked()) fail('requests stayed on after switching off')
      await shot('general-off')

      const links = await menu()
      if (links.includes('Requests')) fail(`an admin's menu offers Requests while off: ${links.join(', ')}`)
      if (phone) await press(page.getByRole('button', { name: 'Sections', exact: true }))
      await page.getByRole('link', { name: 'Discover', exact: true }).waitFor()
      if (phone) {
        await page.keyboard.press('Escape')
        await page.getByRole('navigation', { name: 'Sections', exact: true }).waitFor({ state: 'hidden' })
      }

      await go('/requests')
      await page.getByTestId('all-requests-list').waitFor()
      if (await main.getByRole('heading', { level: 1, name: 'Not found', exact: true }).count() > 0) {
        fail('an admin got Not found at /requests while Household requests is off')
      }

      await go('/discover')
      await main.getByRole('tablist', { name: 'Media type' }).waitFor()
      if (await main.getByRole('heading', { level: 1, name: 'Not found', exact: true }).count() > 0) {
        fail('an admin got Not found at /discover while Household requests is off')
      }

      await go('/settings/users')
      const table = page.getByTestId('users')
      await table.getByText('sam', { exact: true }).waitFor()
      const dialog = page.getByRole('dialog')
      await press(main.getByRole('button', { name: 'Add a user', exact: true }))
      await dialog.getByRole('radio', { name: 'Viewer', exact: true }).waitFor()
      if (await dialog.getByRole('radio', { name: 'Requester', exact: true }).count() > 0) {
        fail('Add a user offers Requester while requests are off')
      }
      await press(dialog.getByRole('button', { name: 'Cancel', exact: true }))
      await dialog.waitFor({ state: 'hidden' })

      const alexPicker = table.getByRole('button', { name: /Role for alex/ })
      await press(alexPicker)
      await page.getByRole('option', { name: 'Admin', exact: true }).waitFor()
      if (await page.getByRole('option', { name: 'Requester', exact: true }).count() > 0) {
        fail('a non-Requester role picker offers Requester while off')
      }
      await page.keyboard.press('Escape')

      const samPicker = table.getByRole('button', { name: /Role for sam/ })
      if (!(await samPicker.innerText()).includes('Requester')) {
        fail('an existing Requester row stopped showing Requester while off')
      }
      const samMore = table.getByRole('button', { name: /sam/ }).last()
      await press(samMore)
      await page.getByRole('menuitem', { name: 'Remove', exact: true }).waitFor()
      if (await page.getByRole('menuitem', { name: 'Edit requests', exact: true }).count() > 0) {
        fail('Edit requests is offered while requests are off')
      }
      await page.keyboard.press('Escape')

      // An existing Requester keeps its session and sees the one off page everywhere but Preferences.
      await signIn('sam')
      const asked = []
      const record = (request) => {
        const { pathname } = new URL(request.url())
        if (pathname.startsWith('/api/')) asked.push(pathname)
      }
      page.on('request', record)
      try {
        for (const path of ['/', '/calendar', `/library/${held.owner}/${held.key}`]) {
          await go(path)
          await main.getByText('Requests are switched off. Ask your admin.', { exact: true }).waitFor()
          if (await main.getByRole('heading', { level: 1, name: 'Not found', exact: true }).count() > 0) {
            fail(`a Requester got Not found at ${path} while requests are off`)
          }
          if (path === '/') {
            if (await page.getByRole('link', { name: 'Discover', exact: true }).count() > 0) {
              fail('a Requester menu offers Discover while off')
            }
            if (await page.getByRole('link', { name: 'My requests', exact: true }).count() > 0) {
              fail('a Requester menu offers My requests while off')
            }
            if (await page.getByRole('link', { name: 'Requests', exact: true }).count() > 0) {
              fail('a Requester menu offers Requests while off')
            }
            if (await page.getByRole('link', { name: 'Calendar', exact: true }).count() > 0) {
              fail('a Requester menu offers Calendar while off')
            }
            if (await page.getByTestId('shell-search').count() > 0) {
              fail('a Requester is offered the quick search while off')
            }
            await shot('off')
          }
        }
      } finally {
        page.off('request', record)
      }
      const requestReads = asked.filter((path) => path.startsWith('/api/v1/requests'))
      if (requestReads.length > 0) fail(`a Requester polled ${requestReads.join(', ')} while off`)

      await go('/preferences')
      await main.getByRole('region', { name: 'Appearance' }).waitFor()
      return { adminHidden: true, requesterOff: true }
    } finally {
      await admin('PUT', '/requests/enabled', { enabled: true })
    }
  })
}
