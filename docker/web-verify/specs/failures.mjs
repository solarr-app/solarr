/** Browser-visible operational failures, corrections, and committed recovery. */

import { chmodSync, rmSync, statSync } from 'node:fs'
import { isAbsolute, relative, resolve, sep } from 'node:path'

import { stack } from './journeys.mjs'

const LONG = 120_000
const QBITTORRENT_PASSWORD = 'solarr-tracer'
const LIBRARY = resolve(process.env.WEB_VERIFY_LIBRARY ?? '/library')

function require(condition, message) {
  if (!condition) throw new Error(message)
}

function controlledLibraryPath(value, subject) {
  require(typeof value === 'string' && value.length > 0, `${subject} has no path`)
  const candidate = resolve(value)
  const beneath = relative(LIBRARY, candidate)
  require(
    beneath.length > 0 && beneath !== '..' && !beneath.startsWith(`..${sep}`) && !isAbsolute(beneath),
    `refusing to change ${subject} outside ${LIBRARY}: ${candidate}`,
  )
  return candidate
}

async function native(path, { body, method = 'GET' } = {}) {
  const answer = await fetch(`${stack.solarr}/api/v1${path}`, {
    body: body === undefined ? undefined : JSON.stringify(body),
    headers: {
      'Content-Type': 'application/json',
      'X-Api-Key': stack.solarrKey,
    },
    method,
  })
  const payload = answer.status === 204 ? null : await answer.json()
  if (!answer.ok) {
    throw new Error(`native ${method} ${path} answered ${answer.status}: ${JSON.stringify(payload)}`)
  }
  return payload
}

function targetPath(target) {
  return `/library/${target.owner}/${target.key}`
}

async function targetNamed(title) {
  const library = await native('/library?page_size=50')
  const target = library.items.find((row) => row.title === title)
  require(target !== undefined, `the populated fixture has no ${title} target`)
  return native(targetPath(target))
}

async function removeQueueFor(target) {
  const queue = await native(`/queue?page_size=50&target=${encodeURIComponent(target.target)}`)
  for (const row of queue.items) {
    // A prior interrupted verification may leave a real transfer active. Clear
    // only that unsafe setup residue. Terminal failures and imports remain as
    // the operator history this lane is specifically proving survives retries.
    if (row.state === 'grabbed') {
      await native(`/acquisitions/${encodeURIComponent(row.id)}`, { method: 'DELETE' })
    }
  }
}

/** Make one existing target missing without using the browser to claim recovery. */
async function prepareMissing(title, itemLabel) {
  let target = await targetNamed(title)
  await removeQueueFor(target)
  const item = target.items.find((candidate) => candidate.label === itemLabel)
  require(item !== undefined, `${title} has no ${itemLabel}`)
  if (item.file !== null) {
    await native(
      `/item-files/${encodeURIComponent(target.owner)}/${encodeURIComponent(target.key)}/${encodeURIComponent(item.key)}`,
      { method: 'DELETE' },
    )
    rmSync(controlledLibraryPath(item.file.path, `${title} ${itemLabel} file`), { force: true })
  }
  target = await native(targetPath(target))
  const prepared = target.items.find((candidate) => candidate.label === itemLabel)
  require(prepared?.file === null, `${title} ${itemLabel} still has a recorded file`)
  return { item: prepared, target }
}

async function configureIndexer(url, enabled = true) {
  return native('/indexers/controlled-fixture', {
    body: {
      config_schema_version: 1,
      configuration: { api_key: stack.fixtureKey, url },
      enabled,
      key: 'controlled-fixture',
      name: 'Controlled fixture',
      plugin_id: 'org.solarr.torznab',
    },
    method: 'PUT',
  })
}

async function configureDownloadClient(enabled) {
  return native('/download-clients/qbittorrent', {
    body: {
      config_schema_version: 1,
      configuration: {
        password: QBITTORRENT_PASSWORD,
        url: stack.qbittorrent,
        username: 'admin',
      },
      enabled,
      key: 'qbittorrent',
      name: 'qBittorrent',
      plugin_id: 'org.solarr.qbittorrent',
    },
    method: 'PUT',
  })
}

async function chooseItem(page, target, itemLabel) {
  await page.goto(`${stack.solarr}${targetPath(target)}`, { waitUntil: 'domcontentloaded' })
  if (target.items.length === 1) {
    // A one-item title has nothing to choose: its Search takes the item.
    await page.getByRole('button', { name: 'Search', exact: true }).waitFor({ timeout: LONG })
    return
  }
  // Every section starts folded; which one holds the item is the host's to say.
  const folded = page.locator('[data-testid^="target-group-"] h3 button[aria-expanded="false"]')
  await page.locator('[data-testid="target-items"], [data-testid="target-groups"]').first().waitFor({ timeout: LONG })
  while (await folded.count() > 0) await folded.first().click()
  const choice = page.getByRole('checkbox', { name: `Choose ${itemLabel}` })
  await choice.waitFor({ state: 'attached', timeout: LONG })
  await choice.focus()
  await choice.press(' ')
}

