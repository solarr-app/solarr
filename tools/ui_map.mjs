#!/usr/bin/env node
// Photograph every page of a running Solarr, and the main states a page opens.
//
// Signs in, walks the scenes below at each width, and writes a full-length
// screenshot per scene and width, `map.json` with what was measured, and an
// `index.html` that lays the application out as one page to look over.
//
//   SOLARR_USERNAME=… SOLARR_PASSWORD=… node tools/ui_map.mjs --url http://127.0.0.1:8989
//     [--out DIR] [--only PATTERN] [--width 1440 --width 390]
//
// Reading only: every request that could write is refused in the browser, apart
// from signing in and the previews in READS, so it is safe against a real host.
// Titles on the page are whatever the host holds: keep the output out of Git.
import { mkdirSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { parseArgs } from 'node:util'
import { chromium } from '../frontend/node_modules/playwright/index.mjs'

const { values } = parseArgs({
  options: {
    only: { type: 'string' },
    out: { type: 'string' },
    url: { type: 'string' },
    width: { multiple: true, type: 'string' },
  },
})
const base = values.url?.replace(/\/+$/, '')
const { SOLARR_USERNAME: username, SOLARR_PASSWORD: password } = process.env
if (!base || !username || !password) {
  console.error('Pass --url and set SOLARR_USERNAME and SOLARR_PASSWORD.')
  process.exit(2)
}
const stamp = new Date().toISOString().replace(/[-:]/g, '').slice(0, 15)
const target = resolve(values.out ?? join(import.meta.dirname, '../.omc/ui-map', stamp))
const widths = (values.width ?? ['1440', '390']).map(Number)
const only = values.only ? new RegExp(values.only, 'i') : /./
mkdirSync(target, { recursive: true })

/** POSTs let through: signing in, previews, and local batch resolution, which change nothing. */
const READS = [/^POST .*\/api\/v1\/session$/, /^POST .*\/preview$/, /^POST .*\/api\/v1\/library\/resolve\/batch$/]
const MAX_HEIGHT = 7000

const button = (name) => (page) =>
  page.getByRole('main').getByRole('button', { name }).first().click({ timeout: 4000 })
const steps =
  (...each) =>
  async (page) => {
    for (const step of each) {
      await step(page)
      await page.waitForTimeout(250)
    }
  }
const menu = (entry) => steps(button(/^More/), (page) => page.getByRole('menuitem', { name: entry }).click({ timeout: 4000 }))

/** A phone folds some controls away: open what holds them, where it is there. */
const unfold = (selector) => (page) =>
  page.getByRole('main').locator(selector).first().click({ timeout: 1500 }).catch(() => {})
const filters = unfold('button[aria-expanded=false]:has-text("Filters")')

/** The titles this host offers for the title-page scenes. */
async function titles(context) {
  const answer = await context.request.get(`${base}/api/v1/library?page_size=100&sort=items&descending=true`)
  const { items } = await answer.json()
  const path = (row) => `/library/${row.owner}/${encodeURIComponent(row.key)}`
  const series = items.filter((row) => row.item_count > 1)
  const films = items.filter((row) => row.item_count === 1)
  return {
    film: films.find((row) => row.file_count > 0),
    filmMissing: films.find((row) => row.file_count === 0),
    path,
    series: series.find((row) => row.file_count > 0) ?? series[0],
    seriesFull: series.find((row) => row.file_count === row.item_count),
    seriesMissing: series.findLast((row) => row.file_count === 0),
  }
}

function scenes(t) {
  const list = []
  const add = (group, id, title, path, open) => list.push({ group, id, open, path, title })
  const title = (id, name, row, open) => row && add('Title pages', id, name, t.path(row), open)

  add('Library', 'library-posters', 'Posters', '/library?view=grid')
  add('Library', 'library-table', 'Table', '/library?view=table')
  add('Library', 'library-list', 'List', '/library?view=list')
  add('Library', 'library-filters', 'Filters opened', '/library', button(/^Filters/))
  add('Library', 'library-options', 'Options opened', '/library?view=table', steps(filters, button(/^Options/)))
  add('Library', 'library-selected', 'A title selected', '/library?view=table', (page) =>
    page.getByRole('main').locator('[data-row-key] [data-hit-area], tbody [data-hit-area]').first().click({ timeout: 4000 }),
  )

  title('series', 'Series', t.series)
  title('series-menu', 'Series: ⋯ menu', t.series, button(/^More/))
  title('series-details', 'Series: details opened', t.series, button(/^Details$/))
  title('series-tags', 'Series: tags opened', t.series, button(/tags/i))
  title('series-chosen', 'Series: episodes chosen', t.series, (page) =>
    page.getByRole('main').getByText('Choose all').first().click({ timeout: 4000 }),
  )
  title('series-file', 'Series: a file opened', t.seriesFull, button(/^Details for/))
  title('series-organize', 'Series: organize files', t.series, menu(/Organi[sz]e/))
  title('series-remove', 'Series: remove', t.series, menu(/^Remove/))
  title('series-missing', 'Series without files', t.seriesMissing)
  title('film', 'Film with a file', t.film)
  title('film-missing', 'Film without a file', t.filmMissing)

  add('Finding titles', 'discover', 'Discover', '/discover')
  add('Finding titles', 'discover-results', 'Discover: results', '/discover?kind=movie&query=the')
  add('Finding titles', 'discover-inspect', 'Discover: quick inspect', '/discover?kind=movie&query=the', (page) =>
    page.getByTestId('request-search-results').locator('[data-discovery-card]').first().click({ timeout: 4000 }),
  )
  add('Finding titles', 'wanted-open', 'Wanted: a series opened', '/wanted', button(/^What .* wants$/))
  add('Finding titles', 'import', 'Import', '/import')
  add('Finding titles', 'wanted', 'Wanted', '/wanted')
  add('Finding titles', 'calendar', 'Calendar', '/calendar')
  add('Finding titles', 'calendar-agenda', 'Calendar: agenda', '/calendar?view=agenda')
  add('Finding titles', 'calendar-month', 'Calendar: month', '/calendar?view=month')

  add('Activity', 'downloads', 'Downloads', '/queue')
  add('Activity', 'downloads-details', 'Downloads: details', '/queue', steps(unfold('summary:has-text("Detail")'), button(/^Details for/)))
  add('Activity', 'history', 'History', '/history')
  add('Activity', 'blocklist', 'Blocklist', '/blocklist')
  add('Activity', 'unused', 'Unused downloads', '/unused-downloads')
  add('Activity', 'cleanup', 'Cleanup', '/cleanup')

  add('Settings', 'settings', 'All settings', '/settings')
  for (const [id, name, act] of [
    ['media-management', 'Media management', null],
    ['metadata-sources', 'Metadata sources', /^Add/],
    ['indexers', 'Indexers', /^Add/],
    ['download-clients', 'Download clients', /^Add/],
    ['profiles', 'Quality profiles', /^(Add|New|Create)/],
    ['formats', 'Custom formats', /^(Add|New|Create)/],
    ['quality-sizes', 'Quality sizes', null],
    ['connect', 'Connect', /^Add/],
    ['media-servers', 'Media servers', /^Add/],
    ['tags', 'Tags', /^(Add|New|Create)/],
    ['general', 'General', null],
    ['users', 'Users', /^(Add|New|Create)/],
  ]) {
    add('Settings', `settings-${id}`, name, `/settings/${id}`)
    if (act) add('Settings', `settings-${id}-add`, `${name}: adding`, `/settings/${id}`, button(act))
    if (!['tags', 'quality-sizes', 'general', 'media-management'].includes(id))
      add('Settings', `settings-${id}-edit`, `${name}: editing`, `/settings/${id}`, button(/^Edit/))
  }

  add('System and account', 'system', 'System', '/system')
  add('System and account', 'system-status', 'System: status', '/system/status')
  add('System and account', 'system-events', 'System: events', '/system/events')
  add('System and account', 'system-parse', 'System: parse', '/system/parse')
  add('System and account', 'preferences', 'Preferences', '/preferences')
  add('System and account', 'not-found', 'Page not found', '/nothing-here')
  return list.filter((scene) => only.test(scene.id))
}

/** Let the page column grow to its content, so one picture holds all of it. */
async function fullLength(page, width) {
  const least = width < 640 ? 844 : 900
  await page.setViewportSize({ height: least, width })
  const height = await page.evaluate(() => {
    // A dialog is the picture: the page behind it is only blur. A popover
    // (which says where it is placed) belongs to the page it hangs over.
    const dialog = [...document.querySelectorAll('[role=dialog],[role=alertdialog]')].find((one) => !one.closest('[data-placement]'))
    if (dialog) {
      const folded = [dialog, ...dialog.querySelectorAll('*')].filter((one) => /auto|scroll/.test(getComputedStyle(one).overflowY))
      return Math.ceil((dialog.getBoundingClientRect().height + folded.reduce((all, one) => all + one.scrollHeight - one.clientHeight, 0)) * 1.15 + 40)
    }
    let most = document.documentElement.scrollHeight
    for (const element of document.querySelectorAll('body *')) {
      const { overflowY } = getComputedStyle(element)
      if ((overflowY === 'auto' || overflowY === 'scroll') && element.clientHeight > 400)
        most = Math.max(most, element.getBoundingClientRect().top + element.scrollHeight)
    }
    return Math.ceil(most)
  })
  await page.setViewportSize({ height: Math.min(MAX_HEIGHT, Math.max(least, height)), width })
  await page.waitForTimeout(200)
}

/**
 * Neighbours on one row that do not sit on one line, and sideways overflow.
 *
 * Compared pairs overlap vertically, stand within 48px of each other and share
 * a container at most four levels up, which is what a reader takes for one row.
 */
function measure() {
  const visible = (element) => {
    const box = element.getBoundingClientRect()
    const style = getComputedStyle(element)
    return box.width > 1 && box.height > 1 && style.visibility !== 'hidden' && style.opacity !== '0'
  }
  const name = (element) =>
    (element.getAttribute('aria-label') || element.innerText || element.getAttribute('placeholder') || element.labels?.[0]?.innerText || element.tagName)
      .replace(/\s+/g, ' ')
      .trim()
      .slice(0, 48)
  const ancestors = (element) => {
    const found = []
    for (let up = element.parentElement; up && found.length < 4; up = up.parentElement) found.push(up)
    return found
  }
  const pairs = (elements, within) => {
    const found = []
    for (const [at, left] of elements.entries())
      for (const right of elements.slice(at + 1)) {
        const a = left.getBoundingClientRect()
        const b = right.getBoundingClientRect()
        const gap = Math.max(a.left, b.left) - Math.min(a.right, b.right)
        const shared = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top)
        if (gap < 0 || gap > within || shared < 4) continue
        const above = new Set(ancestors(left))
        if (!ancestors(right).some((element) => above.has(element))) continue
        found.push([left, right, a, b])
      }
    return found
  }
  const scope = document.querySelector('[role=dialog],[role=alertdialog]') ?? document.querySelector('main') ?? document.body
  const controls = [...scope.querySelectorAll('button, input:not([type=checkbox],[type=radio],[type=hidden],[type=file]), textarea')].filter(
    (element) => visible(element) && getComputedStyle(element).position !== 'absolute' && element.getBoundingClientRect().height >= 20 &&
      // One that holds two lines of text meets its neighbour on the first.
      (element.matches('textarea') || element.getBoundingClientRect().height <= 48),
  )
  const labels = [...scope.querySelectorAll('label, legend, p.text-label')].filter((element) => visible(element) && !element.querySelector('input[type=checkbox],input[type=radio]'))
  const round = (value) => Math.round(value * 10) / 10
  const issues = []
  for (const [left, right, a, b] of pairs(controls, 48)) {
    const middle = Math.abs((a.top + a.bottom) / 2 - (b.top + b.bottom) / 2)
    if (middle > 1.5) issues.push({ kind: 'off-line', off: round(middle), row: [name(left), name(right)], y: round(a.top) })
    else if (Math.abs(a.height - b.height) > 1.5)
      issues.push({ kind: 'unequal-height', off: round(Math.abs(a.height - b.height)), row: [name(left), name(right)], y: round(a.top) })
  }
  for (const [left, right, a, b] of pairs(labels, 400)) {
    const off = Math.abs(a.top - b.top)
    if (off > 1.5) issues.push({ kind: 'labels-off-line', off: round(off), row: [name(left), name(right)], y: round(a.top) })
  }
  // A table row is one line: the middle of each cell's first words or control.
  for (const row of scope.querySelectorAll('tbody tr')) {
    const middles = [...row.cells].flatMap((cell) => {
      const control = cell.querySelector('[data-hit-area], button')
      const words = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT)
      while (words.nextNode()) {
        if (!words.currentNode.data.trim() || words.currentNode.parentElement.closest('.sr-only, button')) continue
        const range = document.createRange()
        range.selectNodeContents(words.currentNode)
        const [line] = range.getClientRects()
        if (line && line.width > 1) return [[(line.top + line.bottom) / 2, words.currentNode.data.trim().slice(0, 30)]]
      }
      const box = control?.getBoundingClientRect()
      return box && box.height > 1 ? [[(box.top + box.bottom) / 2, name(control)]] : []
    })
    middles.sort((a, b) => a[0] - b[0])
    const off = middles.length < 2 ? 0 : middles.at(-1)[0] - middles[0][0]
    if (off > 2.5) issues.push({ kind: 'row-off-line', off: round(off), row: [middles[0][1], middles.at(-1)[1]], y: round(row.getBoundingClientRect().top) })
  }
  // What stands beside a heading is on the heading's first line.
  for (const heading of scope.querySelectorAll('h1, h2, h3')) {
    // Its words, not its box: a section's heading is a button of two lines.
    const words = document.createTreeWalker(heading, NodeFilter.SHOW_TEXT)
    let line
    while (!line && words.nextNode()) {
      const range = document.createRange()
      range.selectNodeContents(words.currentNode)
      line = [...range.getClientRects()].find((one) => one.width > 1 && one.height > 8)
    }
    if (!line) continue
    const middle = (line.top + line.bottom) / 2
    const beside = [...(heading.parentElement?.parentElement?.querySelectorAll('button') ?? [])].find((one) => {
      const box = one.getBoundingClientRect()
      return visible(one) && !heading.contains(one) && box.left >= line.right && box.top < line.bottom && box.bottom > line.top
    })
    const box = beside?.getBoundingClientRect()
    const off = box ? Math.abs((box.top + box.bottom) / 2 - middle) : 0
    if (off > 3) issues.push({ kind: 'heading-off-line', off: round(off), row: [name(heading), name(beside)], y: round(line.top) })
  }
  // Cards beside each other are equally tall, and their text starts on one line.
  for (const list of scope.querySelectorAll('[data-testid=library-targets-posters]')) {
    const cards = [...list.children]
    for (const [at, card] of cards.entries()) {
      const before = cards[at - 1]
      if (!before || Math.abs(before.offsetTop - card.offsetTop) > 1) continue
      const parts = ['span[title]', '[data-row-facts]'].map((part) => [before.querySelector(part), card.querySelector(part)]).filter(([one, other]) => one && other)
      const off = Math.max(
        Math.abs(before.getBoundingClientRect().bottom - card.getBoundingClientRect().bottom),
        ...parts.map(([one, other]) => Math.abs(one.getBoundingClientRect().top - other.getBoundingClientRect().top)),
      )
      if (off > 1) issues.push({ kind: 'cards-off-line', off: round(off), row: [name(before), name(card)], y: round(card.getBoundingClientRect().top) })
    }
  }
  // The tab a reader is on can be the one scrolled out of sight.
  for (const tab of scope.querySelectorAll('nav [aria-current=page]')) {
    const box = tab.getBoundingClientRect()
    const frame = tab.closest('nav').getBoundingClientRect()
    const off = Math.max(frame.left - box.left, box.right - frame.right)
    if (off > 1) issues.push({ kind: 'current-tab-hidden', off: round(off), row: [name(tab)], y: round(box.top) })
  }
  // An empty box still takes the gap either side of it: a blank band.
  for (const element of scope.querySelectorAll('*')) {
    const box = element.getBoundingClientRect()
    const parent = element.parentElement
    const layout = parent && getComputedStyle(parent)
    if (
      !layout || !/grid|flex/.test(layout.display) || layout.flexDirection === 'row' && /flex/.test(layout.display) ||
      parseFloat(layout.rowGap) < 4 || box.height > 0 || ['absolute', 'fixed'].includes(getComputedStyle(element).position) ||
      ['contents', 'none'].includes(getComputedStyle(element).display) || parent.children.length < 2 || parent.getBoundingClientRect().height < 1
    ) continue
    issues.push({ kind: 'blank-band', off: parseFloat(layout.rowGap), row: [element.outerHTML.slice(0, 110)], y: round(box.top) })
  }
  const wide = document.documentElement.scrollWidth - document.documentElement.clientWidth
  if (wide > 0) issues.push({ kind: 'sideways-scroll', off: wide, row: [], y: 0 })
  return issues
}

