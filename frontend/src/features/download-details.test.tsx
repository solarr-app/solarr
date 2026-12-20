import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { QueueRow, RejectionCategory } from '../api/reads'
import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp } from '../test/render'
import { DownloadDetails, RejectionSummary, sharedFolder } from './download-details'

const row: QueueRow = {
  downloadClient: 'qbittorrent',
  importFailures: [],
  id: 'acq-1',
  indexer: 'prowlarr',
  itemSummary: '',
  items: ['s01e01'],
  key: 'babylon-5',
  message: 'transfer started',
  owner: 'tv',
  quality: 'webdl-1080p',
  rejections: [],
  releaseSize: 4 * 1024 ** 3,
  releaseTitle: 'Babylon.5.S01E01.1080p.WEB-DL-GRP',
  state: 'grabbed',
  target: 'tv/babylon-5',
  title: 'Babylon 5',
}

const files = Array.from(
  { length: 12 },
  (_, index) => `Babylon 5/Season 01/Babylon.5.S01E${String(index + 1).padStart(2, '0')}.mkv`,
)

const detailed = {
  available: true,
  message: 'downloading',
  stalled: false,
  state: 'downloading',
  telemetry: {
    download_speed: 1024 ** 2,
    eta_seconds: 3661,
    file_names: files,
    name: 'Babylon.5.S01.1080p.WEB-DL-GRP',
    peers: 6,
    progress: 0.25,
    ratio: 0.75,
    remaining_bytes: 3 * 1024 ** 3,
    seeds: 12,
    total_bytes: 4 * 1024 ** 3,
    // A tracker listed per tier comes back once per tier.
    tracker_hosts: [
      ...Array.from({ length: 11 }, (_, index) => `t${String(index + 1).padStart(2, '0')}.example`),
      't01.example',
      't02.example',
    ],
    upload_speed: 256 * 1024,
  },
}

function stubDownload() {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      requests.push(request.clone())
      return Promise.resolve(Response.json(detailed))
    }),
  )
  return requests
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('asks the client for files and trackers only while the dialog is open', async () => {
  const requests = stubDownload()
  const user = userEvent.setup()

  const { container } = renderApp(<DownloadDetails row={row} />)

  const open = await screen.findByRole('button', { name: 'Details for Babylon 5' })
  expect(requests).toHaveLength(0)

  await user.tab()
  expect(open).toHaveFocus()
  await user.keyboard('{Enter}')
  const dialog = await screen.findByRole('dialog', { name: 'Download details' })
  expect(await within(dialog).findByText('Babylon.5.S01.1080p.WEB-DL-GRP')).toBeInTheDocument()
  expect(new URL(requests[0]?.url ?? 'http://invalid').searchParams.get('details')).toBe('true')
  await expectNoAccessibilityViolations(container)

  await user.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  await waitFor(() => expect(open).toHaveFocus())
  const asked = requests.length
  await new Promise((resolve) => setTimeout(resolve, 50))
  expect(requests).toHaveLength(asked)
})

test('trackers are named once each, and long lists expand in place', async () => {
  stubDownload()
  const user = userEvent.setup()

  renderApp(<DownloadDetails row={row} />)

  await user.click(await screen.findByRole('button', { name: 'Details for Babylon 5' }))
  const trackers = await screen.findByTestId('download-trackers-acq-1')
  // Eleven distinct hosts out of thirteen listed; eight shown.
  expect(within(trackers).getAllByRole('listitem')).toHaveLength(8)
  expect(within(trackers).getAllByText('t01.example')).toHaveLength(1)
  await user.click(screen.getByRole('button', { name: 'Show all 11' }))
  expect(within(trackers).getAllByRole('listitem')).toHaveLength(11)

  // A season pack's shared folder is stated once; each line is the file.
  expect(screen.getByText('In Babylon 5/Season 01/')).toBeInTheDocument()
  const fileList = screen.getByTestId('download-files-acq-1')
  expect(within(fileList).getAllByRole('listitem')).toHaveLength(5)
  expect(within(fileList).getByText('Babylon.5.S01E01.mkv')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Show all 12' }))
  expect(within(fileList).getAllByRole('listitem')).toHaveLength(12)
  await user.click(
    within(fileList.parentElement as HTMLElement).getByRole('button', { name: 'Show fewer' }),
  )
  expect(within(fileList).getAllByRole('listitem')).toHaveLength(5)
})

test('refused releases are grouped by reason, each reason stated once', async () => {
  const refused = (title: string, reason: string, category: RejectionCategory) => ({
    category,
    indexer: 'controlled',
    reason,
    title,
  })
  const cutoff = 'the present WEBDL-1080p file already meets the cutoff'
  const failed: QueueRow = {
    ...row,
    rejections: [
      ...Array.from({ length: 7 }, (_, index) =>
        refused(`Babylon.5.S01E01.Refused.${index}-GRP`, cutoff, 'not_upgrade'),
      ),
      refused('Babylon.5.S01E01.CAM-GRP', "quality CAM is not allowed by profile 'Any'", 'quality'),
      // The same release refused twice is listed twice.
      refused('Babylon.5.S01E01.CAM-GRP', "quality CAM is not allowed by profile 'Any'", 'quality'),
    ],
    state: 'failed',
  }
  const user = userEvent.setup()

  renderApp(
    <>
      <RejectionSummary row={failed} />
      <DownloadDetails row={failed} />
    </>,
  )

  expect(await screen.findByTestId('queue-rejection-summary-acq-1')).toHaveTextContent(
    '7 not an upgrade · 2 quality not in the profile',
  )
  // A failed entry polls no client.
  await user.click(screen.getByRole('button', { name: 'Details for Babylon 5' }))
  const dialog = await screen.findByRole('dialog', { name: 'Download details' })
  expect(within(dialog).queryByText('Transfer')).not.toBeInTheDocument()
  expect(within(dialog).getByRole('link', { name: 'Review quality profiles' })).toHaveAttribute(
    'href',
    '/settings/profiles',
  )
  const groups = within(within(dialog).getByTestId('queue-rejections-acq-1')).getAllByRole(
    'listitem',
  )
  // Two reasons, most common first; their releases nest under them.
  const reasons = groups.filter((group) => group.querySelector('p') !== null)
  expect(reasons.map((group) => group.querySelector('p')?.textContent)).toEqual([
    `7×${cutoff}`,
    "2×quality CAM is not allowed by profile 'Any'",
  ])
  expect(within(dialog).getAllByText(cutoff)).toHaveLength(1)
  expect(within(dialog).getAllByText('Babylon.5.S01E01.CAM-GRP')).toHaveLength(2)
  await user.click(within(dialog).getByRole('button', { name: 'Show all 7' }))
  expect(within(dialog).getByText('Babylon.5.S01E01.Refused.6-GRP')).toBeInTheDocument()
})

test('a row with nothing more to say has no details button', () => {
  renderApp(<DownloadDetails row={{ ...row, state: 'imported' }} />)
  expect(screen.queryByRole('button')).not.toBeInTheDocument()
})

test('the shared folder is whole path parts only', () => {
  expect(sharedFolder(['a/b/one.mkv', 'a/b/two.mkv'])).toBe('a/b/')
  expect(sharedFolder(['a/bc/one.mkv', 'a/bd/two.mkv'])).toBe('a/')
  expect(sharedFolder(['a/one.mkv', 'release.nfo'])).toBe('')
  expect(sharedFolder(['a/b/one.mkv'])).toBe('')
})