async function startAutomaticSearch(page, target, itemLabel) {
  await chooseItem(page, target, itemLabel)
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  // The outcome shows inline in the section that searched, newest first.
  const outcomes =
    /^(Download started|Download already started|Download status unknown|No matching download started|Search failed)$/
  const newest = page
    .getByRole('main')
    .locator('li')
    .filter({ has: page.getByText(outcomes) })
    .first()
  const outcome = newest.getByText(outcomes)
  try {
    await outcome.waitFor({ state: 'visible', timeout: LONG })
  } catch (error) {
    // An outcome that never shows is either a search the host never finished
    // or one the page never heard about: the host's own record says which.
    const operations = await native(
      `/search-operations?limit=5&target=${encodeURIComponent(target.target)}`,
    ).catch((reason) => `(unreadable: ${String(reason?.message ?? reason)})`)
    throw new Error(
      `${error.message}\nnewest row: ${await newest.innerText().catch(() => '(gone)')}\n` +
        `host search operations: ${JSON.stringify(operations)}`,
    )
  }
  const text = (await newest.innerText()).trim()
  return /^Download (started|already started)$/.test((await outcome.textContent()).trim())
    ? `Downloading: ${text}`
    : `Failed: ${text}`
}

async function acquisitionIds(target) {
  const queue = await native(`/queue?page_size=50&target=${encodeURIComponent(target.target)}`)
  return new Set(queue.items.map((row) => row.id))
}

async function newlyCreatedAcquisition(target, previous) {
  const queue = await native(`/queue?page_size=50&target=${encodeURIComponent(target.target)}`)
  const row = queue.items.find((candidate) => !previous.has(candidate.id))
  require(row !== undefined, `no new acquisition was recorded for ${target.title}`)
  return row
}

/** Each plugin kind's Settings section, by the host's kind word. */
const providerSections = {
  'download-client': '/settings/download-clients',
  indexer: '/settings/indexers',
  'media-server': '/settings/media-servers',
  'metadata-provider': '/settings/metadata-sources',
  notifier: '/settings/connect',
}

async function editProvider(page, { fields = {}, kind, name, shouldEnable = false }) {
  const section = providerSections[kind]
  require(section !== undefined, `no Settings section for provider kind ${kind}`)
  await page.goto(`${stack.solarr}${section}`, {
    waitUntil: 'domcontentloaded',
  })
  await page.getByRole('button', { name: `Edit ${name}` }).click()
  const editor = page.getByRole('dialog', { name: `Edit ${name}` })
  await editor.waitFor({ state: 'visible', timeout: LONG })
  for (const [field, value] of Object.entries(fields)) {
    await editor.getByLabel(field, { exact: true }).fill(value)
  }
  if (shouldEnable) {
    const enabled = editor.getByRole('checkbox', { name: 'Enabled', exact: true })
    if (!(await enabled.isChecked())) {
      await enabled.focus()
      await enabled.press(' ')
    }
  }
  await editor.getByRole('button', { name: 'Test', exact: true }).click()
  await editor.getByText('Reached it', { exact: true }).waitFor({ timeout: LONG })
  await editor.getByRole('button', { name: 'Save', exact: true }).click()
  await editor.waitFor({ state: 'hidden', timeout: LONG })
  return { enabled: shouldEnable || undefined, name, tested: true }
}

async function retryFromQueue(page, failed) {
  await page.goto(`${stack.solarr}/queue?state=failed`, { waitUntil: 'domcontentloaded' })
  const target = { target: failed.target, title: failed.title }
  const previous = await acquisitionIds(target)
  await page
    .locator(`[data-acquisition="${failed.id}"]`)
    .getByRole('button', { name: /^Retry / })
    .click()
  // The outcome names no id; the new attempt is the host's new row.
  const outcome = page.getByText('Started again as a new download (Downloading).', { exact: true }).first()
  await outcome.waitFor({ state: 'visible', timeout: LONG })
  const said = (await outcome.innerText()).trim()
  const { id } = await newlyCreatedAcquisition(target, previous)
  return { id, outcome: said }
}

/** Wait until the host's own record of a download satisfies `reached`. */
async function acquisitionUntil(page, id, what, reached) {
  const deadline = Date.now() + 240_000
  let record
  while (Date.now() < deadline) {
    record = await native(`/acquisitions/${encodeURIComponent(id)}`)
    if (reached(record)) return record
    require(record.state === 'grabbed', `acquisition ${id} became ${record.state}: ${record.message}`)
    await page.waitForTimeout(1_000)
  }
  throw new Error(`acquisition ${id} was never ${what}: ${record?.state}, ${record?.message}`)
}

