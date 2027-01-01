import { useQuery } from '@tanstack/react-query'

import { useInterfacePreferences, useSavePreferences } from '../api/preferences'
import {
  sessionQuery,
  type InterfacePreferences,
  type MutableNotice,
  type StartPage,
  type Weekday,
} from '../api/queries'
import { canBrowseDiscover } from '../routing/requester-access'
import type { MessageKey } from '../i18n/catalog'
import { useI18n, useTranslate } from '../i18n/i18n-context'
import { formattingLocale } from '../i18n/locales'
import { firstWeekday } from '../routing/search'
import { noDateDisplay, type DateDisplay } from '../i18n/dates'
import { usePermission } from '../shell/permissions'
import { Checkbox, EmptyState, Panel, Select } from '../ui'
import { WriteState } from './write-state'

type StartPageOption = 'automatic' | StartPage

const startPageKeys: Readonly<Record<StartPageOption, MessageKey>> = {
  automatic: 'interface.startPage.automatic',
  discover: 'requests.discover.title',
  library: 'nav.library',
  wanted: 'nav.wanted',
  calendar: 'nav.calendar',
  queue: 'nav.queue',
}

const startPages: readonly StartPageOption[] = [
  'automatic',
  'discover',
  'library',
  'wanted',
  'calendar',
  'queue',
]

const noticeKeys: Readonly<Record<MutableNotice, MessageKey>> = {
  grabbed: 'interface.notices.grabbed',
  imported: 'interface.notices.imported',
}

/**
 * Preferences: the signed-in person's own choices (ADR-0062), reached from
 * the account menu by every role.
 *
 * Saved to the account, so they follow the reader to every browser; every role
 * may change its own. How each page is arranged is not chosen here: pages
 * remember what the reader last chose on them (ADR-0068). Theme and density sit beside these on Preferences but
 * stay per browser; the sidebar fold is the sidebar's own.
 *
 * A Requester has one start page and no activity notices, so neither is asked.
 */
export function InterfacePage() {
  const t = useTranslate()
  const preferences = useInterfacePreferences()
  const requester = usePermission('requests.own')
  return (
    <Panel
      description={t(requester ? 'interface.description.requester' : 'interface.description')}
      title={t('interface.title')}
    >
      {preferences === null ? (
        <EmptyState description={t('interface.noAccount')} title={t('interface.title')} />
      ) : (
        <div className="grid gap-6">
          {requester ? null : <StartPageChoice preferences={preferences} />}
          <FirstDayChoice preferences={preferences} />
          <DateChoices preferences={preferences} />
          {requester ? null : <NoticeChoices preferences={preferences} />}
        </div>
      )}
    </Panel>
  )
}

/**
 * Where Solarr opens: the root address, the brand link and signing in. Saves at once, as
   a page's own choices do.
 */
function StartPageChoice({ preferences }: Readonly<{ preferences: InterfacePreferences }>) {
  const t = useTranslate()
  const save = useSavePreferences()
  const session = useQuery(sessionQuery()).data
  const discoverAvailable = session !== undefined && canBrowseDiscover(session)
  const availablePages = discoverAvailable
    ? startPages
    : startPages.filter((page) => page !== 'discover')
  const chosen = preferences.startPage ?? null
  const value: StartPageOption =
    chosen === null ? 'automatic' : chosen === 'discover' && !discoverAvailable ? 'library' : chosen
  return (
    <div className="grid max-w-md gap-2">
      <Select
        className="w-full sm:w-auto sm:min-w-56"
        description={t('interface.startPage.description')}
        isPending={save.isPending}
        label={t('interface.startPage')}
        onChange={(page: StartPageOption) =>
          save.mutate({ startPage: page === 'automatic' ? null : page })
        }
        options={availablePages.map((page) => ({ id: page, label: t(startPageKeys[page]) }))}
        value={value}
      />
      <WriteState
        error={save.error}
        failedTitle={t('interface.save.failed')}
        errorInPlace
        floating
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        outcome={save.isSuccess ? t('interface.saved') : null}
        subject={t('interface.save.subject')}
      />
    </div>
  )
}

const weekdays: readonly Weekday[] = [1, 2, 3, 4, 5, 6, 7]

/**
 * The day the calendar's weeks open on, as Sonarr's
 * `firstDayOfWeek`. Not chosen, it is the language's own, and the option says
 * which day that is.
 */
function FirstDayChoice({ preferences }: Readonly<{ preferences: InterfacePreferences }>) {
  const t = useTranslate()
  const { formatDateTime, locale } = useI18n()
  const save = useSavePreferences()
  // 1 January 2024 was a Monday, so day n of that week is weekday n.
  const dayName = (day: number) => formatDateTime(new Date(2024, 0, day), { weekday: 'long' })
  return (
    <div className="grid max-w-md gap-2">
      <Select
        className="w-full sm:w-auto sm:min-w-56"
        description={t('interface.firstDayOfWeek.description')}
        isPending={save.isPending}
        label={t('interface.firstDayOfWeek')}
        onChange={(day: string) =>
          save.mutate({ firstDayOfWeek: day === 'locale' ? null : (Number(day) as Weekday) })
        }
        options={[
          {
            id: 'locale',
            label: t('interface.firstDayOfWeek.locale', {
              day: dayName(firstWeekday(formattingLocale(locale))),
            }),
          },
          ...weekdays.map((day) => ({ id: String(day), label: dayName(day) })),
        ]}
        value={String(preferences.firstDayOfWeek ?? 'locale')}
      />
      <WriteState
        error={save.error}
        failedTitle={t('interface.save.failed')}
        errorInPlace
        floating
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        outcome={save.isSuccess ? t('interface.saved') : null}
        subject={t('interface.save.subject')}
      />
    </div>
  )
}

