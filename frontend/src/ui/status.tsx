import type { ReactNode } from 'react'

import type { MessageKey } from '../i18n/catalog'

/**
 * Acquisition state is the one thing every Solarr surface has to communicate,
 * so it is a token axis rather than per-page colour. Five tones cover the whole
 * lifecycle: nothing scheduled, work in flight, work finished, work waiting on
 * a decision, work that failed.
 */
export const statusTones = ['idle', 'active', 'ok', 'attention', 'critical'] as const

export type StatusTone = (typeof statusTones)[number]

export const statusToneLabelKey: Record<StatusTone, MessageKey> = {
  active: 'status.active',
  attention: 'status.attention',
  critical: 'status.critical',
  idle: 'status.idle',
  ok: 'status.ok',
}

/** A quiet whole-surface treatment for stateful rows and notices. */
export const statusRailClass: Record<StatusTone, string> = {
  active: 'border border-status-active/25 bg-status-active-surface',
  attention: 'border border-status-attention/25 bg-status-attention-surface',
  critical: 'border border-status-critical/25 bg-status-critical-surface',
  idle: 'border border-border bg-surface-sunken',
  ok: 'border border-status-ok/25 bg-status-ok-surface',
}

const pillClass: Record<StatusTone, string> = {
  active: 'bg-status-active-surface text-status-active',
  attention: 'bg-status-attention-surface text-status-attention',
  critical: 'bg-status-critical-surface text-status-critical',
  idle: 'bg-status-idle-surface text-status-idle',
  ok: 'bg-status-ok-surface text-status-ok',
}

const labelTextClass: Record<StatusTone, string> = {
  active: 'text-status-active',
  attention: 'text-status-attention',
  critical: 'text-status-critical',
  idle: 'text-fg-secondary',
  ok: 'text-fg',
}

const dotClass: Record<StatusTone, string> = {
  active: 'bg-status-active',
  attention: 'bg-status-attention',
  critical: 'bg-status-critical',
  idle: 'bg-status-idle',
  ok: 'bg-status-ok',
}

export type BadgeTone = 'neutral' | 'accent' | StatusTone

const badgeClass: Record<BadgeTone, string> = {
  accent: 'border-accent/20 bg-accent-surface text-accent',
  active: 'border-status-active/20 bg-status-active-surface text-status-active',
  attention: 'border-status-attention/20 bg-status-attention-surface text-status-attention',
  critical: 'border-status-critical/20 bg-status-critical-surface text-status-critical',
  idle: 'border-border/80 bg-surface-sunken text-fg-secondary',
  neutral: 'border-border/80 bg-surface-sunken text-fg-secondary',
  ok: 'border-status-ok/20 bg-status-ok-surface text-status-ok',
}

export type StatusPillProps = {
  tone: StatusTone
  children: ReactNode
  className?: string
  /** Its dot breathes, for a state that is going on as it is read. */
  isPulsing?: boolean
}

/**
 * High-emphasis capsule for live, active, or attention-demanding operational
 * states (connection state, active/failed downloads, background runs, health
 * warnings). For dense tables, prefer `StatusLabel`; for non-status metadata,
 * prefer `Badge`.
 */
export function StatusPill({ children, className, isPulsing = false, tone }: StatusPillProps) {
  return (
    <span
      className={[
        // `w-fit`: a grid cell would stretch it. The baseline is the words', not the dot's.
        'inline-flex w-fit items-baseline gap-1.5 rounded-full px-2.5 py-0.5 text-label font-medium whitespace-nowrap',
        'border border-current/15',
        pillClass[tone],
        className ?? '',
      ]
        .join(' ')
        .trimEnd()}
      data-tone={tone}
    >
      <span
        aria-hidden="true"
        className={[
          'size-1.5 shrink-0 self-center rounded-full bg-current',
          isPulsing ? 'motion-safe:animate-pulse' : '',
        ]
          .join(' ')
          .trimEnd()}
      />
      {children}
    </span>
  )
}

export type StatusLabelProps = {
  tone: StatusTone
  children: ReactNode
  className?: string
  isPulsing?: boolean
}

/**
 * Quiet inline status indicator (semantic dot + text, no capsule chrome).
 * Use in dense tables and lists so every row stays scannable without turning
 * the table into a wall of bordered pills.
 */
export function StatusLabel({ children, className, isPulsing = false, tone }: StatusLabelProps) {
  return (
    <span
      className={[
        'inline-flex w-fit items-baseline gap-1.5 text-body-sm font-medium whitespace-nowrap',
        labelTextClass[tone],
        className ?? '',
      ]
        .join(' ')
        .trimEnd()}
      data-tone={tone}
    >
      <span
        aria-hidden="true"
        className={[
          'size-1.5 shrink-0 self-center rounded-full',
          dotClass[tone],
          isPulsing ? 'motion-safe:animate-pulse' : '',
        ]
          .join(' ')
          .trimEnd()}
      />
      {children}
    </span>
  )
}

export type BadgeProps = {
  tone?: BadgeTone
  children: ReactNode
  className?: string
}

/**
 * Compact non-status tag (no status dot) for categories, flags, and metadata
 * such as media kind, "You", "Today", or matched custom format names.
 */
export function Badge({ children, className, tone = 'neutral' }: BadgeProps) {
  return (
    <span
      className={[
        'inline-flex w-fit items-center rounded-sm border px-1.5 py-0.5 text-label font-medium whitespace-nowrap',
        badgeClass[tone],
        className ?? '',
      ]
        .join(' ')
        .trimEnd()}
      data-tone={tone === 'neutral' || tone === 'accent' ? undefined : tone}
    >
      {children}
    </span>
  )
}