/** The host imports a finished download by itself. */
async function imported(page, id) {
  const record = await acquisitionUntil(page, id, 'imported', ({ state }) => state === 'imported')
  return `Imported: ${record.message}`
}

async function historyEntry(page, acquisitionId, state, message) {
  // The acquisition id lives only in the entry's technical details.
  const summary = page
    .locator(`details:has([data-testid^="history-detail-${acquisitionId}-"]) > summary`)
    .first()
  await summary.waitFor({ state: 'visible', timeout: LONG })
  const entry = summary.locator('xpath=../..')
  await entry.getByText(state, { exact: true }).first().waitFor({ timeout: LONG })
  if (message.length > 0) {
    await summary.click()
    await entry.getByText(message, { exact: false }).first().waitFor({ timeout: LONG })
  }
  return (await entry.innerText()).trim()
}

async function committed(page, target, itemLabel, acquisitionId, failed) {
  await page.goto(`${stack.solarr}${targetPath(target)}`, { waitUntil: 'domcontentloaded' })
  // A title that is its one item has a File section; others count theirs.
  await (target.items.length === 1
    ? page.getByRole('button', { name: /^Remove file: / })
    : page.getByText(`${target.items.length} of ${target.items.length} with files`)
  ).waitFor({ timeout: LONG })
  await page.goto(`${stack.solarr}/history`, { waitUntil: 'domcontentloaded' })
  const failedHistoryVisible = await historyEntry(page, failed.id, 'Failed', failed.message)
  const importedHistoryVisible = await historyEntry(page, acquisitionId, 'Imported', '')
  const detail = await native(targetPath(target))
  const item = detail.items.find((candidate) => candidate.label === itemLabel)
  require(item?.file?.acquisition === acquisitionId, `${itemLabel} was not committed by ${acquisitionId}`)
  const history = await native(`/acquisitions/${encodeURIComponent(acquisitionId)}/history`)
  require(history.at(-1)?.state === 'imported', `${acquisitionId} has no committed import history`)
  const preservedFailure = await native(`/acquisitions/${encodeURIComponent(failed.id)}`)
  require(preservedFailure.state === 'failed', `${failed.id} was replaced instead of preserved`)
  const failedHistory = await native(`/acquisitions/${encodeURIComponent(failed.id)}/history`)
  require(failedHistory.at(-1)?.state === 'failed', `${failed.id} lost its failure history`)
  return {
    acquisition: acquisitionId,
    failedAcquisitionPreserved: failed.id,
    failedHistoryStates: failedHistory.map((entry) => entry.state),
    failedHistoryVisible,
    filePath: item.file.path,
    historyStates: history.map((entry) => entry.state),
    importedHistoryVisible,
    summary: `${detail.file_count} of ${detail.item_count} with files`,
  }
}

/** A failed authoritative status read never exposes or submits an idle search. */
export async function unavailableSearchStatus(page) {
  const target = await targetNamed('Blade Runner')
  let submissions = 0
  const countSubmission = (request) => {
    if (
      request.method() === 'POST' &&
      new URL(request.url()).pathname === '/api/v1/search-operations'
    )
      submissions += 1
  }
  const refuseStatus = async (route) => {
    if (route.request().method() === 'GET') {
      await route.abort('connectionfailed')
      return
    }
    await route.continue()
  }
  page.on('request', countSubmission)
  await page.route('**/api/v1/search-operations?*', refuseStatus)
  try {
    await chooseItem(page, target, target.items[0].label)
    await page.getByText('Automatic search status unavailable', { exact: true }).waitFor({
      timeout: LONG,
    })
    const search = page.getByRole('button', { name: 'Search', exact: true })
    require(!(await search.isEnabled()), 'automatic Search remained enabled without host status')
    require(submissions === 0, `status failure submitted ${submissions} automatic searches`)
    return { searchDisabled: true, submissions, target: target.target }
  } finally {
    await page.unroute('**/api/v1/search-operations?*', refuseStatus)
    page.off('request', countSubmission)
  }
}

/** Diagnose an unreachable indexer, correct it in Settings, and retry the failed row. */
export async function unavailableIndexer(page) {
  const { target } = await prepareMissing('Show Name', 'S01E01')
  await configureDownloadClient(true)
  await configureIndexer('http://fixture:9080/unavailable')
  let failed
  try {
    const previous = await acquisitionIds(target)
    const visibleFailure = await startAutomaticSearch(page, target, 'S01E01')
    require(
      visibleFailure.includes('all eligible indexers unavailable: controlled'),
      `indexer diagnosis was not visible: ${visibleFailure}`,
    )
    failed = await newlyCreatedAcquisition(target, previous)
    require(failed.state === 'failed', `new indexer acquisition is ${failed.state}, not failed`)
    require(
      failed.message.includes('unavailable: controlled'),
      `new indexer acquisition has the wrong diagnosis: ${failed.message}`,
    )
    const correction = await editProvider(page, {
      fields: { URL: `${stack.fixture}/torznab` },
      kind: 'indexer',
      name: 'Controlled fixture',
    })
    const retry = await retryFromQueue(page, failed)
    const importOutcome = await imported(page, retry.id)
    return {
      committed: await committed(page, target, 'S01E01', retry.id, failed),
      correction,
      diagnosis: visibleFailure,
      importOutcome,
      retry: retry.outcome,
    }
  } finally {
    await configureIndexer(`${stack.fixture}/torznab`)
  }
}

