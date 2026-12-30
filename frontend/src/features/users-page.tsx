import { useQuery, type UseQueryResult } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useId, useRef, useState } from 'react'

import {
  useCreateUser,
  useRemoveUser,
  useUpdateUser,
  usersQuery,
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
  const self = session.data?.user?.id ?? null
  const [adding, setAdding] = useState(false)
  const [resetting, setResetting] = useState<UserRow | null>(null)
  // The account as it was when its dialog opened.
  const [editingRequester, setEditingRequester] = useState<UserRow | null>(null)
  const [receipt, setReceipt] = useState<{ id: number; message: string } | null>(null)
  const announce = (message: string) =>
    setReceipt((current) => ({ id: (current?.id ?? 0) + 1, message }))
  // Removing an account takes its row and the focused ⋮ with it.
  const region = useRef<HTMLDivElement>(null)
  const held = useHeldRowFocus(region)
  if (!canManage) return <RoleRefusal title={t('settings.section.users')} />

  return (
    <div className="contents" ref={region} {...held}>
      <Panel
        actions={
          <Button onPress={() => setAdding(true)} variant="primary">
            {t('users.add')}
          </Button>
        }
        description={t('settings.section.users.description')}
        title={t('settings.section.users')}
      >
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
                  setResetting,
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
        {editingRequester === null ? null : (
          <RequesterSettingsDialog
            defaults={defaults}
            isSelf={editingRequester.id === self}
            key={`${editingRequester.id}-${editingRequester.role}`}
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
            key={resetting.id}
            onDone={() => setResetting(null)}
            onReset={() =>
              announce(t('users.resetPassword.saved', { username: resetting.username }))
            }
            user={resetting}
          />
        )}
        {receipt === null ? null : <Toast key={receipt.id} message={receipt.message} />}
      </Panel>
    </div>
  )
}

function columns(
  t: Translate,
  formatDateTime: I18nValue['formatDateTime'],
  self: number | null,
  requestsEnabled: boolean,
  onReset: (user: UserRow) => void,
  onEditRequester: (user: UserRow) => void,
  announce: (message: string) => void,
): readonly Column<UserRow>[] {
  return [
    {
      cell: (user) => (
        <span className="flex min-w-0 flex-wrap items-center gap-2">
          <span className="min-w-0 break-words font-medium">{user.username}</span>
          {user.id === self ? <Badge>{t('users.you')}</Badge> : null}
        </span>
      ),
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
          isSelf={user.id === self}
          onEditRequests={() => onEditRequester(user)}
          onRemoved={() => announce(t('users.removed', { username: user.username }))}
          onReset={() => onReset(user)}
          requestsEnabled={requestsEnabled}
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
  const availableRoles =
    requestsEnabled || user.role === 'requester'
      ? roles
      : roles.filter((role) => role !== 'requester')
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
  isSelf,
  onEditRequests,
  onRemoved,
  onReset,
  requestsEnabled,
  user,
}: Readonly<{
  isSelf: boolean
  onEditRequests: () => void
  onRemoved: () => void
  onReset: () => void
  requestsEnabled: boolean
  user: UserRow
}>) {
  const t = useTranslate()
  const removal = useRemoveUser()
  const [asking, setAsking] = useState(false)
  // Resetting a password is the routine visit here and stays visible;
  // editing request allowances (for a Requester) and removing an account sit
  // in the overflow.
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
        primary={{
          accessibleLabel: t('users.resetPassword.label', { username: user.username }),
          icon: 'key',
          id: 'reset',
          label: t('users.resetPassword'),
          onAction: onReset,
        }}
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
