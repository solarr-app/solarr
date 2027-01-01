import { useId, type ReactNode } from 'react'

export type SettingsListSectionProps = {
  /** Optional anchor id for direct deep links. */
  id?: string
  title: ReactNode
  /** Keep the region heading for assistive tech when the active tab already names the section. */
  titleHidden?: boolean
  description?: ReactNode
  actions?: ReactNode
  children?: ReactNode
  className?: string
}

/**
 * A flat, full-width Settings section sitting directly on `bg-surface`.
 *
 * Replaces outer card boxes on table/list sections (Users, Tags, Profiles,
 * Formats, Providers, Root folders, Quality sizes) so Settings shares the same
 * calm, single-surface rhythm as Library, Activity, Wanted and Requests.
 */
export function SettingsListSection({
  actions,
  children,
  className,
  description,
  id,
  title,
  titleHidden = false,
}: SettingsListSectionProps) {
  const headingId = useId()
  const hasVisibleHeader = !titleHidden || Boolean(description) || Boolean(actions)
  return (
    <section
      aria-labelledby={headingId}
      className={[
        'grid min-w-0 gap-4 border-t border-border/75 pt-6 first:border-t-0 first:pt-0',
        id ? 'scroll-mt-[calc(var(--shell-bar-h,3.5rem)+1rem)]' : '',
        className ?? '',
      ]
        .join(' ')
        .trimEnd()}
      id={id}
    >
      <div
        className={
          hasVisibleHeader
            ? 'flex min-w-0 flex-wrap items-baseline justify-between gap-x-3 gap-y-3 sm:gap-y-4'
            : 'sr-only'
        }
      >
        <div className="grid min-w-0 gap-1">
          <h2
            className={titleHidden ? 'sr-only' : 'min-w-0 break-words text-title text-fg'}
            id={headingId}
          >
            {title}
          </h2>
          {description ? (
            <p className="max-w-prose text-body-sm text-pretty text-fg-muted">{description}</p>
          ) : null}
        </div>
        {actions ? (
          <div className="flex w-full min-w-0 flex-wrap items-center gap-2 sm:-my-1.5 sm:w-auto">
            {actions}
          </div>
        ) : null}
      </div>
      {children ? <div className="grid min-w-0 gap-4">{children}</div> : null}
    </section>
  )
}

export type SettingsSplitSectionProps = {
  /** Optional anchor id for direct deep links. */
  id?: string
  title: ReactNode
  description?: ReactNode
  actions?: ReactNode
  children: ReactNode
  className?: string
}

/**
 * A hairline-separated form/toggle Settings section directly on `bg-surface`.
 *
 * Uses a calm two-column split from `xl:` (`80rem`) up so 1024px desktop with
 * an expanded sidebar never cramps wide selects or translated labels, stacking
 * cleanly below `xl:`.
 */
export function SettingsSplitSection({
  actions,
  children,
  className,
  description,
  id,
  title,
}: SettingsSplitSectionProps) {
  const headingId = useId()
  return (
    <section
      aria-labelledby={headingId}
      className={[
        'grid min-w-0 gap-x-8 gap-y-4 border-t border-border/75 pt-6 first:border-t-0 first:pt-0 xl:grid-cols-[minmax(0,16rem)_minmax(0,1fr)]',
        id ? 'scroll-mt-[calc(var(--shell-bar-h,3.5rem)+1rem)]' : '',
        className ?? '',
      ]
        .join(' ')
        .trimEnd()}
      id={id}
    >
      <div className="grid min-w-0 content-start gap-1.5">
        <h2 className="min-w-0 break-words text-title text-fg" id={headingId}>
          {title}
        </h2>
        {description ? (
          <p className="max-w-prose text-body-sm text-pretty text-fg-muted">{description}</p>
        ) : null}
        {actions ? <div className="mt-2 flex flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
      <div className="grid min-w-0 content-start gap-4">{children}</div>
    </section>
  )
}
