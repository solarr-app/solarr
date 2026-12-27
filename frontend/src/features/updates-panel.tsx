import { useQuery } from '@tanstack/react-query'

import { updatesQuery, useUpdateUpdateCheck, type UpdateReport } from '../api/updates'
import type { MessageKey } from '../i18n/catalog'
import { useI18n, useTranslate } from '../i18n/i18n-context'
import { useFailureMessage, usePermission } from '../shell/permissions'
import { Checkbox, Disclosure, Fact, FactLine, Panel, StatusPill } from '../ui'
import { ReadState } from './read-state'
import { ReleaseNotes } from './release-notes'

const repository = 'https://github.com/solarr-app/solarr'

const links: readonly [MessageKey, string][] = [
  ['updates.link.upgrade', `${repository}/blob/main/docs/installation.md#upgrade`],
  ['updates.link.source', repository],
  ['updates.link.releases', `${repository}/releases`],
]

/**
 * Whether a newer Solarr exists and what it changes (ADR-0087). Solarr cannot
 * install one, so the panel leads to the steps. A failed check is said here and
 * is no health problem: nothing in the library depends on it.
 */
export function UpdatesPanel() {
  const t = useTranslate()
  const query = useQuery(updatesQuery())
  const status = query.data?.status
  return (
    <Panel
      actions={
        status === 'available' ? (
          <StatusPill tone="active">{t('updates.available')}</StatusPill>
        ) : status === 'current' ? (
          <StatusPill tone="ok">{t('updates.current')}</StatusPill>
        ) : null
      }
      title={t('updates.title')}
    >
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        subject={t('updates.pending')}
      >
        {(report) => <Updates report={report} />}
      </ReadState>
      {/* Outside the read: they hold whether or not the check answers. */}
      <ul
        aria-label={t('updates.links')}
        className="flex list-none flex-wrap gap-x-4 gap-y-2 p-0 text-body-sm"
      >
        {links.map(([label, address]) => (
          <li key={label}>
            <a
              className="text-accent underline"
              href={address}
              rel="noreferrer noopener"
              target="_blank"
            >
              {t(label)}
            </a>
          </li>
        ))}
      </ul>
    </Panel>
  )
}

function Updates({ report }: Readonly<{ report: UpdateReport }>) {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  const date = (time: string) => formatDateTime(new Date(time), { dateStyle: 'medium' })
  const known = report.latestVersion !== null
  return (
    <>
      <div className="grid gap-1 text-body-sm" data-testid="update-facts">
        <FactLine>
          <Fact>{t('updates.running', { version: report.currentVersion })}</Fact>
          {report.development ? <Fact>{t('updates.development')}</Fact> : null}
          {report.latestVersion === null ? null : (
            <Fact>{t('updates.latest', { version: report.latestVersion })}</Fact>
          )}
          {report.latestPublishedAt === null ? null : (
            <Fact>{t('updates.released', { date: date(report.latestPublishedAt) })}</Fact>
          )}
        </FactLine>
        {report.status === 'off' ? <p>{t('updates.off')}</p> : null}
        {report.status === 'unknown' && known ? <p>{t('updates.unknownVersion')}</p> : null}
        {report.failed ? (
          <p>
            {report.checkedAt === null
              ? t('updates.failed')
              : t('updates.failedSince', {
                  time: formatDateTime(new Date(report.checkedAt), {
                    dateStyle: 'medium',
                    timeStyle: 'short',
                  }),
                })}
          </p>
        ) : null}
      </div>
      {report.releases.length === 0 ? null : (
        // Closed until asked for: the lines above are the answer most readers want.
        <Disclosure
          hint={t('updates.notes.count', { count: report.releases.length })}
          label={t('updates.notes')}
        >
          {report.releases.map((release) => (
            <section className="grid min-w-0 gap-2" key={release.version}>
              <h4 className="text-title text-fg">
                {release.version}{' '}
                {release.publishedAt === null ? null : (
                  <span className="ps-1 text-body-sm font-normal text-fg-muted">
                    {date(release.publishedAt)}
                  </span>
                )}
              </h4>
              {release.notes.trim() === '' ? (
                <p className="text-body-sm text-fg-muted">{t('updates.notes.empty')}</p>
              ) : (
                <ReleaseNotes source={release.notes} />
              )}
            </section>
          ))}
        </Disclosure>
      )}
      <CheckSetting enabled={report.status !== 'off'} />
    </>
  )
}

/** Changing it is settings.manage; every role reads the result above. */
function CheckSetting({ enabled }: Readonly<{ enabled: boolean }>) {
  const t = useTranslate()
  const update = useUpdateUpdateCheck()
  const failure = useFailureMessage()
  if (!usePermission('settings.manage')) return null
  return (
    <div className="grid gap-1">
      <Checkbox
        isReadOnly={update.isPending}
        isSelected={update.isPending ? update.variables : enabled}
        label={t('updates.check')}
        onChange={(next) => update.mutate(next)}
      />
      {update.isError ? (
        <p className="text-body-sm text-status-critical" role="alert">
          {failure(update.error, t('updates.checkFailed'))}
        </p>
      ) : null}
    </div>
  )
}
