import type { ReactNode } from 'react'

import type { LibraryRow } from '../api/reads'
import { kindLabel } from '../i18n/host-words'
import { useI18n, useTranslate } from '../i18n/i18n-context'
import { Fact, StatusLabel } from '../ui'
import { fieldLabelKeys, type LibraryFieldId } from './library-fields'

/**
 * How one Library field is written, in a table cell or under a title.
 *
 * One place per field, so the table, the list and the posters can never write
 * the same fact two ways.
 */

export function Count({
  grouped = true,
  value,
}: Readonly<{ grouped?: boolean; value: number | null }>) {
  const { formatNumber } = useI18n()
  // An em dash rather than a zero: a year the host does not know is not year 0.
  if (value === null) return <Unknown />
  return <span className="tabular-nums">{formatNumber(value, { useGrouping: grouped })}</span>
}

function Unknown() {
  return <span aria-hidden="true">—</span>
}

export function MonitoredPill({ row }: Readonly<{ row: LibraryRow }>): ReactNode {
  const t = useTranslate()
  return (
    <StatusLabel tone={row.monitored ? 'ok' : 'idle'}>
      {t(row.monitored ? 'library.monitored' : 'library.notMonitored')}
    </StatusLabel>
  )
}

/** A `YYYY-MM-DD` day or an ISO instant, as the reader's locale writes a date. */
function useDay(): (value: string, day: boolean) => string {
  const { formatDateTime } = useI18n()
  // A day carries no time zone: read it as that calendar day wherever the
  // reader is, rather than shifting it a day west of UTC.
  return (value, day) =>
    formatDateTime(new Date(value), { dateStyle: 'medium', ...(day ? { timeZone: 'UTC' } : {}) })
}

/** The text a field has on this row, or null where the host knows none. */
function useFieldText(): (row: LibraryRow, field: LibraryFieldId) => string | null {
  const t = useTranslate()
  const { formatFileSize, formatNumber } = useI18n()
  const day = useDay()
  return (row, field) => {
    switch (field) {
      case 'title':
        return row.title
      case 'year':
        return row.year === null ? null : formatNumber(row.year, { useGrouping: false })
      case 'kind':
        return kindLabel(t, row.kind)
      case 'items':
        return formatNumber(row.itemCount)
      case 'files':
        return formatNumber(row.fileCount)
      case 'missing':
        return formatNumber(row.missingCount)
      case 'monitored':
        return t(row.monitored ? 'library.monitored' : 'library.notMonitored')
      case 'size':
        return formatFileSize(row.sizeOnDisk)
      case 'profile':
        return row.qualityProfile
      case 'status':
        return row.status
      case 'network':
        return row.network
      case 'release':
        return row.release === null ? null : day(row.release, true)
      case 'aired':
        return row.lastAired === null ? null : day(row.lastAired, true)
      case 'rating':
        return row.rating === null ? null : formatNumber(row.rating, { maximumFractionDigits: 1 })
      case 'path':
        return row.path
      case 'added':
        return row.added === null ? null : day(row.added, false)
      case 'author':
        return row.author
      case 'narrator':
        return row.narrator
      case 'runtime': {
        const minutes = row.runtimeMinutes
        if (minutes === null || minutes <= 0) return null
        if (minutes < 60) return t('target.metadata.runtimeValue', { count: minutes })
        const hours = Math.floor(minutes / 60)
        const rest = minutes % 60
        return rest === 0
          ? t('requests.runtime.hours', { hours })
          : t('requests.runtime.hoursMinutes', { hours, minutes: rest })
      }
    }
  }
}

/** A title that is its one item: it has a file or not, and nothing to count. */
function isSingle(row: LibraryRow): boolean {
  return row.itemCount === 1
}

/** One table cell. */
export function FieldCell({ field, row }: Readonly<{ field: LibraryFieldId; row: LibraryRow }>) {
  const text = useFieldText()
  if (field === 'monitored') return <MonitoredPill row={row} />
  if (field === 'year') return <Count grouped={false} value={row.year} />
  const value = text(row, field)
  if (value === null) return <Unknown />
  if (field === 'path') return <span className="font-mono text-body-sm break-all">{value}</span>
  return <span className="tabular-nums">{value}</span>
}

/** Whether a field's column holds numbers, sizes or dates, which align to the end. */
export function numericField(field: LibraryFieldId): boolean {
  return [
    'year',
    'items',
    'files',
    'missing',
    'size',
    'rating',
    'release',
    'aired',
    'added',
    'runtime',
  ].includes(field)
}

/**
 * One fact under a title in the list or on a poster. A fact the host knows
 * nothing about for this row is left out rather than written as a blank, and a
 * value that would read ambiguously on its own carries its field's name.
 */
export function FieldFact({ field, row }: Readonly<{ field: LibraryFieldId; row: LibraryRow }>) {
  const t = useTranslate()
  const text = useFieldText()
  switch (field) {
    case 'items':
      return isSingle(row) ? null : <Fact>{t('library.itemCount', { count: row.itemCount })}</Fact>
    case 'files':
      // "Missing" already says there is no file.
      if (isSingle(row) && row.missingCount > 0) return null
      return (
        <Fact>
          {isSingle(row)
            ? t(row.fileCount === 0 ? 'target.noFile' : 'library.hasFile')
            : t('library.filesPresent', { present: row.fileCount, total: row.itemCount })}
        </Fact>
      )
    case 'missing':
      return row.missingCount > 0 ? (
        <Fact className="text-status-attention">
          {isSingle(row)
            ? t('target.item.missing')
            : t('library.missingCount', { count: row.missingCount })}
        </Fact>
      ) : null
    case 'size':
      return row.fileCount > 0 ? (
        <Fact>{t('library.fact.size', { size: text(row, field) ?? '' })}</Fact>
      ) : null
    case 'kind':
    case 'status':
    case 'network':
    case 'author':
    case 'narrator':
    case 'runtime':
    case 'title':
    case 'year':
    case 'monitored': {
      const value = text(row, field)
      return value === null ? null : <Fact>{value}</Fact>
    }
    case 'path': {
      const value = text(row, field)
      return value === null ? null : <Fact className="font-mono break-all">{value}</Fact>
    }
    case 'profile':
    case 'release':
    case 'aired':
    case 'rating':
    case 'added': {
      const value = text(row, field)
      return value === null ? null : (
        <Fact>{t('library.fact.labelled', { field: t(fieldLabelKeys[field]), value })}</Fact>
      )
    }
  }
}
