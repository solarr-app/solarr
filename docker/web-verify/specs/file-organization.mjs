/** Real managed files, keyboard selection and retained partial recovery. */
import { existsSync, linkSync, mkdirSync, readFileSync, statSync, unlinkSync, writeFileSync } from 'node:fs'

import { stack } from './journeys.mjs'
import { accessibility, open } from './quality.mjs'

async function request(path, method = 'GET', body) {
  const result = await fetch(`${stack.solarr}/api/v1${path}`, {
    method,
    headers: { 'X-Api-Key': stack.solarrKey, 'Content-Type': 'application/json' },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  })
  if (!result.ok) throw new Error(`${method} ${path}: ${result.status} ${await result.text()}`)
  return result.json()
}

/** The title's own menu is the page's first; History rows below have theirs. */
const titleMenu = /^More actions for /

async function keyboardActivate(page, locator) {
  await locator.focus()
  await page.keyboard.press('Enter')
}

/**
 * The review is a dialog the title's menu opens (ADR-0052); an
 * unresolved latest operation also has a button of its own beside the menu.
 */
async function openReview(page, state) {
  if (state === undefined) {
    await keyboardActivate(page, page.getByRole('button', { name: titleMenu }).first())
    await keyboardActivate(page, page.getByRole('menuitem', { name: 'Organize files' }))
  } else {
    await keyboardActivate(page, page.getByRole('button', { name: `Organize files, ${state}`, exact: true }))
  }
  const dialog = page.getByRole('dialog', { name: 'Organize files' })
  await dialog.waitFor()
  return dialog
}

async function terminal(id) {
  for (let attempt = 0; attempt < 100; attempt += 1) {
    const operation = await request(`/file-organization/${id}`)
    if (!['queued', 'running'].includes(operation.state)) return operation
    await new Promise((resolve) => setTimeout(resolve, 50))
  }
  throw new Error('file organization did not settle in five seconds')
}

async function verifyWidth(page, outDirectory) {
  const overflow = await page.evaluate(() => ({
    viewport: innerWidth,
    width: document.documentElement.scrollWidth,
    elements: [...document.querySelectorAll('body *')]
      .filter((element) => element.getBoundingClientRect().right > innerWidth)
      .slice(0, 12)
      .map((element) => ({ tag: element.tagName, class: element.className, text: element.textContent.slice(0, 100), right: element.getBoundingClientRect().right })),
  }))
  if (overflow.width > overflow.viewport) {
    await page.screenshot({ path: `${outDirectory}/file-organization-overflow.png`, fullPage: true, animations: 'disabled' })
    throw new Error(`organization result overflows viewport: ${JSON.stringify(overflow)}`)
  }
}

