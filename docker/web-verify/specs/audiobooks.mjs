/**
 * Audiobooks through the browser: found by a stubbed Audible, added, imported
 * from folders (one book of forty files, loose files grouped by hand) and read
 * back with a file missing, then the settings pages that name them.
 *
 * Pictures are for a person to look at; what a picture cannot settle is asserted.
 */

import { mkdirSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { dirname } from 'node:path'

import { stack } from './journeys.mjs'
import { open } from './quality.mjs'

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

async function send(method, path, body) {
  const answer = await fetch(`${stack.solarr}/api/v1${path}`, {
    method,
    headers: { 'X-Api-Key': stack.solarrKey, 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!answer.ok) throw new Error(`native ${method} ${path} answered ${answer.status}: ${await answer.text()}`)
  return answer.status === 204 ? null : answer.json()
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
    const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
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

  const audible = await catalog()
  try {
    const root = `${library}/audiobooks`
    mkdirSync(root, { recursive: true })
    await send('POST', '/root-folders', { path: root })
    // A new host may come with public sources; this check asks no one outside.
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
    await press(page.getByRole('button', { name: 'Add a profile', exact: true }))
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

    // Found, with who wrote and read each; kinds without a source are one quiet line.
    await open(page, `${stack.solarr}/add`)
    const term = page.getByRole('searchbox', { name: 'Title' })
    await term.fill('Dune')
    await term.press('Enter')
    await page.getByText('Read by Scott Brick', { exact: true }).waitFor()
    await page.getByText(/^No source for movies/).waitFor()
    await shot('add-results')
    // Before either is held, the palette tells the recordings apart too.
    await page.keyboard.press('Control+k')
    await page.keyboard.type('Dune')
    await page.getByRole('dialog').getByText(/Read by Full Cast/).waitFor()
    await shot('palette', { fullPage: false })
    await page.keyboard.press('Escape')
    await page.getByRole('dialog').waitFor({ state: 'hidden' })
    await term.fill('')
    await term.fill('The Way of Kings')
    await term.press('Enter')
    await page.getByText(/Michael Kramer/).waitFor()
    await shot('add-long-result')

    async function add(searchFor, narrator, picture) {
      await term.fill(searchFor)
      await term.press('Enter')
      const row = page.getByTestId('add-candidates').getByRole('listitem').filter({ hasText: narrator })
      await press(row.getByRole('button', { name: /^Add / }))
      const dialog = page.getByRole('dialog')
      const submit = dialog.getByRole('button', { name: 'Add to library', exact: true })
      await submit.waitFor()
      if (picture) await shot(picture, { fullPage: false })
      await press(submit)
      await dialog.waitFor({ state: 'hidden' })
      await row.getByRole('link', { name: /^Open / }).waitFor()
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
    await naming.screenshot({ path: `${outDirectory}/audiobooks-naming-panel.png`, animations: 'disabled' })

    if (lost.length > 0) throw new Error(`focus was lost after ${[...new Set(lost)].join(', ')}`)
    if (overflowing.length > 0) throw new Error(`pages overflow: ${overflowing.join(', ')}`)
    return { books: titles.length, phone, imported: true, incomplete: true }
  } finally {
    audible.close()
  }
}
