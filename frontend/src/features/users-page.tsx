import { useQuery, type UseQueryResult } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useId, useRef, useState } from 'react'

import {
  externalSignInSettingsQuery,
  importCandidatesQuery,
  importSourcesQuery,
  useCreateUser,
  useImportUsers,
  useLinkUser,
  useRemoveUser,
  useSetExternalSignIn,
  useUnlinkUser,
  useUpdateUser,
  usersQuery,
  type ImportSource,
  type RequestAllowance,
  type UserRow,
} from '../api/accounts'
import { explainedRefusal } from '../api/host-error'
import { requestDefaultsQuery, sessionQuery, type Role } from '../api/queries'
import type { RequestDefaultsRow } from '../api/reads'
import { useI18n, useTranslate, type I18nValue, type Translate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import {
  Badge,
  Button,
  Checkbox,
  type Column,
  ConfirmAction,
  DataTable,
  ModalDialog,
  ModalFooter,
  Panel,
  RadioGroup,
  RowActions,
  Select,
  TextField,
  Toast,
  useHeldRowFocus,
} from '../ui'
import {
  emptyNewPassword,
  isNewPasswordValid,
  NewPasswordFields,
  type NewPassword,
} from './password-fields'
import { ReadState } from './read-state'
import { requestKindSwitchLabel } from './requests/request-status'
import { RoleRefusal } from './role-refusal'
import { WriteState } from './write-state'

/** Least power first, so the choice a person makes by default is the safe one. */
const roles: readonly Role[] = ['requester', 'viewer', 'editor', 'admin']

type AllowanceDraft = {
  kind: string
  allowed: boolean
  limit: string
  unlimited: boolean
}

/** The host's own bound on a weekly limit. */
const MAX_WEEKLY_LIMIT = 2 ** 31 - 1

/** A saved allowance as the host keeps it, or else what a new Requester starts with. */
function buildAllowanceDrafts(
  defaults: readonly RequestDefaultsRow[],
  existing: readonly RequestAllowance[] | null,
): readonly AllowanceDraft[] {
  return defaults.map(({ kind, newRequester }) => {
    const saved = existing?.find((entry) => entry.kind === kind)
    // A media type switched on later is not requestable until it is ticked.
    const from = saved ?? (existing === null ? newRequester : { ...newRequester, allowed: false })
    return {
      allowed: from.allowed,
      kind,
      limit: String(from.weeklyLimit ?? newRequester.weeklyLimit ?? ''),
      unlimited: from.weeklyLimit === null,
    }
  })
}

/** The drafts as edited; until then what {@link buildAllowanceDrafts} makes of the defaults. */
function useAllowanceDrafts(
  defaults: RequestDefaultsRead,
  existing: readonly RequestAllowance[] | null,
) {
  const [edited, setEdited] = useState<readonly AllowanceDraft[] | null>(null)
  const drafts =
    edited ?? (defaults.data === undefined ? null : buildAllowanceDrafts(defaults.data, existing))
  return [drafts, setEdited] as const
}

function parseLimit(raw: string): number | null {
  const trimmed = raw.trim()
  if (!/^\d+$/.test(trimmed)) return null
  const parsed = Number(trimmed)
  return parsed >= 1 && parsed <= MAX_WEEKLY_LIMIT ? parsed : null
}

function areAllowanceDraftsValid(drafts: readonly AllowanceDraft[]): boolean {
  return drafts.every((entry) => entry.unlimited || parseLimit(entry.limit) !== null)
}

function toAllowancePayload(drafts: readonly AllowanceDraft[]): RequestAllowance[] {
  return drafts.map((entry) => ({
    allowed: entry.allowed,
    kind: entry.kind,
    weeklyLimit: entry.unlimited ? null : parseLimit(entry.limit),
  }))
}

function RoleSummary({ role }: Readonly<{ role: Role }>) {
  const t = useTranslate()
  return (
    <dl
      aria-live="polite"
      className="grid gap-1.5 rounded-sm border border-border/75 bg-surface-sunken/60 px-3 py-2 text-body-sm"
    >
      <div className="grid gap-0.5 sm:grid-cols-[8.5rem_minmax(0,1fr)] sm:gap-2">
        <dt className="font-medium text-fg-secondary">{t('role.summary.canSee')}</dt>
        <dd className="text-fg">{t(`role.${role}.canSee`)}</dd>
      </div>
      {role === 'admin' ? null : (
        <div className="grid gap-0.5 sm:grid-cols-[8.5rem_minmax(0,1fr)] sm:gap-2">
          <dt className="font-medium text-fg-secondary">{t('role.summary.cantSee')}</dt>
          <dd className="text-fg">{t(`role.${role}.cantSee`)}</dd>
        </div>
      )}
    </dl>
  )
}

type RequestDefaultsRead = UseQueryResult<readonly RequestDefaultsRow[]>

/** `drafts` is null until the defaults are read, and nothing can be saved then. */
function RequesterAllowancesFields({
  defaults,
  drafts,
  isDisabled,
  onChange,
  onFollowSetupLink,
  showProblems,
}: Readonly<{
  defaults: RequestDefaultsRead
  drafts: readonly AllowanceDraft[] | null
  isDisabled: boolean
  onChange: (next: readonly AllowanceDraft[]) => void
  onFollowSetupLink: () => void
  showProblems: boolean
}>) {
  const t = useTranslate()
  const id = useId()
  return (
    <ReadState
      data={drafts ?? undefined}
      error={defaults.error}
      isPending={defaults.isPending}
      onRetry={() => void defaults.refetch()}
      subject={t('users.requests.pending')}
    >
      {(rows) => {
        const updateRow = (kind: string, patch: Partial<AllowanceDraft>) => {
          onChange(rows.map((entry) => (entry.kind === kind ? { ...entry, ...patch } : entry)))
        }
        const unset = rows
          .filter(
            (entry) =>
              entry.allowed && defaults.data?.some((one) => one.kind === entry.kind && !one.setUp),
          )
          .map((entry) => requestKindSwitchLabel(t, entry.kind))
        return (
          <div className="grid gap-3">
            <fieldset className="grid min-w-0 gap-2 border-0 p-0">
              <legend className="sr-only">{t('users.requests.column.canRequest')}</legend>
              <div
                aria-hidden="true"
                className="hidden grid-cols-[minmax(0,1fr)_14rem_6rem] gap-3 text-label text-fg-secondary sm:grid"
              >
                <span>{t('users.requests.column.canRequest')}</span>
                <span>{t('users.requests.column.limit')}</span>
              </div>
              {rows.map((entry) => {
                const kind = requestKindSwitchLabel(t, entry.kind)
                const seasons = entry.kind === 'series'
                const invalid = showProblems && !entry.unlimited && parseLimit(entry.limit) === null
                const problem = `${id}-${entry.kind}`
                return (
                  <div
                    className="grid items-center gap-2 border-b border-border/50 pb-2 last:border-b-0 last:pb-0 sm:grid-cols-[minmax(0,1fr)_14rem_6rem] sm:gap-3"
                    key={entry.kind}
                  >
                    <Checkbox
                      isDisabled={isDisabled}
                      isSelected={entry.allowed}
                      label={kind}
                      onChange={(allowed) => updateRow(entry.kind, { allowed })}
                    />
                    <div className="flex items-center gap-2">
                      <TextField
                        {...(invalid ? { 'aria-describedby': problem } : {})}
                        className="w-20 shrink-0"
                        inputMode="numeric"
                        isDisabled={isDisabled || entry.unlimited}
                        isInvalid={invalid}
                        label={
                          seasons
                            ? t('users.requests.limit.seasonsLabel', { kind })
                            : t('users.requests.limit.label', { kind })
                        }
                        labelHidden
                        onChange={(limit) => updateRow(entry.kind, { limit })}
                        type="number"
                        validationBehavior="aria"
                        value={entry.limit}
                      />
                      <span className="text-body-sm text-fg-secondary">
                        {seasons
                          ? t('users.requests.unit.seasonsPerWeek', {
                              count: parseLimit(entry.limit) ?? 0,
                            })
                          : t('users.requests.unit.perWeek')}
                      </span>
                    </div>
                    <Checkbox
                      aria-label={t('users.requests.noLimit.label', { kind })}
                      isDisabled={isDisabled}
                      isSelected={entry.unlimited}
                      label={t('users.requests.noLimit')}
                      onChange={(unlimited) => updateRow(entry.kind, { unlimited })}
                    />
                    {invalid ? (
                      <p
                        className="text-body-sm text-status-critical sm:col-span-full"
                        id={problem}
                      >
                        {t('users.requests.limit.invalid', { max: String(MAX_WEEKLY_LIMIT) })}
                      </p>
                    ) : null}
                  </div>
                )
              })}
            </fieldset>
            {unset.length === 0 ? null : (
              <p className="text-body-sm text-fg-secondary">
                {t('users.requests.setupNeeded', { kinds: unset.join(', ') })}{' '}
                <Link
                  className="text-accent underline"
                  hash="requests"
                  onClick={onFollowSetupLink}
                  to="/settings/general"
                >
                  {t('users.requests.setupLink')}
                </Link>
              </p>
            )}
          </div>
        )
      }}
    </ReadState>
  )
}

/**
 * The accounts that may sign in to this host, and their roles (ADR-0054).
 *
 * Only an administrator reaches it from the settings index; anyone else who
 * opens the address is told by the host that their role cannot list accounts.
 */
export function UsersPage() {
  const t = useTranslate()
  const { formatDateTime } = useI18n()
  const canManage = usePermission('users.manage')
  const session = useQuery(sessionQuery())
  const requestsEnabled = session.data?.requestsEnabled ?? false
  const query = useQuery({ ...usersQuery(), enabled: canManage })
  const defaults = useQuery({ ...requestDefaultsQuery(), enabled: canManage && requestsEnabled })
  const sourcesQuery = useQuery({ ...importSourcesQuery(), enabled: canManage })
  const autoSignInQuery = useQuery({ ...externalSignInSettingsQuery(), enabled: canManage })
  const setAutoSignIn = useSetExternalSignIn()
  const enabledSources = (sourcesQuery.data ?? []).filter((source) => source.enabled)
  const singleSourceLabel =
    enabledSources.length === 1 ? (enabledSources[0]?.pluginDisplayName ?? null) : null
  const self = session.data?.user?.id ?? null
  const [adding, setAdding] = useState(false)
  const [importing, setImporting] = useState(false)
  const [resetting, setResetting] = useState<UserRow | null>(null)
  const [linking, setLinking] = useState<UserRow | null>(null)
  const [unlinking, setUnlinking] = useState<UserRow | null>(null)
  // The account as it was when its dialog opened.
  const [editingRequester, setEditingRequester] = useState<UserRow | null>(null)
  const [receipt, setReceipt] = useState<{ id: number; message: string } | null>(null)
  const announce = (message: string) =>
    setReceipt((current) => ({ id: (current?.id ?? 0) + 1, message }))
  // Removing an account takes its row and the focused ⋮ with it.
  const region = useRef<HTMLDivElement>(null)
  const held = useHeldRowFocus(region)
  if (!canManage) return <RoleRefusal title={t('settings.section.users')} />

  const importLabel =
    singleSourceLabel !== null
      ? t('users.import.button', { server: singleSourceLabel })
      : t('users.import.buttonGeneric')

  return (
    <div className="contents" ref={region} {...held}>
      <Panel
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button onPress={() => setImporting(true)} variant="secondary">
              {importLabel}
            </Button>
            <Button onPress={() => setAdding(true)} variant="primary">
              {t('users.add')}
            </Button>
          </div>
        }
        description={t('settings.section.users.description')}
        title={t('settings.section.users')}
      >
        {enabledSources.length > 0 && autoSignInQuery.data !== undefined ? (
          <div className="grid gap-1 border-b border-border/60 pb-3">
            <Checkbox
              isDisabled={setAutoSignIn.isPending}
              isSelected={autoSignInQuery.data}
              label={
                singleSourceLabel !== null
                  ? t('users.external.autoSignIn.label', { server: singleSourceLabel })
                  : t('users.external.autoSignIn.labelGeneric')
              }
              onChange={(next) => {
                setAutoSignIn.mutate(next, {
                  onSuccess: (saved) =>
                    announce(
                      saved
                        ? t('users.external.autoSignIn.savedOn')
                        : t('users.external.autoSignIn.savedOff'),
                    ),
                })
              }}
            />
            <p className="text-body-sm text-fg-muted">
              {requestsEnabled ? (
                t('users.external.autoSignIn.hint')
              ) : (
                <>
                  {t('users.external.autoSignIn.requestsOffHint')}{' '}
                  <Link className="text-accent underline" hash="requests" to="/settings/general">
                    {t('users.external.autoSignIn.requestsLink')}
                  </Link>
                </>
              )}
            </p>
            <WriteState
              error={setAutoSignIn.error}
              failedTitle={t('users.external.autoSignIn.failed')}
              isPending={setAutoSignIn.isPending}
              onDismiss={() => setAutoSignIn.reset()}
              subject={t('users.external.autoSignIn.subject')}
            />
          </div>
        ) : null}
        <ReadState
          data={query.data}
          error={query.error}
          isPending={query.isPending}
          onRetry={() => void query.refetch()}
          pending="rows"
          subject={t('users.pending')}
        >
          {(users) => (
            <>
              <p aria-live="polite" className="tabular-nums text-body-sm text-fg-muted">
                {t('users.count', { count: users.length })}
              </p>
              <DataTable
                caption={t('users.caption')}
                columns={columns(
                  t,
                  formatDateTime,
                  self,
                  requestsEnabled,
                  enabledSources,
                  singleSourceLabel,
                  setResetting,
                  setLinking,
                  setUnlinking,
                  setEditingRequester,
                  announce,
                )}
                data-testid="users"
                rowKey={(user) => String(user.id)}
                rows={users}
              />
            </>
          )}
        </ReadState>
        {adding ? (
          <AddUserDialog
            defaults={defaults}
            onAdded={(user) => announce(t('users.added', { username: user.username }))}
            onDone={() => setAdding(false)}
            requestsEnabled={requestsEnabled}
          />
        ) : null}
        {importing ? (
          <ImportUsersDialog
            defaults={defaults}
            onDone={() => setImporting(false)}
            onImported={(count) => announce(t('users.import.saved', { count }))}
            requestsEnabled={requestsEnabled}
            sources={enabledSources}
          />
        ) : null}
        {linking === null ? null : (
          <LinkUserDialog
            key={`link-${linking.id}`}
            onDone={() => setLinking(null)}
            onLinked={(linked) =>
              announce(
                t('users.link.saved', {
                  server: linked.authServerName ?? t('users.external.serverFallback'),
                  username: linked.username,
                }),
              )
            }
            sources={enabledSources}
            user={linking}
          />
        )}
        {unlinking === null ? null : (
          <UnlinkUserDialog
            key={`unlink-${unlinking.id}`}
            onDone={() => setUnlinking(null)}
            onUnlinked={(changed) =>
              announce(t('users.unlink.saved', { username: changed.username }))
            }
            user={unlinking}
          />
        )}
        {editingRequester === null ? null : (
          <RequesterSettingsDialog
            defaults={defaults}
            isSelf={editingRequester.id === self}
            key={`edit-${editingRequester.id}-${editingRequester.role}`}
            onDone={() => setEditingRequester(null)}
            onSaved={(changed) =>
              announce(
                editingRequester.role !== 'requester'
                  ? t('users.role.saved', {
                      role: t(`role.${changed.role}`),
                      username: changed.username,
                    })
                  : t('users.requests.saved', { username: changed.username }),
              )
            }
            user={editingRequester}
          />
        )}
        {resetting === null ? null : (
          <ResetPasswordDialog
            key={`reset-${resetting.id}`}
            onDone={() => setResetting(null)}
            onReset={() =>
              announce(t('users.resetPassword.saved', { username: resetting.username }))
            }
            user={resetting}
          />
        )}
        {receipt === null ? null : (
          <Toast key={`receipt-${receipt.id}`} message={receipt.message} />
        )}
      </Panel>
    </div>
  )
}

