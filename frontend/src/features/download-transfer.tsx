import { useQuery } from '@tanstack/react-query'

import { downloadQuery } from '../api/queries'
import type { QueueRow } from '../api/reads'
import { useI18n } from '../i18n/i18n-context'
import { Fact, FactLine, StatusPill } from '../ui'

/** Mounted only for visible active rows: terminal acquisitions never poll a client. */
export function DownloadTransfer({ row }: Readonly<{ row: QueueRow }>) {
  const { t } = useI18n()
  return row.state === 'grabbed' ? (
    <LiveTransfer row={row} />
  ) : (
    <span className="text-fg-muted">{t('download.inactive')}</span>
  )
}

function LiveTransfer({ row }: Readonly<{ row: QueueRow }>) {
  // The summary read only: the client's facts beyond progress are in the
  // row's details dialog.
  const query = useQuery(downloadQuery(row.id))
  const { t, formatFileSize, formatNumber } = useI18n()
  if (query.isPending) return <span className="text-fg-muted">{t('download.loading')}</span>
  // A failed refresh must not silently leave an old percentage looking live.
  // No refresh button: the read polls every five seconds, failed or not, so
  // a button on every row repeated what the page already does.
  if (query.isError || !query.data?.available) {
    return <span className="text-status-attention">{t('download.unavailable')}</span>
  }
  const { state, stalled, telemetry } = query.data
  const unknown = t('download.unknown')
  const size = (value: number | null | undefined) =>
    value == null ? unknown : formatFileSize(value)
  const speed = (value: number | null | undefined) =>
    value == null ? unknown : t('download.rate', { size: formatFileSize(value) })
  const total = telemetry?.total_bytes
  const remaining = telemetry?.remaining_bytes
  const completed = total != null && remaining != null ? Math.max(0, total - remaining) : null
  const progress = telemetry?.progress
  const eta = telemetry?.eta_seconds
  const status =
    state === 'completed'
      ? t('download.completed')
      : state === 'failed'
        ? t('download.failed')
        : state === 'queued'
          ? t('download.queued')
          : t('download.downloading')

  return (
    // Measurements read as one fact line under the bar rather than a line
    // each: a queue row is scanned for "how far and how long", and eight
    // stacked lines made every active row taller than the screen on a phone.
    <div className="grid min-w-44 gap-1 text-body-sm">
      <div className="flex flex-wrap gap-1">
        <StatusPill
          tone={state === 'failed' ? 'critical' : state === 'completed' ? 'ok' : 'active'}
        >
          {status}
        </StatusPill>
        {/* The client says no source can feed it (ADR-0064); the reason is the
            client state in the row's details. */}
        {stalled ? <StatusPill tone="attention">{t('download.stalled')}</StatusPill> : null}
      </div>
      {progress == null ? (
        <span>{t('download.progressUnknown')}</span>
      ) : (
        <div className="flex min-w-0 items-center gap-2">
          <progress
            aria-label={t('download.progress', {
              title: row.releaseTitle || row.title || t('queue.unknownTitle'),
            })}
            className="h-2 min-w-16 flex-1 accent-accent"
            max={1}
            value={progress}
          />
          <span className="font-mono tabular-nums">
            {formatNumber(progress, { style: 'percent', maximumFractionDigits: 1 })}
          </span>
        </div>
      )}
      {/* Only what the client reported: a fact it did not report is left
        out rather than stated as "Not reported" four times, and what is left
        follows from the rest (remaining from done and total; when it was
        observed from the five-second poll the page states). */}
      <FactLine>
        {completed == null || total == null ? null : (
          <Fact>{t('download.bytes', { completed: size(completed), total: size(total) })}</Fact>
        )}
        {telemetry?.download_speed == null ? null : (
          <Fact>{t('download.speed', { speed: speed(telemetry.download_speed) })}</Fact>
        )}
        {eta == null ? null : (
          <Fact>
            {t('download.eta', {
              time: t('download.duration', {
                hours: formatNumber(Math.floor(eta / 3600)),
                minutes: formatNumber(Math.floor((eta % 3600) / 60)),
                seconds: formatNumber(Math.floor(eta % 60)),
              }),
            })}
          </Fact>
        )}
      </FactLine>
    </div>
  )
}
