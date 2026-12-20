import { act, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import type { QueueRow } from '../api/reads'
import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp } from '../test/render'
import { DownloadTransfer } from './download-transfer'

type DownloadAnswer = {
  available: boolean
  state: string | null
  message: string
  stalled: boolean
  telemetry: {
    name: string | null
    progress: number | null
    total_bytes: number | null
    remaining_bytes: number | null
    download_speed: number | null
    upload_speed: number | null
    eta_seconds: number | null
    seeds: number | null
    peers: number | null
    ratio: number | null
    tracker_hosts: string[]
    file_names: string[]
  } | null
}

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

const telemetry: DownloadAnswer = {
  available: true,
  message: 'downloading',
  stalled: false,
  state: 'downloading',
  telemetry: {
    download_speed: 1024 ** 2,
    eta_seconds: 3661,
    file_names: ['Babylon 5/Season 01/Babylon.5.S01E01.mkv', 'release.nfo'],
    name: 'Babylon.5.S01E01.1080p.WEB-DL-GRP',
    peers: 6,
    progress: 0.25,
    ratio: 0.75,
    remaining_bytes: 3 * 1024 ** 3,
    seeds: 12,
    total_bytes: 4 * 1024 ** 3,
    tracker_hosts: ['tracker.example', 'backup.example'],
    upload_speed: 256 * 1024,
  },
}

function stubDownload(
  answer: DownloadAnswer | ((requestNumber: number, request: Request) => DownloadAnswer | Response),
) {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((request: Request) => {
      requests.push(request.clone())
      const response = typeof answer === 'function' ? answer(requests.length, request) : answer
      return Promise.resolve(response instanceof Response ? response : Response.json(response))
    }),
  )
  return requests
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

test('reports measured progress, bytes, speed and ETA without rounding the progress control', async () => {
  const requests = stubDownload(telemetry)

  renderApp(<DownloadTransfer row={row} />)

  const progress = await screen.findByRole('progressbar', {
    name: `Download progress for ${row.releaseTitle ?? ''}`,
  })
  expect(progress).toHaveAttribute('max', '1')
  expect(progress).toHaveAttribute('value', '0.25')
  expect(screen.getByText('25%')).toBeInTheDocument()
  expect(screen.getByText('1GB of 4GB')).toBeInTheDocument()
  // What is left follows from done and total, so it is not a fact of its own.
  expect(screen.queryByText('3GB remaining')).not.toBeInTheDocument()
  expect(screen.getByText('Download: 1MB/s')).toBeInTheDocument()
  expect(screen.getByText('ETA: 1h 1m 1s')).toBeInTheDocument()
  expect(new URL(requests[0]?.url ?? 'http://invalid').pathname).toBe(
    '/api/v1/acquisitions/acq-1/download',
  )
  // The row reads the summary only; files and trackers are in the Detail
  // cell's dialog, so nothing here opens or toggles.
  expect(new URL(requests[0]?.url ?? 'http://invalid').searchParams.get('details')).toBe('false')
  expect(screen.queryByRole('button')).not.toBeInTheDocument()
})

test('marks a transfer the client reports stalled with an attention pill', async () => {
  stubDownload({
    ...telemetry,
    message: 'The download is stalled with no connections',
    stalled: true,
  })

  const { container } = renderApp(<DownloadTransfer row={row} />)

  const stalled = await screen.findByText('Stalled')
  expect(stalled).toHaveAttribute('data-tone', 'attention')
  expect(screen.getByText('Downloading / processing')).toBeInTheDocument()
  await expectNoAccessibilityViolations(container)
})

test('shows no stalled pill for a transfer that is moving', async () => {
  stubDownload(telemetry)

  renderApp(<DownloadTransfer row={row} />)

  await screen.findByRole('progressbar')
  expect(screen.queryByText('Stalled')).not.toBeInTheDocument()
})