const plainStyles = ['short', 'medium', 'long'] as const
const longStyles = ['long', 'full'] as const
const clocks = ['h12', 'h23'] as const

/**
 * How every page writes dates and times, as Sonarr's Settings → UI
 * dates. Each option is today written that way, and the example below is the
 * reader's saved choices applied, so a change shows at once.
 */
function DateChoices({ preferences }: Readonly<{ preferences: InterfacePreferences }>) {
  const t = useTranslate()
  const { formatDateTime, locale } = useI18n()
  const save = useSavePreferences()
  const dates = preferences.dates ?? noDateDisplay
  const now = new Date()
  const intlLocale = formattingLocale(locale)
  // Written without the reader's choices, so each option shows its own style.
  const written = (options: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat(intlLocale, options).format(now)
  const own = (example: string) => t('interface.firstDayOfWeek.locale', { day: example })
  const choose = (change: Partial<DateDisplay>) => save.mutate({ dates: change })
  return (
    <fieldset
      aria-busy={save.isPending}
      aria-describedby="interface-dates-description"
      className="grid max-w-md gap-3"
    >
      <legend className="mb-1 text-label text-fg">{t('interface.dates')}</legend>
      <p className="text-body-sm text-fg-muted" id="interface-dates-description">
        {t('interface.dates.description')}
      </p>
      <Select
        className="w-full sm:w-auto sm:min-w-56"
        isPending={save.isPending}
        label={t('interface.dates.plain')}
        onChange={(style: string) =>
          choose({ dateStyle: style === 'own' ? null : (style as DateDisplay['dateStyle']) })
        }
        options={[
          { id: 'own', label: own(written({ dateStyle: 'medium' })) },
          ...plainStyles.map((style) => ({ id: style, label: written({ dateStyle: style }) })),
        ]}
        value={dates.dateStyle ?? 'own'}
      />
      <Select
        className="w-full sm:w-auto sm:min-w-56"
        isPending={save.isPending}
        label={t('interface.dates.long')}
        onChange={(style: string) =>
          choose({
            longDateStyle: style === 'own' ? null : (style as DateDisplay['longDateStyle']),
          })
        }
        options={[
          { id: 'own', label: own(written({ dateStyle: 'full' })) },
          ...longStyles.map((style) => ({ id: style, label: written({ dateStyle: style }) })),
        ]}
        value={dates.longDateStyle ?? 'own'}
      />
      <Select
        className="w-full sm:w-auto sm:min-w-56"
        isPending={save.isPending}
        label={t('interface.dates.clock')}
        onChange={(clock: string) =>
          choose({ hourCycle: clock === 'own' ? null : (clock as DateDisplay['hourCycle']) })
        }
        options={[
          { id: 'own', label: own(written({ timeStyle: 'short' })) },
          ...clocks.map((clock) => ({
            id: clock,
            label: t(`interface.dates.clock.${clock}`, {
              example: written({ hourCycle: clock, timeStyle: 'short' }),
            }),
          })),
        ]}
        value={dates.hourCycle ?? 'own'}
      />
      <Checkbox
        isReadOnly={save.isPending}
        isSelected={dates.relativeDates !== false}
        label={t('interface.dates.relative')}
        onChange={(relative) => choose({ relativeDates: relative ? null : false })}
      />
      <p aria-live="polite" className="text-body-sm text-fg-secondary">
        {t('interface.dates.example', {
          date: formatDateTime(now, { dateStyle: 'medium' }),
          day: formatDateTime(now, { dateStyle: 'medium', relative: true }),
          long: formatDateTime(now, { dateStyle: 'full' }),
          time: formatDateTime(now, { timeStyle: 'short' }),
        })}
      </p>
      <WriteState
        error={save.error}
        failedTitle={t('interface.save.failed')}
        errorInPlace
        floating
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        outcome={save.isSuccess ? t('interface.saved') : null}
        subject={t('interface.save.subject')}
      />
    </fieldset>
  )
}

/**
 * Which routine activity notices show. Each box saves at once, and
 * only the muted set: a checked box is a notice shown. Failures are not
 * offered: a failed download always shows, and stays until dismissed.
 */
function NoticeChoices({ preferences }: Readonly<{ preferences: InterfacePreferences }>) {
  const t = useTranslate()
  const save = useSavePreferences()
  const muted = preferences.mutedNotices ?? []
  const notices: readonly MutableNotice[] = ['grabbed', 'imported']
  return (
    <fieldset
      aria-busy={save.isPending}
      aria-describedby="interface-notices-description"
      className="grid max-w-md gap-2"
    >
      <legend className="mb-1 text-label text-fg">{t('interface.notices')}</legend>
      <p className="text-body-sm text-fg-muted" id="interface-notices-description">
        {t('interface.notices.description')}
      </p>
      {notices.map((notice) => (
        <Checkbox
          // Read-only rather than disabled while a write is out: disabling the
          // box just pressed drops its keyboard focus, and each write is
          // computed from the stored list, so a second press waits for it.
          isReadOnly={save.isPending}
          isSelected={!muted.includes(notice)}
          key={notice}
          label={t(noticeKeys[notice])}
          onChange={(shown) =>
            save.mutate({
              mutedNotices: shown
                ? muted.filter((one) => one !== notice)
                : notices.filter((one) => one === notice || muted.includes(one)),
            })
          }
        />
      ))}
      <WriteState
        error={save.error}
        failedTitle={t('interface.save.failed')}
        errorInPlace
        floating
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        outcome={save.isSuccess ? t('interface.saved') : null}
        subject={t('interface.save.subject')}
      />
    </fieldset>
  )
}