export async function fileOrganization(page, outDirectory) {
  const library = process.env.WEB_VERIFY_LIBRARY
  if (!library) throw new Error('file organization needs its disposable library')
  const target = { owner: 'tv', key: 'verify-organization' }
  const folder = `${library}/Verify Organization`
  const incoming = `${library}/organization-incoming`
  mkdirSync(incoming, { recursive: true })
  mkdirSync(folder, { recursive: true })
  const roots = await request('/root-folders')
  let root = roots.find((value) => value.path === library)
  if (!root) root = await request('/root-folders', 'POST', { path: library })
  await request('/series', 'POST', {
    key: target.key, title: 'Verify Organization',
    details: { path: folder, root_folder: root.path },
    episodes: [1, 2, 3, 4].map((number) => ({ key: `e${number}`, season: 1, number })),
  })
  const inputs = [
    { path: 'Verify.Organization.S01E01E02.mkv', item_keys: ['e1', 'e2'] },
    { path: 'Verify.Organization.S01E03.mkv', item_keys: ['e3'] },
    { path: 'Verify.Organization.S01E04.mkv', item_keys: ['e4'] },
  ]
  for (const input of inputs) writeFileSync(`${incoming}/${input.path}`, `bytes:${input.path}`)
  const imported = await request('/manual-import', 'POST', {
    folder: incoming, files: inputs.map((input) => ({ ...input, target: `${target.owner}/${target.key}` })),
  })
  if (imported.imported !== 3) throw new Error(`fixture imports failed: ${JSON.stringify(imported)}`)
  const before = await request('/item-files?target=tv/verify-organization')
  const packSource = before.find((file) => file.item === 'e1').path
  const sibling = `${library}/retained-download.mkv`
  linkSync(packSource, sibling)
  const originalInode = statSync(packSource).ino
  await request('/naming/tv', 'PUT', {
    values: { standard_episode: '{Series Title} - S{season:00}E{episode:00} - Organized' },
  })

  await open(page, `${stack.solarr}/library/tv/${target.key}`)
  // Opening the review is what asks for the preview.
  const previewResponse = page.waitForResponse((response) =>
    response.url().endsWith('/file-organization/preview') && response.request().method() === 'POST')
  await openReview(page)
  const preview = await (await previewResponse).json()
  if (preview.entries.length !== 3 || preview.entries.some((entry) => entry.status !== 'ready')) {
    throw new Error(`preview did not group three physical files: ${JSON.stringify(preview)}`)
  }
  const pack = preview.entries.find((entry) => entry.item_keys.includes('e1'))
  const skipped = preview.entries.find((entry) => entry.item_keys.includes('e3'))
  const failed = preview.entries.find((entry) => entry.item_keys.includes('e4'))
  await page.getByText('Now', { exact: true }).first().waitFor()
  await page.getByText('Becomes', { exact: true }).first().waitFor()
  if (pack.item_keys.length !== 2) throw new Error('multi-episode file was split')
  const skippedBox = page.getByRole('checkbox', { name: `Select ${skipped.source} for organization`, exact: true })
  await skippedBox.focus()
  await page.keyboard.press('Space')
  // An external file appears after preview: execution must retain it and report a failure.
  writeFileSync(failed.destination, 'unrelated collision')
  const applyResponse = page.waitForResponse((response) =>
    response.url().endsWith(`/file-organization/${preview.id}/apply`) && response.request().method() === 'POST')
  await keyboardActivate(page, page.getByRole('button', { name: 'Apply 2 files', exact: true }))
  if ((await applyResponse).status() !== 202) throw new Error('organization approval was refused')
  const partial = await terminal(preview.id)
  if (partial.state !== 'partial' || partial.entries.find((entry) => entry.id === pack.id).status !== 'moved') {
    throw new Error(`expected retained partial result: ${JSON.stringify(partial)}`)
  }
  if (readFileSync(failed.destination, 'utf8') !== 'unrelated collision' || !existsSync(failed.source)) {
    throw new Error('collision replaced a file or lost the source')
  }
  if (!existsSync(skipped.source) || existsSync(skipped.destination)) throw new Error('unselected file moved')
  if (existsSync(pack.source) || statSync(pack.destination).ino !== originalInode || statSync(sibling).ino !== originalInode) {
    throw new Error('move lost or copied the external hardlink')
  }
  await page.reload()
  // A partial latest operation stays named on the action after a reload.
  await openReview(page, 'Some files failed')
  const retry = page.getByRole('button', { name: 'Retry failed files', exact: true })
  await retry.waitFor()
  await verifyWidth(page, outDirectory)
  await page.screenshot({ path: `${outDirectory}/file-organization-partial.png`, fullPage: true, animations: 'disabled' })
  unlinkSync(failed.destination)
  const retryResponse = page.waitForResponse((response) =>
    response.url().endsWith(`/file-organization/${preview.id}/retry`) && response.request().method() === 'POST')
  await keyboardActivate(page, retry)
  if ((await retryResponse).status() !== 202) throw new Error('organization retry was refused')
  const completed = await terminal(preview.id)
  if (completed.state !== 'completed') throw new Error(`retry failed: ${JSON.stringify(completed)}`)
  const after = await request('/item-files?target=tv/verify-organization')
  for (const previous of before) {
    const current = after.find((file) => file.item === previous.item)
    const planned = preview.entries.find((entry) => entry.item_keys.includes(previous.item))
    const expected = planned.id === skipped.id ? planned.source : planned.destination
    if (current.target !== previous.target || current.path !== expected ||
        current.quality !== previous.quality || current.release_title !== previous.release_title ||
        current.acquisition !== previous.acquisition || JSON.stringify(current.revision) !== JSON.stringify(previous.revision)) {
      throw new Error('file identity/path/provenance was not retained')
    }
    const input = inputs.find((value) => value.item_keys.includes(previous.item))
    if (readFileSync(expected, 'utf8') !== `bytes:${input.path}`) throw new Error('managed bytes changed')
  }
  await page.reload()
  const review = await openReview(page)
  // The new look finds only the file that was left alone; the run stays on record.
  await review.getByText('3 files, 2 already named right', { exact: true }).waitFor()
  await keyboardActivate(page, review.getByLabel('Recent organization operation'))
  await keyboardActivate(page, page.getByRole('option', { name: /· Completed$/ }))
  await review.getByText(pack.destination.split('/').at(-1), { exact: true }).first().waitFor()
  await verifyWidth(page, outDirectory)
  await page.screenshot({ path: `${outDirectory}/file-organization-completed.png`, fullPage: true, animations: 'disabled' })
  await page.keyboard.press('Escape')
  await review.waitFor({ state: 'hidden' })
  const focused = await page.evaluate(() => document.activeElement?.getAttribute('aria-label'))
  if (!titleMenu.test(focused ?? '')) throw new Error(`focus did not return to the title menu: ${focused}`)
  const accessibilityResults = await accessibility(page, [`/library/tv/${target.key}`])
  return { accessibility: accessibilityResults, groupedItems: 4, physicalFiles: 3, moved: 2, unselectedPreserved: true, hardlinkPreserved: true, collisionPreserved: true, reloadAndRetry: true, keyboard: true }
}