/** Show a disabled client failure, enable and test it in Settings, then retry safely. */
export async function disabledDownloadClient(page) {
  const { target } = await prepareMissing('Blade Runner', 'Blade Runner')
  await configureIndexer(`${stack.fixture}/torznab`)
  await configureDownloadClient(false)
  let failed
  try {
    await page.goto(`${stack.solarr}/settings/download-clients`, {
      waitUntil: 'domcontentloaded',
    })
    // A disabled instance's status is its one Disabled pill, in the
    // reader's words rather than the host's status word.
    await page
      .getByTestId('provider-instances')
      .getByText('Disabled', { exact: true })
      .first()
      .waitFor({ timeout: LONG })
    const previous = await acquisitionIds(target)
    const visibleFailure = await startAutomaticSearch(page, target, 'Blade Runner')
    require(
      visibleFailure.includes("no download client accepts protocol 'torrent'"),
      `download-client diagnosis was not visible: ${visibleFailure}`,
    )
    failed = await newlyCreatedAcquisition(target, previous)
    require(failed.state === 'failed', `new client acquisition is ${failed.state}, not failed`)
    require(
      failed.message.includes("no download client accepts protocol 'torrent'"),
      `new client acquisition has the wrong diagnosis: ${failed.message}`,
    )
    const correction = await editProvider(page, {
      kind: 'download-client',
      name: 'qBittorrent',
      shouldEnable: true,
    })
    const retry = await retryFromQueue(page, failed)
    const importOutcome = await imported(page, retry.id)
    return {
      committed: await committed(page, target, 'Blade Runner', retry.id, failed),
      correction,
      diagnosis: visibleFailure,
      importOutcome,
      retry: retry.outcome,
    }
  } finally {
    await configureDownloadClient(true)
  }
}

/**
 * An import the library folder refuses is held, not failed: the queue says why,
 * and once the folder can be written the host imports the same download itself.
 */
export async function failedImport(page) {
  const refusal = /permission|read-only|denied/i
  const { target } = await prepareMissing('Blade Runner', 'Blade Runner')
  await configureIndexer(`${stack.fixture}/torznab`)
  await configureDownloadClient(true)
  const directory = controlledLibraryPath(target.details?.path, 'Blade Runner target directory')
  const originalMode = statSync(directory).mode & 0o777
  const previous = await acquisitionIds(target)
  chmodSync(directory, 0o555)
  let held
  try {
    const started = await startAutomaticSearch(page, target, 'Blade Runner')
    require(started.startsWith('Downloading: '), `the read-only setup did not start: ${started}`)
    const grabbed = await newlyCreatedAcquisition(target, previous)
    held = await acquisitionUntil(page, grabbed.id, 'held', (record) => refusal.test(record.message))
    require(held.state === 'grabbed', `the refused import ended ${held.state} instead of waiting`)
    await page.goto(`${stack.solarr}/queue`, { waitUntil: 'domcontentloaded' })
    // The id marks the row's actions; the reason is in another cell of the row.
    const row = page
      .locator(`[data-acquisition="${held.id}"]`)
      .locator('xpath=ancestor::tr[1] | ancestor::li[1]')
    await row.getByText('Import waiting', { exact: true }).waitFor({ timeout: LONG })
    await row.getByText(refusal).first().waitFor({ timeout: LONG })
  } finally {
    chmodSync(directory, originalMode)
  }

  const importOutcome = await imported(page, held.id)
  const detail = await native(targetPath(target))
  require(
    detail.items[0]?.file?.acquisition === held.id,
    `Blade Runner was not committed by ${held.id}`,
  )
  const history = await native(`/acquisitions/${encodeURIComponent(held.id)}/history`)
  require(history.at(-1)?.state === 'imported', `${held.id} has no committed import history`)
  return {
    correction: `restored write permission on ${directory}`,
    diagnosis: held.message,
    filePath: detail.items[0].file.path,
    historyStates: history.map((entry) => entry.state),
    importOutcome,
  }
}

export const failureJourneys = {
  unavailableSearchStatus,
  unavailableIndexer,
  disabledDownloadClient,
  failedImport,
}