function columns(
  t: Translate,
  formatDateTime: I18nValue['formatDateTime'],
  self: number | null,
  requestsEnabled: boolean,
  enabledSources: readonly ImportSource[],
  singleSourceLabel: string | null,
  onReset: (user: UserRow) => void,
  onLink: (user: UserRow) => void,
  onUnlink: (user: UserRow) => void,
  onEditRequester: (user: UserRow) => void,
  announce: (message: string) => void,
): readonly Column<UserRow>[] {
  return [
    {
      cell: (user) => {
        const serverName = user.authServerName ?? t('users.external.serverFallback')
        return (
          <span className="flex min-w-0 flex-wrap items-center gap-2">
            <span className="min-w-0 break-words font-medium">{user.username}</span>
            {user.id === self ? <Badge>{t('users.you')}</Badge> : null}
            {user.authSource === 'external' ? (
              user.authServerAvailable === false ? (
                <Badge tone="attention">
                  {t('users.external.unavailable', { server: serverName })}
                </Badge>
              ) : (
                <Badge>{serverName}</Badge>
              )
            ) : null}
          </span>
        )
      },
      header: t('users.column.username'),
      id: 'username',
      mobilePriority: 'primary',
    },
    {
      cell: (user) => (
        <RoleControl
          announce={announce}
          onChooseRequester={() => onEditRequester(user)}
          requestsEnabled={requestsEnabled}
          user={user}
        />
      ),
      header: t('users.column.role'),
      id: 'role',
      mobilePriority: 'primary',
    },
    {
      cell: (user) =>
        formatDateTime(new Date(user.created), { dateStyle: 'medium', timeStyle: 'short' }),
      header: t('users.column.created'),
      id: 'created',
      mobilePriority: 'detail',
    },
    {
      cell: (user) => (
        <UserActions
          canLink={
            user.authSource === 'local' && user.role !== 'admin' && enabledSources.length > 0
          }
          isSelf={user.id === self}
          onEditRequests={() => onEditRequester(user)}
          onLink={() => onLink(user)}
          onRemoved={() => announce(t('users.removed', { username: user.username }))}
          onReset={() => onReset(user)}
          onUnlink={() => onUnlink(user)}
          requestsEnabled={requestsEnabled}
          singleSourceLabel={singleSourceLabel}
          user={user}
        />
      ),
      header: t('users.column.actions'),
      id: 'actions',
      mobilePriority: 'primary',
      role: 'actions',
    },
  ]
}

