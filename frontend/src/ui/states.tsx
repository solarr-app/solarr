import { useEffect, useState, type ReactNode } from 'react'

import { reducedMotionQuery } from '../design/appearance'
import { useMediaQuery } from '../design/use-media-query'
import { useTranslate } from '../i18n/i18n-context'
import { Button } from './button'
import { statusRailClass } from './status'

const frameClass = 'rounded-md p-panel'

/**
 * How long work may run before a loader is drawn. A read that answers within
 * it shows no loader at all, because one that flashes for a frame reads as a
 * glitch, while a fifth of a second is still well inside the moment a person
 * waits after a click before wondering whether it registered.
 */
export const LOADER_DELAY_MS = 200

/** Whether a loader mounted now has waited long enough to be drawn. */
export function useLoaderDelay(delayMs: number = LOADER_DELAY_MS): boolean {
  const [shown, setShown] = useState(delayMs <= 0)
  useEffect(() => {
    if (delayMs <= 0) return
    const timer = setTimeout(() => setShown(true), delayMs)
    return () => clearTimeout(timer)
  }, [delayMs])
  return shown
}

/** Whether the reader asked for less motion; loaders then stand still. */
export function useReducedMotion(): boolean {
  return useMediaQuery(reducedMotionQuery)
}

/**
 * A bar whose segment keeps sweeping across it: work is under way, with no
 * claim about how far along it is. Decoration only; whoever draws it also
 * says in words what is loading. With less motion asked for there is no bar.
 */
export function IndeterminateBar({ className }: Readonly<{ className?: string }>) {
  if (useReducedMotion()) return null
  return (
    <span
      aria-hidden="true"
      className={[
        // The track is mirrored for right-to-left reading, so the segment is
        // placed physically: a logical start would be mirrored twice.
        'relative block h-0.5 overflow-hidden bg-surface-sunken rtl:-scale-x-100',
        className ?? '',
      ]
        .join(' ')
        .trimEnd()}
      data-indeterminate-bar=""
    >
      <span className="absolute inset-y-0 left-0 w-1/3 animate-indeterminate bg-accent motion-reduce:animate-none" />
    </span>
  )
}

export type PendingStateProps = {
  /** What is loading, in the operator's words: "the host signal". */
  subject: string
  className?: string
  /**
   * How long to wait before drawing. A write the person just asked for passes
   * 0: its feedback belongs beside the action at once, not after a pause.
   */
  delayMs?: number
}

/**
 * Work with no content shape to stand in for: a sentence and a moving bar.
 *
 * It is a live region from the first render, so the wait is announced however
 * short it is; only the drawing waits for `LOADER_DELAY_MS`.
 */
export function PendingState({ className, delayMs, subject }: PendingStateProps) {
  const t = useTranslate()
  const shown = useLoaderDelay(delayMs)
  return (
    <div
      className={
        shown
          ? [frameClass, 'border border-border bg-surface-raised', 'grid gap-2', className ?? '']
              .join(' ')
              .trimEnd()
          : 'sr-only'
      }
      data-pending-shown={shown || undefined}
      role="status"
    >
      <span className="text-body-sm text-fg-secondary">{t('state.pending', { subject })}</span>
      {shown ? <IndeterminateBar /> : null}
    </div>
  )
}

/** The content a read stands in for until it answers. */
export type SkeletonShape = 'rows' | 'posters' | 'header'

export type PendingSkeletonProps = {
  /** What is loading, in the operator's words: "the library". */
  subject: string
  shape: SkeletonShape
  /** How many rows or posters to stand in for. */
  count?: number
  /** The columns of the poster grid it stands in for, where they are not the Library's. */
  gridClassName?: string
  className?: string
}

// Varied, fixed widths: identical bars read as a striped pattern, not as text.
const lineWidths = ['w-3/5', 'w-2/5', 'w-1/2', 'w-2/3'] as const

/**
 * A read that has not arrived yet, drawn as the shape it will take: table or
 * list rows, a poster grid, or a title's header.
 *
 * The announcement is the same one `PendingState` makes, from the first
 * render, because a placeholder that is only visual tells a screen-reader user
 * nothing; the shapes are decoration hidden from the accessibility tree. They
 * appear after `LOADER_DELAY_MS`, and for a reader who asked for less motion
 * they stand still: a skeleton that does not pulse is still the right shape.
 */
