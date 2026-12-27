import { useQuery } from '@tanstack/react-query'
import { useRef, useState } from 'react'

import {
  useCreateUser,
  useRemoveUser,
  useUpdateUser,
  usersQuery,
  type UserRow,
} from '../api/accounts'
import { explainedRefusal } from '../api/host-error'
import { sessionQuery, type Role } from '../api/queries'
import { useI18n, useTranslate, type I18nValue, type Translate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import {
  Badge,
  Button,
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
import { RoleRefusal } from './role-refusal'
import { WriteState } from './write-state'

/** Least power first, so the choice a person makes by default is the safe one. */
const roles: readonly Role[] = ['viewer', 'editor', 'admin']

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
  const query = useQuery({ ...usersQuery(), enabled: canManage })
  const session = useQuery(sessionQuery())
  const self = session.data?.user?.id ?? null
  const [adding, setAdding] = useState(false)
  const [resetting, setResetting] = useState<UserRow | null>(null)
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
                columns={columns(t, formatDateTime, self, setResetting, announce)}
                data-testid="users"
                rowKey={(user) => String(user.id)}
                rows={users}
              />
            </>
          )}
        </ReadState>
        {adding ? (
          <AddUserDialog
            onAdded={(user) => announce(t('users.added', { username: user.username }))}
            onDone={() => setAdding(false)}
          />
        ) : null}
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
  onReset: (user: UserRow) => void,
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
      cell: (user) => <RoleControl announce={announce} user={user} />,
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
          onRemoved={() => announce(t('users.removed', { username: user.username }))}
          onReset={() => onReset(user)}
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
  user,
}: Readonly<{ announce: (message: string) => void; user: UserRow }>) {
  const t = useTranslate()
  const update = useUpdateUser()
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
        options={roles.map((role) => ({ id: role, label: t(`role.${role}`) }))}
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
  onRemoved,
  onReset,
  user,
}: Readonly<{ isSelf: boolean; onRemoved: () => void; onReset: () => void; user: UserRow }>) {
  const t = useTranslate()
  const removal = useRemoveUser()
  const [asking, setAsking] = useState(false)
  // Resetting a password is the routine visit here and stays visible;
  // removing an account sits in the overflow and still asks by name.
  return (
    <div className="grid gap-2">
      <RowActions
        more={{
          actions: [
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
  onAdded,
  onDone,
}: Readonly<{ onAdded: (user: UserRow) => void; onDone: () => void }>) {
  const t = useTranslate()
  const create = useCreateUser()
  const [username, setUsername] = useState('')
  const [role, setRole] = useState<Role>('viewer')
  const [secret, setSecret] = useState<NewPassword>(emptyNewPassword)
  const [submitted, setSubmitted] = useState(false)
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
          create.mutate(
            { password: secret.password, role, username: username.trim() },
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
        <div className="grid gap-1.5">
          <RadioGroup
            isDisabled={create.isPending}
            label={t('users.role')}
            onChange={setRole}
            options={roles.map((one) => ({ label: t(`role.${one}`), value: one }))}
            value={role}
          />
          <p aria-live="polite" className="text-body-sm text-fg-muted">
            {t(`role.${role}.description`)}
          </p>
        </div>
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
          <Button isPending={create.isPending} type="submit" variant="primary">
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