/** A role is changed where it is shown, and takes effect at once. */
function RoleControl({
  announce,
  onChooseRequester,
  requestsEnabled,
  user,
}: Readonly<{
  announce: (message: string) => void
  onChooseRequester: () => void
  requestsEnabled: boolean
  user: UserRow
}>) {
  const t = useTranslate()
  const update = useUpdateUser()
  const baseRoles =
    user.authSource === 'external' ? roles.filter((role) => role !== 'admin') : roles
  const availableRoles =
    requestsEnabled || user.role === 'requester'
      ? baseRoles
      : baseRoles.filter((role) => role !== 'requester')
  return (
    <div className="grid min-w-36 gap-1.5">
      {/* Not disabled while the write is out: the choice returns focus to
          this trigger, and a disabled trigger would drop it. A second choice
          made meanwhile is ignored instead, so two writes never race. */}
      <Select
        label={t('users.role.label', { username: user.username })}
        labelHidden
        onChange={(role) => {
          if (role === user.role || update.isPending) return
          if (role === 'requester') {
            onChooseRequester()
            return
          }
          update.mutate(
            { id: user.id, role },
            {
              onSuccess: (changed) =>
                announce(
                  t('users.role.saved', {
                    role: t(`role.${changed.role}`),
                    username: changed.username,
                  }),
                ),
            },
          )
        }}
        options={availableRoles.map((role) => ({ id: role, label: t(`role.${role}`) }))}
        value={user.role}
      />
      <WriteState
        error={explainedRefusal(update.error, t('users.lastAdmin'))}
        failedTitle={t('users.role.failed', { username: user.username })}
        floating
        isPending={update.isPending}
        onDismiss={() => update.reset()}
        subject={t('users.role.subject')}
      />
    </div>
  )
}