test('keeps unreported measurements unknown instead of turning them into zeroes', async () => {
  stubDownload({
    ...telemetry,
    telemetry: {
      download_speed: null,
      eta_seconds: null,
      file_names: [],
      name: null,
      peers: null,
      progress: null,
      ratio: null,
      remaining_bytes: null,
      seeds: null,
      total_bytes: null,
      tracker_hosts: [],
      upload_speed: null,
    },
  })

  renderApp(<DownloadTransfer row={row} />)

  expect(await screen.findByText('Progress not reported')).toBeInTheDocument()
  // One statement that nothing was reported, not one per measurement; the
  // row's details dialog still states each one.
  expect(screen.queryByText('Not reported of Not reported')).not.toBeInTheDocument()
  expect(screen.queryByText('Download: Not reported')).not.toBeInTheDocument()
  expect(screen.queryByText(/^ETA/)).not.toBeInTheDocument()
  expect(screen.queryByText('0%')).not.toBeInTheDocument()
  expect(screen.queryByText(/0B/)).not.toBeInTheDocument()
})

test('an unavailable transfer recovers in place on the next poll, with no button per row', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const requests = stubDownload((requestNumber) =>
    requestNumber === 1
      ? {
          available: false,
          message: 'client did not answer',
          stalled: false,
          state: null,
          telemetry: null,
        }
      : telemetry,
  )
  renderApp(<DownloadTransfer row={row} />)

  expect(await screen.findByText('Live transfer unavailable')).toBeInTheDocument()
  expect(screen.queryByRole('button')).not.toBeInTheDocument()
  await act(async () => {
    await vi.advanceTimersByTimeAsync(5_000)
  })

  expect(await screen.findByRole('progressbar')).toHaveAttribute('value', '0.25')
  expect(requests).toHaveLength(2)
})

test('a failed poll removes stale progress until a refresh succeeds', async () => {
  vi.useFakeTimers()
  const requests = stubDownload((requestNumber) =>
    requestNumber === 1
      ? telemetry
      : Response.json({ detail: 'download client timed out' }, { status: 503 }),
  )

  renderApp(<DownloadTransfer row={row} />)

  await act(async () => {
    await vi.advanceTimersByTimeAsync(0)
  })
  expect(screen.getByRole('progressbar')).toHaveAttribute('value', '0.25')

  await act(async () => {
    await vi.advanceTimersByTimeAsync(5_000)
  })
  // React Query batches the observer notification after the request settles.
  await act(async () => {
    await vi.advanceTimersByTimeAsync(1)
  })

  expect(requests).toHaveLength(2)
  expect(screen.getByText('Live transfer unavailable')).toBeInTheDocument()
  expect(screen.queryByRole('progressbar')).not.toBeInTheDocument()
  expect(screen.queryByText('25%')).not.toBeInTheDocument()
})

test('terminal acquisitions do not ask the download client for telemetry', async () => {
  const requests = stubDownload(telemetry)

  renderApp(<DownloadTransfer row={{ ...row, state: 'imported' }} />)

  expect(await screen.findByText('No active transfer')).toBeInTheDocument()
  expect(requests).toHaveLength(0)
})

test('at most four rows occupy download requests and unmounting cancels queued work', async () => {
  type Pending = { request: Request; resolve: (response: Response) => void }
  const pending: Pending[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(
      (request: Request) =>
        new Promise<Response>((resolve, reject) => {
          pending.push({ request, resolve })
          request.signal.addEventListener('abort', () => {
            reject(request.signal.reason ?? new DOMException('aborted', 'AbortError'))
          })
        }),
    ),
  )
  const rows = Array.from({ length: 6 }, (_unused, index) => ({
    ...row,
    id: `acq-${index + 1}`,
    releaseTitle: `Release ${index + 1}`,
  }))

  const rendered = renderApp(
    <>
      {rows.map((transferRow) => (
        <DownloadTransfer key={transferRow.id} row={transferRow} />
      ))}
    </>,
  )

  await waitFor(() => expect(pending).toHaveLength(4))
  expect(pending.map(({ request }) => new URL(request.url).pathname.split('/').at(-2))).toEqual([
    'acq-1',
    'acq-2',
    'acq-3',
    'acq-4',
  ])

  await act(async () => {
    pending[0]?.resolve(Response.json(telemetry))
  })
  await waitFor(() => expect(pending).toHaveLength(5))
  expect(new URL(pending[4]?.request.url ?? 'http://invalid').pathname).toContain('/acq-5/')

  rendered.unmount()

  await waitFor(() => {
    expect(pending.slice(1).every(({ request }) => request.signal.aborted)).toBe(true)
  })
  // Let each rejected in-flight request free its slot. A queued sixth query
  // would start here if unmount had not aborted it while it waited.
  await act(async () => {
    await Promise.resolve()
    await Promise.resolve()
  })
  expect(pending).toHaveLength(5)
})
