import type { ReactNode } from 'react'

import type { Translate } from '../i18n/i18n-context'

/*
 * Pieces shared by the host-setting forms (automatic search, RSS sync,
 * stalled downloads): the whole-number check that mirrors each host bound,
 * and the read-only facts a role without settings.manage sees instead.
 */

/** A whole number a person typed, or undefined when it is not one in range. */
export function parsedWithin(
  text: string,
  bounds: { min: number; max: number },
): number | undefined {
  const trimmed = text.trim()
  if (!/^\d+$/.test(trimmed)) return undefined
  const value = Number(trimmed)
  return value >= bounds.min && value <= bounds.max ? value : undefined
}

export function rangeError(t: Translate, bounds: { min: number; max: number }): string {
  return t('settings.error.range', { max: String(bounds.max), min: String(bounds.min) })
}

export function Facts({ children }: Readonly<{ children: ReactNode }>) {
  return <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-body-sm">{children}</dl>
}

export function Row({ label, value }: Readonly<{ label: string; value: ReactNode }>) {
  return (
    <>
      <dt className="text-fg-secondary">{label}</dt>
      <dd>{value}</dd>
    </>
  )
}