function UserActions({
  canLink,
  isSelf,
  onEditRequests,
  onLink,
  onRemoved,
  onReset,
  onUnlink,
  requestsEnabled,
  singleSourceLabel,
  user,
}: Readonly<{
  canLink: boolean
  isSelf: boolean
  onEditRequests: () => void
  onLink: () => void
  onRemoved: () => void
  onReset: () => void
  onUnlink: () => void
  requestsEnabled: boolean
  singleSourceLabel: string | null
  user: UserRow
}>) {
  const t = useTranslate()
  const removal = useRemoveUser()
  const [asking, setAsking] = useState(false)
  const linkLabel =
    singleSourceLabel !== null
      ? t('users.link.action', { server: singleSourceLabel })
      : t('users.link.actionGeneric')
  return (
    <div className="grid gap-2">
      <RowActions
        more={{
          actions: [
            ...(requestsEnabled && user.role === 'requester'
              ? [
                  {
                    icon: 'edit' as const,
                    id: 'requests',
                    label: t('users.requests.edit'),
                    onAction: onEditRequests,
                  },
                ]
              : []),
            ...(canLink
              ? [
                  {
                    icon: 'server' as const,
                    id: 'link',
                    label: linkLabel,
                    onAction: onLink,
                  },
                ]
              : []),
            {
              icon: 'remove',
              id: 'remove',
              isDisabled: removal.isPending,
              label: t('users.remove'),
              onAction: () => setAsking(true),
              tone: 'critical',
            },
          ],
          label: t('row.more.label', { subject: user.username }),
          tooltip: t('row.more'),
        }}
        primary={
          user.authSource === 'external'
            ? {
                accessibleLabel: t('users.unlink.title', { username: user.username }),
                icon: 'key',
                id: 'unlink',
                label: t('users.unlink.action'),
                onAction: onUnlink,
              }
            : {
                accessibleLabel: t('users.resetPassword.label', { username: user.username }),
                icon: 'key',
                id: 'reset',
                label: t('users.resetPassword'),
                onAction: onReset,
              }
        }
      />
      <ConfirmAction
        confirmLabel={t('users.remove.confirm')}
        isOpen={asking}
        isPending={removal.isPending}
        onConfirm={() => removal.mutate({ id: user.id, isSelf }, { onSuccess: onRemoved })}
        onOpenChange={setAsking}
        question={t('users.remove.question', { username: user.username })}
        tone="critical"
      >
        <div className="grid gap-2">
          <p className="text-body text-fg">{t('users.remove.consequence')}</p>
          {isSelf ? (
            <p className="text-body-sm text-status-attention">{t('users.remove.self')}</p>
          ) : null}
        </div>
      </ConfirmAction>
      <WriteState
        error={explainedRefusal(removal.error, t('users.lastAdmin'))}
        about={user.username}
        failedTitle={t('users.remove.failed')}
        floating
        isPending={removal.isPending}
        onDismiss={() => removal.reset()}
        subject={t('users.remove.subject')}
      />
    </div>
  )
}