export function PendingSkeleton({
  className,
  count,
  gridClassName,
  shape,
  subject,
}: PendingSkeletonProps) {
  const t = useTranslate()
  const shown = useLoaderDelay()
  const still = useReducedMotion()
  const block = [
    'block rounded-sm bg-surface-sunken',
    still ? '' : 'animate-pulse motion-reduce:animate-none',
  ].join(' ')
  return (
    <div
      className={['grid gap-2', className ?? ''].join(' ').trimEnd()}
      data-skeleton={shown ? shape : undefined}
      role="status"
    >
      <span className="sr-only">{t('state.pending', { subject })}</span>
      {shown ? (
        <SkeletonShapes block={block} count={count} gridClassName={gridClassName} shape={shape} />
      ) : null}
    </div>
  )
}

function SkeletonShapes({
  block,
  count,
  gridClassName,
  shape,
}: Readonly<{
  block: string
  count: number | undefined
  gridClassName: string | undefined
  shape: SkeletonShape
}>) {
  if (shape === 'posters')
    return (
      <span
        aria-hidden="true"
        className={
          gridClassName ??
          'grid grid-cols-2 gap-3 sm:grid-cols-[repeat(auto-fill,minmax(11rem,1fr))]'
        }
      >
        {Array.from({ length: count ?? 12 }, (_, index) => (
          <span
            className={
              gridClassName === undefined
                ? 'grid gap-2 rounded-md border border-border p-2'
                : 'grid gap-2'
            }
            key={index}
          >
            <span className={`${block} aspect-[2/3] w-full`} />
            <span className={`${block} h-4 ${lineWidths[index % lineWidths.length] ?? ''}`} />
            <span className={`${block} h-3 w-1/3`} />
          </span>
        ))}
      </span>
    )
  if (shape === 'header')
    return (
      <span aria-hidden="true" className="grid grid-cols-[auto_minmax(0,1fr)] gap-4 sm:gap-5">
        <span className={`${block} aspect-[2/3] w-poster-md`} />
        <span className="grid content-start gap-3">
          <span className={`${block} h-6 w-1/2`} />
          <span className={`${block} h-4 w-1/3`} />
          <span className={`${block} h-4 w-full max-w-prose`} />
          <span className={`${block} h-4 w-4/5 max-w-prose`} />
        </span>
      </span>
    )
  return (
    <span aria-hidden="true" className="grid">
      {Array.from({ length: count ?? 4 }, (_, index) => (
        <span className="grid gap-1.5 border-b border-border py-row" key={index}>
          <span className={`${block} h-4 ${lineWidths[index % lineWidths.length] ?? ''}`} />
          <span className={`${block} h-3 w-1/4`} />
        </span>
      ))}
    </span>
  )
}

export type EmptyStateProps = {
  title?: ReactNode
  description?: ReactNode
  action?: ReactNode
  className?: string
}

/** An empty screen is an invitation to act, not an apology. */
export function EmptyState({ action, className, description, title }: EmptyStateProps) {
  const t = useTranslate()
  return (
    <div
      className={[
        frameClass,
        // Dashed and unfilled: an absence sits inside its panel as a quiet
        // placeholder, not as a second grey box nested in the first.
        'grid justify-items-center gap-1.5 border border-dashed border-border-strong text-center',
        className ?? '',
      ]
        .join(' ')
        .trimEnd()}
    >
      <p className="text-body font-medium text-fg-secondary">{title ?? t('state.empty.title')}</p>
      {description ? <p className="max-w-prose text-body-sm text-fg-muted">{description}</p> : null}
      {action ? <div className="mt-1 flex flex-wrap justify-center gap-2">{action}</div> : null}
    </div>
  )
}

export type ErrorStateProps = {
  title?: ReactNode
  description?: ReactNode
  onRetry?: () => void
  retryLabel?: string
  action?: ReactNode
  className?: string
}

/**
 * Errors say what happened and what to do next. The retry control is a real
 * button so it is reachable by keyboard in the same tab order as the content.
 */
export function ErrorState({
  action,
  className,
  description,
  onRetry,
  retryLabel,
  title,
}: ErrorStateProps) {
  const t = useTranslate()
  return (
    <div
      className={[frameClass, statusRailClass.critical, 'grid gap-2', className ?? '']
        .join(' ')
        .trimEnd()}
      role="alert"
    >
      <p className="text-body text-fg">{title ?? t('state.error.title')}</p>
      {description ? <p className="text-body-sm text-fg-muted">{description}</p> : null}
      {onRetry === undefined && action === undefined ? null : (
        <div className="flex flex-wrap items-center gap-2">
          {onRetry === undefined ? null : (
            <Button onPress={onRetry} variant="secondary">
              {retryLabel ?? t('state.error.retry')}
            </Button>
          )}
          {action}
        </div>
      )}
    </div>
  )
}