const browser = await chromium.launch()
const context = await browser.newContext({ reducedMotion: 'reduce', viewport: { height: 900, width: 1440 } })
await context.route('**/api/**', (route) => {
  const request = route.request()
  const { pathname } = new URL(request.url())
  if (['GET', 'HEAD'].includes(request.method()) || READS.some((read) => read.test(`${request.method()} ${pathname}`))) return route.continue()
  console.log(`refused ${request.method()} ${pathname}`)
  return route.fulfill({ body: '{"detail":"read-only map"}', contentType: 'application/json', status: 403 })
})
const page = await context.newPage()
await page.goto(`${base}/login`)
await page.getByLabel('Username').waitFor()
await page.screenshot({ path: join(target, 'login-1440.png') })
await page.getByLabel('Username').fill(username)
await page.getByLabel('Password', { exact: true }).fill(password)
await page.keyboard.press('Enter')
await page.waitForURL((url) => !url.pathname.endsWith('/login'), { timeout: 15_000 }).catch(() => {
  console.error('Could not sign in with SOLARR_USERNAME and SOLARR_PASSWORD.')
  process.exit(1)
})

const taken = []
const all = scenes(await titles(context))
await page.close()
async function walk(width) {
  const page = await context.newPage()
  // The live-event stream never ends, so "network idle" never comes: wait for
  // half a second in which every other request has been answered.
  const out = new Set()
  page.on('request', (request) => request.url().includes('/events') || out.add(request))
  for (const over of ['requestfinished', 'requestfailed']) page.on(over, (request) => out.delete(request))
  const settled = async () => {
    for (let quiet = 0, spent = 0; quiet < 5 && spent < 80; spent += 1) {
      await page.waitForTimeout(100)
      quiet = out.size === 0 ? quiet + 1 : 0
    }
  }
  for (const scene of all) {
    await page.setViewportSize({ height: width < 640 ? 844 : 900, width })
    await page.goto(base + scene.path)
    await settled()
    let missing = null
    if (scene.open)
      await scene.open(page).catch((error) => {
        missing = error.message.split('\n')[0]
      })
    if (missing) {
      console.log(`- ${scene.id} ${width}: not on this host`)
      continue
    }
    await settled()
    await fullLength(page, width)
    const file = `${scene.id}-${width}.png`
    await page.screenshot({ path: join(target, file) })
    const issues = await page.evaluate(measure)
    taken.push({ file, group: scene.group, id: scene.id, issues, path: scene.path, title: scene.title, width })
    console.log(`+ ${scene.id} ${width}${issues.length ? `: ${issues.length} to look at` : ''}`)
  }
}
await Promise.all(widths.map(walk))
await browser.close()