function AddUserDialog({
  defaults,
  onAdded,
  onDone,
  requestsEnabled,
}: Readonly<{
  defaults: RequestDefaultsRead
  onAdded: (user: UserRow) => void
  onDone: () => void
  requestsEnabled: boolean
}>) {
  const t = useTranslate()
  const create = useCreateUser()
  const [username, setUsername] = useState('')
  const [role, setRole] = useState<Role>('viewer')
  const [secret, setSecret] = useState<NewPassword>(emptyNewPassword)
  const [currentAllowances, setAllowances] = useAllowanceDrafts(defaults, null)
  const [submitted, setSubmitted] = useState(false)
  const availableRoles = requestsEnabled ? roles : roles.filter((one) => one !== 'requester')
  const activeRole: Role = !requestsEnabled && role === 'requester' ? 'viewer' : role
  const awaitingDefaults = activeRole === 'requester' && currentAllowances === null
  return (
    <ModalDialog
      description={t('users.add.description')}
      isOpen
      onOpenChange={(open) => {
        if (!open) onDone()
      }}
      title={t('users.add')}
    >
      <form
        className="grid gap-4"
        noValidate
        onSubmit={(event) => {
          event.preventDefault()
          // Fields stay focusable while a write is out; Enter again
          // must not send a second one.
          if (create.isPending) return
          setSubmitted(true)
          if (username.trim().length === 0 || !isNewPasswordValid(secret)) return
          if (awaitingDefaults) return
          const requests = activeRole === 'requester' ? (currentAllowances ?? []) : null
          if (requests !== null && !areAllowanceDraftsValid(requests)) return
          create.mutate(
            {
              password: secret.password,
              role: activeRole,
              username: username.trim(),
              ...(requests === null ? {} : { requests: toAllowancePayload(requests) }),
            },
            {
              onSuccess: (user) => {
                onAdded(user)
                onDone()
              },
            },
          )
        }}
      >
        <TextField
          autoComplete="off"
          isInvalid={submitted && username.trim().length === 0}
          isReadOnly={create.isPending}
          isRequired
          label={t('login.username')}
          name="username"
          onChange={setUsername}
          validationBehavior="aria"
          value={username}
        />
        <div className="grid gap-2">
          <RadioGroup
            isDisabled={create.isPending}
            label={t('users.role')}
            onChange={setRole}
            options={availableRoles.map((one) => ({ label: t(`role.${one}`), value: one }))}
            value={activeRole}
          />
          <RoleSummary role={activeRole} />
        </div>
        {activeRole === 'requester' ? (
          <RequesterAllowancesFields
            defaults={defaults}
            drafts={currentAllowances}
            isDisabled={create.isPending}
            onChange={setAllowances}
            onFollowSetupLink={onDone}
            showProblems={submitted}
          />
        ) : null}
        <NewPasswordFields
          confirmLabel={t('login.confirmPassword')}
          isPending={create.isPending}
          onChange={setSecret}
          passwordLabel={t('login.password')}
          showProblems={submitted}
          value={secret}
        />
        <ModalFooter
          status={
            <WriteState
              error={explainedRefusal(create.error, t('users.duplicate'))}
              failedTitle={t('users.add.failed')}
              isPending={create.isPending}
              onDismiss={() => create.reset()}
              subject={t('users.add.subject')}
            />
          }
        >
          <Button
            isDisabled={awaitingDefaults}
            isPending={create.isPending}
            type="submit"
            variant="primary"
          >
            {t('users.add')}
          </Button>
          <Button isDisabled={create.isPending} onPress={onDone} variant="ghost">
            {t('action.cancel')}
          </Button>
        </ModalFooter>
      </form>
    </ModalDialog>
  )
}

