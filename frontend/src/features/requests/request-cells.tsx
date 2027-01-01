import { Link, useLocation } from '@tanstack/react-router'
import type { ReactNode } from 'react'

import { type Translate, useI18n } from '../../i18n/i18n-context'
import {
  pushDetailState,
  type DetailParent,
  type DiscoverSearch,
  type PersonOrigin,
  type SurfaceOrigin,
  type TitleOrigin,
} from '../../routing/state'

export type DetailLinkState = {
  origin?: SurfaceOrigin | undefined
  fromTitle?: TitleOrigin | undefined
  fromPerson?: PersonOrigin | undefined
  parentChain?: readonly DetailParent[] | undefined
}

function useCurrentDetailState() {
  const origin = useLocation({ select: (location) => location.state.origin })
  const requests = useLocation({ select: (location) => location.state.requests })
  const fromTitle = useLocation({ select: (location) => location.state.fromTitle })
  const fromPerson = useLocation({ select: (location) => location.state.fromPerson })
  const parentChain = useLocation({ select: (location) => location.state.parentChain })
  return { fromPerson, fromTitle, origin, parentChain, requests }
}

const linkButtonClass =
  'inline-flex min-h-control items-center justify-center rounded-sm border px-3 py-0.5 text-center text-body font-medium whitespace-normal break-normal shadow-raised transition-colors ease-standard duration-[var(--solarr-duration-fast)]'
export const primaryLinkClass = `${linkButtonClass} border-accent bg-accent text-fg-on-accent hover:border-accent-hover hover:bg-accent-hover active:bg-accent-pressed`
export const secondaryLinkClass = `${linkButtonClass} border-border-strong bg-surface-raised text-fg hover:bg-surface-sunken active:bg-surface-sunken`

/** A link to one title's page on Discover. */
export function RequestTitleLink({
  backState,
  children,
  className,
  current = false,
  from,
  fromPerson,
  fromTitle,
  origin,
  title,
}: Readonly<{
  /** Pre-computed popped state when stepping back through a multi-hop chain (`null` clears state). */
  backState?: DetailLinkState | null | undefined
  children: ReactNode
  className: string
  /** Marks the currently viewed title inside a collection strip. */
  current?: boolean | undefined
  /** The Discover search this is a result of. */
  from?: DiscoverSearch | undefined
  /** The person page this title was opened from. */
  fromPerson?: PersonOrigin | undefined
  /** The title page this related title was opened from. */
  fromTitle?: TitleOrigin | undefined
  /** Root surface (`{ to: '/discover' | '/requests', search }`) this title was opened from. */
  origin?: SurfaceOrigin | undefined
  title: Readonly<{ kind: string; namespace: string; value: string }>
}>) {
  const currentState = useCurrentDetailState()
  const state =
    backState !== undefined
      ? (backState ?? undefined)
      : fromPerson !== undefined
        ? pushDetailState(currentState, { kind: 'person', target: fromPerson })
        : fromTitle !== undefined
          ? pushDetailState(currentState, { kind: 'title', target: fromTitle })
          : origin !== undefined
            ? { origin }
            : from !== undefined
              ? { origin: { search: from, to: '/discover' as const } }
              : undefined
  return (
    <Link
      aria-current={current ? 'page' : undefined}
      className={className}
      params={{ kind: title.kind, namespace: title.namespace, value: title.value }}
      {...(state === undefined ? {} : { state })}
      to="/discover/$kind/$namespace/$value"
    >
      {children}
    </Link>
  )
}

/** A link to one person's page on Discover. */
export function RequestPersonLink({
  backState,
  children,
  className,
  fromTitle,
  person,
}: Readonly<{
  /** Pre-computed popped state when stepping back through a multi-hop chain (`null` clears state). */
  backState?: DetailLinkState | null | undefined
  children: ReactNode
  className: string
  fromTitle?: TitleOrigin | undefined
  person: Readonly<{ namespace: string; value: string }>
}>) {
  const currentState = useCurrentDetailState()
  const state =
    backState !== undefined
      ? (backState ?? undefined)
      : fromTitle !== undefined
        ? pushDetailState(currentState, { kind: 'title', target: fromTitle })
        : undefined
  return (
    <Link
      className={className}
      params={{ namespace: person.namespace, value: person.value }}
      {...(state === undefined ? {} : { state })}
      to="/discover/people/$namespace/$value"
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
    <span className="relative tabular-nums whitespace-nowrap">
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
