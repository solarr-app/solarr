import { Link } from '@tanstack/react-router'
import type { ReactNode } from 'react'

import type { OwnRequest } from '../../api/reads'
import { type Translate, useI18n } from '../../i18n/i18n-context'
import type { RequestsSearch } from '../../routing/state'
import type { Column } from '../../ui'
import { RequestStatusLabel } from './request-status'

/** A link to one title's page as a Requester reads it. */
export function RequestTitleLink({
  children,
  className,
  from,
  title,
}: Readonly<{
  children: ReactNode
  className: string
  /** The search this is a result of. */
  from?: RequestsSearch | undefined
  title: Readonly<{ kind: string; namespace: string; value: string }>
}>) {
  return (
    <Link
      className={className}
      params={{ kind: title.kind, namespace: title.namespace, value: title.value }}
      {...(from === undefined ? {} : { state: { requests: from } })}
      to="/requests/$kind/$namespace/$value"
    >
      {children}
    </Link>
  )
}

/** A title's rating out of ten, a star to the eye and a word to the ear. */
export function Rating({ value }: Readonly<{ value: number }>) {
  const { formatNumber, t } = useI18n()
  const rating = formatNumber(value, { maximumFractionDigits: 1 })
  return (
    <span className="tabular-nums whitespace-nowrap">
      <span aria-hidden="true">{`${rating} ★`}</span>
      <span className="sr-only">{t('requests.rating', { rating })}</span>
    </span>
  )
}

/** How long a title runs, in hours once it is an hour. Zero is a source's unknown. */
export function runtimeLabel(t: Translate, minutes: number | null): string | null {
  if (minutes === null || minutes <= 0) return null
  if (minutes < 60) return t('target.metadata.runtimeValue', { count: minutes })
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return rest === 0
    ? t('requests.runtime.hours', { hours })
    : t('requests.runtime.hoursMinutes', { hours, minutes: rest })
}

/** A title over the part of it that was asked for, if it has parts. */
export function TitleCell({
  children,
  part,
}: Readonly<{ children: ReactNode; part: string | null }>) {
  return (
    <span className="grid min-w-0 gap-0.5">
      {children}
      {part === null ? null : <span className="text-body-sm text-fg-secondary">{part}</span>}
    </span>
  )
}

/** The columns both lists of requests end with. */
export function statusAndDateColumns<TRow extends OwnRequest>(
  t: Translate,
  formatDateTime: ReturnType<typeof useI18n>['formatDateTime'],
): readonly Column<TRow>[] {
  return [
    {
      cell: (row) => <RequestStatusLabel request={row} />,
      header: t('requests.list.column.status'),
      id: 'status',
      mobilePriority: 'primary',
    },
    {
      cell: (row) =>
        formatDateTime(new Date(row.requestedAt), { dateStyle: 'medium', relative: true }),
      header: t('requests.list.column.requested'),
      id: 'requested',
    },
  ]
}