function RequesterSettingsDialog({
  defaults,
  isSelf,
  onDone,
  onSaved,
  user,
}: Readonly<{
  defaults: RequestDefaultsRead
  isSelf: boolean
  onDone: () => void
  onSaved: (user: UserRow) => void
  user: UserRow
}>) {
  const t = useTranslate()
  const update = useUpdateUser()
  const [currentAllowances, setAllowances] = useAllowanceDrafts(defaults, user.requests)
  const [submitted, setSubmitted] = useState(false)
  const changingToRequester = user.role !== 'requester'
  return (
    <ModalDialog
      isOpen
      onOpenChange={(open) => {
        if (!open) onDone()
      }}
      title={
        changingToRequester
          ? isSelf
            ? t('users.requests.makeSelfTitle')
            : t('users.requests.makeTitle', { username: user.username })
          : t('users.requests.editTitle', { username: user.username })
      }
    >
      <form
        className="grid gap-4"
        noValidate
        onSubmit={(event) => {
          event.preventDefault()
          if (update.isPending || currentAllowances === null) return
          setSubmitted(true)
          if (!areAllowanceDraftsValid(currentAllowances)) return
          update.mutate(
            {
              id: user.id,
              requests: toAllowancePayload(currentAllowances),
              ...(changingToRequester ? { isSelf, role: 'requester' } : {}),
            },
            {
              onSuccess: (changed) => {
                onSaved(changed)
                onDone()
              },
            },
          )
        }}
      >
        {changingToRequester ? (
          <p className="text-body-sm text-status-attention">
            {isSelf
              ? t('users.requests.signsSelfOut')
              : t('users.requests.signsOut', { username: user.username })}
          </p>
        ) : null}
        <RequesterAllowancesFields
          defaults={defaults}
          drafts={currentAllowances}
          isDisabled={update.isPending}
          onChange={setAllowances}
          onFollowSetupLink={onDone}
          showProblems={submitted}
        />
        <RoleSummary role="requester" />
        <ModalFooter
          status={
            <WriteState
              error={explainedRefusal(update.error, t('users.lastAdmin'))}
              failedTitle={
                changingToRequester
                  ? t('users.role.failed', { username: user.username })
                  : t('users.requests.failed', { username: user.username })
              }
              isPending={update.isPending}
              onDismiss={() => update.reset()}
              subject={changingToRequester ? t('users.role.subject') : t('users.requests.subject')}
            />
          }
        >
          <Button
            isDisabled={currentAllowances === null}
            isPending={update.isPending}
            type="submit"
            variant="primary"
          >
            {changingToRequester ? t('users.requests.makeSubmit') : t('users.requests.editSubmit')}
          </Button>
          <Button isDisabled={update.isPending} onPress={onDone} variant="ghost">
            {t('action.cancel')}
          </Button>
        </ModalFooter>
      </form>
    </ModalDialog>
  )
}

function ResetPasswordDialog({
  onDone,
  onReset,
  user,
}: Readonly<{ onDone: () => void; onReset: () => void; user: UserRow }>) {
  const t = useTranslate()
  const update = useUpdateUser()
  const [secret, setSecret] = useState<NewPassword>(emptyNewPassword)
  const [submitted, setSubmitted] = useState(false)
  return (
    <ModalDialog
      description={t('users.resetPassword.description', { username: user.username })}
      isOpen
      onOpenChange={(open) => {
        if (!open) onDone()
      }}
      title={t('users.resetPassword.label', { username: user.username })}
    >
      <form
        className="grid gap-4"
        noValidate
        onSubmit={(event) => {
          event.preventDefault()
          if (update.isPending) return
          setSubmitted(true)
          if (!isNewPasswordValid(secret)) return
          update.mutate(
            { id: user.id, password: secret.password },
            {
              onSuccess: () => {
                onReset()
                onDone()
              },
            },
          )
        }}
      >
        <NewPasswordFields
          confirmLabel={t('login.confirmPassword')}
          isPending={update.isPending}
          onChange={setSecret}
          passwordLabel={t('account.password.new')}
          showProblems={submitted}
          value={secret}
        />
        <ModalFooter
          status={
            <WriteState
              error={update.error}
              failedTitle={t('users.resetPassword.failed')}
              isPending={update.isPending}
              onDismiss={() => update.reset()}
              subject={t('users.resetPassword.subject')}
            />
          }
        >
          <Button isPending={update.isPending} type="submit" variant="primary">
            {t('users.resetPassword.submit')}
          </Button>
          <Button isDisabled={update.isPending} onPress={onDone} variant="ghost">
            {t('action.cancel')}
          </Button>
        </ModalFooter>
      </form>
    </ModalDialog>
  )
}

const externalRoles: readonly ('requester' | 'viewer' | 'editor')[] = [
  'requester',
  'viewer',
  'editor',
]

function ImportUsersDialog({
  defaults,
  onDone,
  onImported,
  requestsEnabled,
  sources,
}: Readonly<{
  defaults: RequestDefaultsRead
  onDone: () => void
  onImported: (count: number) => void
  requestsEnabled: boolean
  sources: readonly ImportSource[]
}>) {
  const t = useTranslate()
  const importUsers = useImportUsers()
  const [serverKey, setServerKey] = useState<string>(sources[0]?.key ?? '')
  const activeSource = sources.find((source) => source.key === serverKey) ?? sources[0] ?? null
  const [selectedIds, setSelectedIds] = useState<readonly string[]>([])
  const availableRoles = requestsEnabled
    ? externalRoles
    : externalRoles.filter((one) => one !== 'requester')
  const [role, setRole] = useState<'requester' | 'viewer' | 'editor'>(
    requestsEnabled ? 'requester' : 'viewer',
  )
  const activeRole = !requestsEnabled && role === 'requester' ? 'viewer' : role
  const [currentAllowances, setAllowances] = useAllowanceDrafts(defaults, null)
  const [submitted, setSubmitted] = useState(false)

  const title =
    sources.length === 1 && activeSource !== null
      ? t('users.import.title', { server: activeSource.pluginDisplayName })
      : t('users.import.titleGeneric')

  if (activeSource === null) {
    return (
      <ModalDialog
        isOpen
        onOpenChange={(open) => {
          if (!open) onDone()
        }}
        title={title}
      >
        <div className="grid gap-4">
          <p className="text-body text-fg">
            {t('users.import.noServer')}{' '}
            <Link className="text-accent underline" onClick={onDone} to="/settings/media-servers">
              {t('users.import.connectLink')}
            </Link>
          </p>
          <ModalFooter>
            <Button onPress={onDone} variant="secondary">
              {t('action.cancel')}
            </Button>
          </ModalFooter>
        </div>
      </ModalDialog>
    )
  }

  return (
    <ImportUsersForm
      activeRole={activeRole}
      availableRoles={availableRoles}
      currentAllowances={currentAllowances}
      defaults={defaults}
      importUsers={importUsers}
      onDone={onDone}
      onImported={onImported}
      selectedIds={selectedIds}
      setAllowances={setAllowances}
      setRole={setRole}
      setSelectedIds={setSelectedIds}
      setServerKey={(next) => {
        setServerKey(next)
        setSelectedIds([])
      }}
      setSubmitted={setSubmitted}
      source={activeSource}
      sources={sources}
      submitted={submitted}
      title={title}
    />
  )
}