const escape = (text) => text.replace(/[&<>"]/g, (c) => ({ '"': '&quot;', '&': '&amp;', '<': '&lt;', '>': '&gt;' })[c])
const order = new Map(all.map((scene, at) => [scene.id, at]))
taken.sort((a, b) => order.get(a.id) - order.get(b.id) || b.width - a.width)
const byScene = Map.groupBy(taken, (shot) => shot.id)
const groups = Map.groupBy([...byScene.values()], (shots) => shots[0].group)
const card = (shots) => `<article id="${shots[0].id}"><h3>${escape(shots[0].title)} <code>${escape(decodeURIComponent(shots[0].path)).slice(0, 60)}</code></h3>
<div>${shots.map((s) => `<a href="${s.file}" class="w${s.width < 640 ? 'n' : 'w'}"><img loading="lazy" src="${s.file}" alt="${escape(s.title)} at ${s.width}px"></a>`).join('')}</div>
${shots.flatMap((s) => s.issues.map((i) => `<p>${s.width}px, y ${i.y}: ${i.kind} by ${i.off}px — ${escape(i.row.join(' | '))}</p>`)).join('')}</article>`
writeFileSync(join(target, 'map.json'), JSON.stringify(taken, null, 1))
writeFileSync(
  join(target, 'index.html'),
  `<!doctype html><meta charset="utf-8"><title>Solarr map</title><meta name="viewport" content="width=device-width">
<style>body{font:14px system-ui;margin:24px;background:#14161a;color:#e8e8ea}a{color:inherit}nav a{margin-right:14px}
section{display:grid;grid-template-columns:repeat(auto-fill,minmax(440px,1fr));gap:24px}h3{font-size:14px;margin:0 0 8px}code{opacity:.55;font-weight:400}
article div{display:flex;gap:8px;align-items:start;height:340px;overflow:hidden;border:1px solid #333;border-radius:6px;background:#000}
.ww{flex:3.2}.wn{flex:1}img{width:100%;display:block}p{margin:4px 0;color:#f2b64b;font-size:12px}</style>
<h1>Solarr map</h1><nav>${[...groups.keys()].map((g) => `<a href="#${g.replace(/ /g, '-')}">${g}</a>`).join('')}</nav>
${[...groups].map(([g, all]) => `<h2 id="${g.replace(/ /g, '-')}">${g}</h2><section>${all.map(card).join('')}</section>`).join('')}`,
)
console.log(`map: ${taken.length} screenshots in ${join(target, 'index.html')}`)