function ImportUsersForm({
  activeRole,
  availableRoles,
  currentAllowances,
  defaults,
  importUsers,
  onDone,
  onImported,
  selectedIds,
  setAllowances,
  setRole,
  setSelectedIds,
  setServerKey,
  setSubmitted,
  source,
  sources,
  submitted,
  title,
}: Readonly<{
  activeRole: 'requester' | 'viewer' | 'editor'
  availableRoles: readonly ('requester' | 'viewer' | 'editor')[]
  currentAllowances: readonly AllowanceDraft[] | null
  defaults: RequestDefaultsRead
  importUsers: ReturnType<typeof useImportUsers>
  onDone: () => void
  onImported: (count: number) => void
  selectedIds: readonly string[]
  setAllowances: (next: readonly AllowanceDraft[]) => void
  setRole: (role: 'requester' | 'viewer' | 'editor') => void
  setSelectedIds: (next: readonly string[]) => void
  setServerKey: (key: string) => void
  setSubmitted: (value: boolean) => void
  source: ImportSource
  sources: readonly ImportSource[]
  submitted: boolean
  title: string
}>) {
  const t = useTranslate()
  const candidatesQuery = useQuery(importCandidatesQuery(source.key))
  const awaitingDefaults = activeRole === 'requester' && currentAllowances === null
  const missingSelection = submitted && selectedIds.length === 0

  return (
    <ModalDialog
      description={t('users.import.description')}
      isOpen
      onOpenChange={(open) => {
        if (!open) onDone()
      }}
      title={title}
    >
      <form
        className="grid gap-4"
        noValidate
        onSubmit={(event) => {
          event.preventDefault()
          if (importUsers.isPending) return
          setSubmitted(true)
          if (selectedIds.length === 0 || awaitingDefaults) return
          const requests = activeRole === 'requester' ? (currentAllowances ?? []) : null
          if (requests !== null && !areAllowanceDraftsValid(requests)) return
          importUsers.mutate(
            {
              externalUserIds: selectedIds,
              role: activeRole,
              serverKey: source.key,
              ...(requests === null ? {} : { requests: toAllowancePayload(requests) }),
            },
            {
              onSuccess: (created) => {
                onImported(created.length)
                onDone()
              },
            },
          )
        }}
      >
        {sources.length > 1 ? (
          <Select
            label={t('users.import.serverLabel')}
            onChange={setServerKey}
            options={sources.map((item) => ({ id: item.key, label: item.name }))}
            value={source.key}
          />
        ) : null}
        <ReadState
          data={candidatesQuery.data}
          error={candidatesQuery.error}
          isPending={candidatesQuery.isPending}
          onRetry={() => void candidatesQuery.refetch()}
          pending="rows"
          subject={t('users.import.pending')}
        >
          {(candidates) =>
            candidates.length === 0 ? (
              <p className="text-body-sm text-fg-muted">{t('users.import.empty')}</p>
            ) : (
              <fieldset className="grid max-h-64 min-w-0 gap-2 overflow-y-auto border-0 p-0">
                <legend className="mb-1 text-label font-medium text-fg-secondary">
                  {t('users.import.people')}
                </legend>
                {candidates.map((candidate) => {
                  const selectable = candidate.status === 'available'
                  const checked = selectedIds.includes(candidate.id)
                  return (
                    <div
                      className="flex flex-wrap items-center justify-between gap-2 border-b border-border/50 pb-2 last:border-b-0 last:pb-0"
                      key={candidate.id}
                    >
                      <Checkbox
                        isDisabled={importUsers.isPending || !selectable}
                        isSelected={checked}
                        label={candidate.username}
                        onChange={(isSelected) => {
                          setSelectedIds(
                            isSelected
                              ? [...selectedIds, candidate.id]
                              : selectedIds.filter((id) => id !== candidate.id),
                          )
                        }}
                      />
                      {candidate.status === 'available' ? null : (
                        <Badge tone={candidate.status === 'imported' ? 'neutral' : 'attention'}>
                          {t(`users.import.status.${candidate.status}`)}
                        </Badge>
                      )}
                    </div>
                  )
                })}
              </fieldset>
            )
          }
        </ReadState>
        {missingSelection ? (
          <p className="text-body-sm text-status-critical" role="alert">
            {t('users.import.chooseOne')}
          </p>
        ) : null}
        <div className="grid gap-2">
          <RadioGroup
            isDisabled={importUsers.isPending}
            label={t('users.role')}
            onChange={(next) => setRole(next)}
            options={availableRoles.map((one) => ({ label: t(`role.${one}`), value: one }))}
            value={activeRole}
          />
          <RoleSummary role={activeRole} />
        </div>
        {activeRole === 'requester' ? (
          <RequesterAllowancesFields
            defaults={defaults}
            drafts={currentAllowances}
            isDisabled={importUsers.isPending}
            onChange={setAllowances}
            onFollowSetupLink={onDone}
            showProblems={submitted}
          />
        ) : null}
        <ModalFooter
          status={
            <WriteState
              error={importUsers.error}
              failedTitle={t('users.import.failed')}
              isPending={importUsers.isPending}
              onDismiss={() => importUsers.reset()}
              subject={t('users.import.subject')}
            />
          }
        >
          <Button
            isDisabled={awaitingDefaults || candidatesQuery.isPending || candidatesQuery.isError}
            isPending={importUsers.isPending}
            type="submit"
            variant="primary"
          >
            {t('users.import.submit', { count: selectedIds.length })}
          </Button>
          <Button isDisabled={importUsers.isPending} onPress={onDone} variant="ghost">
            {t('action.cancel')}
          </Button>
        </ModalFooter>
      </form>
    </ModalDialog>
  )
}

function LinkUserDialog({
  onDone,
  onLinked,
  sources,
  user,
}: Readonly<{
  onDone: () => void
  onLinked: (user: UserRow) => void
  sources: readonly ImportSource[]
  user: UserRow
}>) {
  const t = useTranslate()
  const link = useLinkUser()
  const [serverKey, setServerKey] = useState<string>(sources[0]?.key ?? '')
  const activeSource = sources.find((source) => source.key === serverKey) ?? sources[0] ?? null
  const [externalUserId, setExternalUserId] = useState<string>('')
  const candidatesQuery = useQuery({
    ...importCandidatesQuery(activeSource?.key ?? ''),
    enabled: activeSource !== null,
  })
  const choices = (candidatesQuery.data ?? []).filter(
    (candidate) => !candidate.disabled && candidate.status !== 'imported',
  )
  const chosenId = choices.some((one) => one.id === externalUserId)
    ? externalUserId
    : (choices[0]?.id ?? '')

  return (
    <ModalDialog
      description={t('users.link.description', { username: user.username })}
      isOpen
      onOpenChange={(open) => {
        if (!open) onDone()
      }}
      title={t('users.link.title', { username: user.username })}
    >
      <form
        className="grid gap-4"
        noValidate
        onSubmit={(event) => {
          event.preventDefault()
          if (link.isPending || activeSource === null || !chosenId) return
          link.mutate(
            { externalUserId: chosenId, id: user.id, serverKey: activeSource.key },
            {
              onSuccess: (linked) => {
                onLinked(linked)
                onDone()
              },
            },
          )
        }}
      >
        {sources.length > 1 && activeSource !== null ? (
          <Select
            label={t('users.import.serverLabel')}
            onChange={(next) => {
              setServerKey(next)
              setExternalUserId('')
            }}
            options={sources.map((item) => ({ id: item.key, label: item.name }))}
            value={activeSource.key}
          />
        ) : null}
        {activeSource === null ? null : (
          <ReadState
            data={candidatesQuery.data}
            error={candidatesQuery.error}
            isPending={candidatesQuery.isPending}
            onRetry={() => void candidatesQuery.refetch()}
            subject={t('users.import.pending')}
          >
            {() =>
              choices.length === 0 ? (
                <p className="text-body-sm text-fg-muted">{t('users.link.none')}</p>
              ) : (
                <Select
                  label={t('users.link.personLabel', { server: activeSource.name })}
                  onChange={setExternalUserId}
                  options={choices.map((item) => ({ id: item.id, label: item.username }))}
                  value={chosenId}
                />
              )
            }
          </ReadState>
        )}
        <ModalFooter
          status={
            <WriteState
              error={link.error}
              failedTitle={t('users.link.failed', { username: user.username })}
              isPending={link.isPending}
              onDismiss={() => link.reset()}
              subject={t('users.link.subject')}
            />
          }
        >
          <Button
            isDisabled={activeSource === null || !chosenId}
            isPending={link.isPending}
            type="submit"
            variant="primary"
          >
            {t('users.link.submit')}
          </Button>
          <Button isDisabled={link.isPending} onPress={onDone} variant="ghost">
            {t('action.cancel')}
          </Button>
        </ModalFooter>
      </form>
    </ModalDialog>
  )
}

function UnlinkUserDialog({
  onDone,
  onUnlinked,
  user,
}: Readonly<{
  onDone: () => void
  onUnlinked: (user: UserRow) => void
  user: UserRow
}>) {
  const t = useTranslate()
  const unlink = useUnlinkUser()
  const [secret, setSecret] = useState<NewPassword>(emptyNewPassword)
  const [submitted, setSubmitted] = useState(false)
  return (
    <ModalDialog
      description={t('users.unlink.description', { username: user.username })}
      isOpen
      onOpenChange={(open) => {
        if (!open) onDone()
      }}
      title={t('users.unlink.title', { username: user.username })}
    >
      <form
        className="grid gap-4"
        noValidate
        onSubmit={(event) => {
          event.preventDefault()
          if (unlink.isPending) return
          setSubmitted(true)
          if (!isNewPasswordValid(secret)) return
          unlink.mutate(
            { id: user.id, password: secret.password },
            {
              onSuccess: (changed) => {
                onUnlinked(changed)
                onDone()
              },
            },
          )
        }}
      >
        <NewPasswordFields
          confirmLabel={t('login.confirmPassword')}
          isPending={unlink.isPending}
          onChange={setSecret}
          passwordLabel={t('account.password.new')}
          showProblems={submitted}
          value={secret}
        />
        <ModalFooter
          status={
            <WriteState
              error={unlink.error}
              failedTitle={t('users.unlink.failed', { username: user.username })}
              isPending={unlink.isPending}
              onDismiss={() => unlink.reset()}
              subject={t('users.unlink.subject')}
            />
          }
        >
          <Button isPending={unlink.isPending} type="submit" variant="primary">
            {t('users.unlink.submit')}
          </Button>
          <Button isDisabled={unlink.isPending} onPress={onDone} variant="ghost">
            {t('action.cancel')}
          </Button>
        </ModalFooter>
      </form>
    </ModalDialog>
  )
}
