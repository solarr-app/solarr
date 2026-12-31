import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, type ReactNode } from 'react'

import { forgetReads, useCreateUser } from '../api/accounts'
import { codedRefusal, HostError, hostMessage } from '../api/host-error'
import {
  createSession,
  isSignedIn,
  pollQuickConnect,
  sessionKey,
  sessionQuery,
  startQuickConnect,
  type ExternalSignInOption,
  type QuickConnectChallenge,
  type Session,
} from '../api/queries'
import { announceSignIn } from '../api/session-sync'
import type { MessageKey } from '../i18n/catalog'
import { useTranslate, type Translate } from '../i18n/i18n-context'
import { UnreachableHost } from '../shell/session-gate'
import { Button, Panel, PendingState, RadioGroup, Select, TextField } from '../ui'
import {
  emptyNewPassword,
  isNewPasswordValid,
  NewPasswordFields,
  type NewPassword,
} from './password-fields'

export type LoginPageProps = {
  /** Where the reader was headed before the gate sent them here. */
  onAuthenticated: () => void
}

/**
 * The only surface a reader without a session can reach.
 *
 * Every other route reads the host before it renders, so a signed-out visit
 * has nothing to show. The root gate sends those visits here, and the host's
 * own answer about the session decides which step this is: a host with no
 * account yet asks for its first administrator, behind the one-time setup
 * code from its log (ADR-0066), and otherwise it is a username and password
 * (or a connected media server when offered, ADR-0101).
 */
export function LoginPage({ onAuthenticated }: Readonly<LoginPageProps>) {
  const t = useTranslate()
  const session = useQuery(sessionQuery())
  // Said above whichever step the host's answer leads to, so a step that ends
  // by sending the reader back a step can still say why.
  const [notice, setNotice] = useState<string | null>(null)
  const data = session.data
  if (data === undefined) {
    if (session.error !== null) {
      return (
        <UnreachableHost
          message={hostMessage(session.error, t('session.unreachable'))}
          onRetry={() => void session.refetch()}
        />
      )
    }
    return <PendingState subject={t('page.login.title')} />
  }
  const step = stepOf(data)
  const noticeLine =
    notice === null ? null : (
      <p className="text-body-sm text-status-attention" role="status">
        {notice}
      </p>
    )
  if (step === 'administrator') {
    return (
      <CreateAdministrator
        notice={noticeLine}
        onAuthenticated={onAuthenticated}
        onNotice={setNotice}
      />
    )
  }
  if (data.externalSignIn.length > 0) {
    return (
      <SignInChoice
        notice={noticeLine}
        onAuthenticated={onAuthenticated}
        options={data.externalSignIn}
      />
    )
  }
  return <PasswordSignIn notice={noticeLine} onAuthenticated={onAuthenticated} />
}

type Step = 'administrator' | 'password'

function stepOf(session: Session): Step {
  return session.setupRequired ? 'administrator' : 'password'
}

/**
 * The sentence for a sign-in the host did not accept.
 *
 * Distinct answers with distinct remedies: wrong credentials are retyped, a
 * throttle is waited out, an unreachable host/media server is nothing the
 * reader typed at all, and a local username collision sends them to the local
 * tab.
 */
function signInFailure(
  t: Translate,
  error: unknown,
  invalid: MessageKey,
  serverName?: string,
): string {
  if (!(error instanceof HostError) || error.status === 0) return t('login.unreachable')
  if (serverName !== undefined) {
    if (error.status === 503 && codedRefusal(error, 'auth_server_unreachable') !== null) {
      return t('login.external.unreachable', { server: serverName })
    }
    if (error.status === 409 && codedRefusal(error, 'username_taken') !== null) {
      return t('login.external.usernameTaken')
    }
    if (error.status === 409 && codedRefusal(error, 'quick_connect_disabled') !== null) {
      return t('login.quickConnect.disabled', { server: serverName })
    }
    if (error.status === 410) {
      return t('login.quickConnect.expired')
    }
  }
  if (error.status === 401) return t(invalid)
  if (error.status === 429) {
    return error.retryAfter === null
      ? t('login.throttledLater')
      : t('login.throttled', { minutes: Math.max(1, Math.ceil(error.retryAfter / 60)) })
  }
  return hostMessage(error, t('state.error.title'))
}

function Failure({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <p className="text-body-sm text-status-critical" role="alert">
      {children}
    </p>
  )
}

function useAcceptSession(onAuthenticated: () => void) {
  const queryClient = useQueryClient()
  return (session: Session) => {
    // Someone else's reads may still be cached here; never show them.
    const previous = queryClient.getQueryData<Session>(sessionKey)?.user?.id ?? null
    if ((session.user?.id ?? null) !== previous) forgetReads(queryClient)
    queryClient.setQueryData(sessionKey, session)
    if (isSignedIn(session)) {
      announceSignIn()
      onAuthenticated()
    }
  }
}

function SignInChoice({
  notice,
  onAuthenticated,
  options,
}: Readonly<{
  notice: ReactNode
  onAuthenticated: () => void
  options: readonly ExternalSignInOption[]
}>) {
  const t = useTranslate()
  const [mode, setMode] = useState<'external' | 'local'>('external')
  const [selectedKey, setSelectedKey] = useState<string>(options[0]?.serverKey ?? '')
  const [usingQuickConnect, setUsingQuickConnect] = useState(false)
  const selectedServer =
    options.find((option) => option.serverKey === selectedKey) ?? options[0] ?? null
  const uniquePlugins = new Set(options.map((option) => option.pluginDisplayName))
  const externalLabel =
    uniquePlugins.size === 1 && options[0] !== undefined
      ? options[0].pluginDisplayName
      : t('login.method.mediaServer')
  const description =
    mode === 'external' && selectedServer !== null
      ? t('login.external.intro', { server: selectedServer.name })
      : t('login.intro')

  return (
    <Panel description={description} title={t('login.title')}>
      <div className="grid max-w-sm gap-4">
        {notice}
        <RadioGroup
          label={t('login.method.label')}
          labelHidden
          onChange={(next) => {
            setMode(next)
            setUsingQuickConnect(false)
          }}
          options={[
            { label: externalLabel, value: 'external' },
            { label: t('login.method.local'), value: 'local' },
          ]}
          value={mode}
          variant="segmented"
        />
        {mode === 'local' || selectedServer === null ? (
          <PasswordForm onAuthenticated={onAuthenticated} />
        ) : (
          <div className="grid gap-3">
            {options.length > 1 ? (
              <Select
                label={t('login.server.label')}
                onChange={(next) => {
                  setSelectedKey(next)
                  setUsingQuickConnect(false)
                }}
                options={options.map((option) => ({ id: option.serverKey, label: option.name }))}
                value={selectedServer.serverKey}
              />
            ) : null}
            {usingQuickConnect && selectedServer.supportsQuickConnect ? (
              <QuickConnectFlow
                key={selectedServer.serverKey}
                onAuthenticated={onAuthenticated}
                onUsePassword={() => setUsingQuickConnect(false)}
                server={selectedServer}
              />
            ) : (
              <PasswordForm
                key={selectedServer.serverKey}
                extraActions={
                  selectedServer.supportsQuickConnect ? (
                    <Button onPress={() => setUsingQuickConnect(true)} variant="secondary">
                      {t('login.quickConnect.button')}
                    </Button>
                  ) : null
                }
                invalidKey="login.external.invalid"
                onAuthenticated={onAuthenticated}
                serverKey={selectedServer.serverKey}
                serverName={selectedServer.name}
              />
            )}
          </div>
        )}
      </div>
    </Panel>
  )
}

function QuickConnectFlow({
  onAuthenticated,
  onUsePassword,
  server,
}: Readonly<{
  onAuthenticated: () => void
  onUsePassword: () => void
  server: ExternalSignInOption
}>) {
  const t = useTranslate()
  const acceptSession = useAcceptSession(onAuthenticated)
  const [challenge, setChallenge] = useState<QuickConnectChallenge | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [copied, setCopied] = useState(false)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true
    setError(null)
    setChallenge(null)
    setCopied(false)
    void startQuickConnect(server.serverKey)
      .then((started) => {
        if (active) setChallenge(started)
      })
      .catch((caught: unknown) => {
        if (active) setError(caught)
      })
    return () => {
      active = false
    }
  }, [attempt, server.serverKey])

  useEffect(() => {
    if (challenge === null) return
    let active = true
    let timer: ReturnType<typeof setTimeout> | null = null
    const poll = () => {
      void pollQuickConnect(challenge.challengeId)
        .then((result) => {
          if (!active) return
          if (result.status === 'authenticated') {
            acceptSession(result.session)
            return
          }
          setError(null)
          timer = setTimeout(poll, 2000)
        })
        .catch((caught: unknown) => {
          if (!active) return
          if (caught instanceof HostError && caught.status === 503) {
            setError(caught)
            timer = setTimeout(poll, 3000)
            return
          }
          setError(caught)
          setChallenge(null)
        })
    }
    timer = setTimeout(poll, 2000)
    return () => {
      active = false
      if (timer !== null) clearTimeout(timer)
    }
    // acceptSession reads the stable queryClient and callback.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [challenge?.challengeId])

  const copyCode = async () => {
    if (challenge === null) return
    try {
      if (navigator.clipboard !== undefined) {
        await navigator.clipboard.writeText(challenge.code)
        setCopied(true)
        return
      }
      const field = document.createElement('textarea')
      field.value = challenge.code
      field.setAttribute('readonly', '')
      field.style.position = 'fixed'
      field.style.opacity = '0'
      document.body.appendChild(field)
      field.select()
      const ok = document.execCommand('copy')
      document.body.removeChild(field)
      setCopied(ok)
    } catch {
      setCopied(false)
    }
  }

  return (
    <div className="grid gap-3">
      {challenge === null && error === null ? (
        <p className="text-body-sm text-fg-secondary" role="status">
          {t('login.quickConnect.starting')}
        </p>
      ) : null}
      {challenge !== null ? (
        <div className="grid gap-2 rounded-sm border border-border bg-surface-sunken/50 p-3">
          <p className="text-body-sm text-fg-secondary">
            {t('login.quickConnect.instructions', { server: server.name })}
          </p>
          <div className="flex flex-wrap items-center gap-3">
            <code
              aria-label={t('login.quickConnect.codeLabel')}
              className="font-mono text-display font-semibold tracking-widest tabular-nums text-fg"
            >
              {challenge.code}
            </code>
            <Button onPress={() => void copyCode()} variant="secondary">
              {copied ? t('login.quickConnect.copied') : t('login.quickConnect.copy')}
            </Button>
          </div>
          <p className="text-body-sm text-fg-muted" role="status">
            {t('login.quickConnect.waiting')}
          </p>
        </div>
      ) : null}
      {error !== null ? (
        <Failure>{signInFailure(t, error, 'login.quickConnect.refused', server.name)}</Failure>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {challenge === null && error !== null ? (
          <Button onPress={() => setAttempt((count) => count + 1)} variant="primary">
            {t('login.quickConnect.retry')}
          </Button>
        ) : null}
        <Button onPress={onUsePassword} variant="ghost">
          {t('login.quickConnect.usePassword')}
        </Button>
      </div>
    </div>
  )
}

function PasswordSignIn({
  notice,
  onAuthenticated,
}: Readonly<{ notice: ReactNode; onAuthenticated: () => void }>) {
  const t = useTranslate()
  return (
    <Panel description={t('login.intro')} title={t('login.title')}>
      <div className="grid max-w-sm gap-3">
        {notice}
        <PasswordForm onAuthenticated={onAuthenticated} />
      </div>
    </Panel>
  )
}

function PasswordForm({
  extraActions,
  invalidKey = 'login.invalidCredentials',
  onAuthenticated,
  serverKey,
  serverName,
}: Readonly<{
  extraActions?: ReactNode
  invalidKey?: MessageKey
  onAuthenticated: () => void
  serverKey?: string
  serverName?: string
}>) {
  const t = useTranslate()
  const acceptSession = useAcceptSession(onAuthenticated)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const signIn = useMutation({
    mutationFn: createSession,
    onSuccess: (session) => {
      setPassword('')
      acceptSession(session)
    },
  })

  return (
    <form
      className="grid gap-3"
      onSubmit={(event) => {
        event.preventDefault()
        // The submit stays focusable while the host answers.
        if (signIn.isPending) return
        signIn.mutate({
          password,
          username,
          ...(serverKey === undefined ? {} : { serverKey }),
        })
      }}
    >
      <TextField
        autoComplete="username"
        isRequired
        label={t('login.username')}
        name="username"
        onChange={setUsername}
        value={username}
      />
      <TextField
        autoComplete="current-password"
        isRequired
        label={t('login.password')}
        name="password"
        onChange={setPassword}
        type="password"
        value={password}
      />
      <div className="flex flex-wrap items-center gap-2">
        <Button
          isDisabled={username.trim().length === 0 || password.length === 0}
          isPending={signIn.isPending}
          type="submit"
          variant="primary"
        >
          {signIn.isPending ? t('login.submitting') : t('login.submit')}
        </Button>
        {extraActions}
      </div>
      {signIn.isError ? (
        <Failure>{signInFailure(t, signIn.error, invalidKey, serverName)}</Failure>
      ) : null}
    </form>
  )
}

/**
 * The first visit to a host with no account: whoever holds the setup code
 * from the host's log names its administrator and is signed in as it. The
 * host closes this step the moment any account exists, so a later visitor is
 * sent on to sign in.
 */
function CreateAdministrator({
  notice,
  onAuthenticated,
  onNotice,
}: Readonly<{
  notice: ReactNode
  onAuthenticated: () => void
  onNotice: (notice: string | null) => void
}>) {
  const t = useTranslate()
  const queryClient = useQueryClient()
  const create = useCreateUser()
  const [setupCode, setSetupCode] = useState('')
  const [username, setUsername] = useState('')
  const [secret, setSecret] = useState<NewPassword>(emptyNewPassword)
  const [submitted, setSubmitted] = useState(false)
  const [codeRefused, setCodeRefused] = useState(false)
  const codeMissing = submitted && setupCode.trim().length === 0
  const codeProblem = codeMissing
    ? t('login.setupCode.missing')
    : codeRefused
      ? t('login.setupCode.wrong')
      : undefined

  // A refusal means either someone else's first account ended setup, which
  // moves this page on to signing in and says why, or the code was wrong.
  const readRefusal = async () => {
    const session = await queryClient.fetchQuery({ ...sessionQuery(), staleTime: 0 })
    if (!session.setupRequired) onNotice(t('login.setupClosed'))
    else setCodeRefused(true)
  }

  return (
    <Panel description={t('login.admin.intro')} title={t('login.admin.title')}>
      <form
        className="grid max-w-sm gap-3"
        noValidate
        onSubmit={(event) => {
          event.preventDefault()
          // Fields stay focusable while a write is out; Enter again
          // must not send a second one.
          if (create.isPending) return
          setSubmitted(true)
          setCodeRefused(false)
          if (
            setupCode.trim().length === 0 ||
            username.trim().length === 0 ||
            !isNewPasswordValid(secret)
          ) {
            return
          }
          onNotice(null)
          create.mutate(
            {
              password: secret.password,
              role: 'admin',
              setupCode: setupCode.trim(),
              username: username.trim(),
            },
            {
              onError: (error) => {
                if (error instanceof HostError && (error.status === 401 || error.status === 403)) {
                  void readRefusal().catch(() => undefined)
                }
              },
              onSuccess: async () => {
                // The host signed this browser in as the new admin; read the
                // session back rather than assume what it became.
                const session = await queryClient.fetchQuery({ ...sessionQuery(), staleTime: 0 })
                if (isSignedIn(session)) {
                  announceSignIn()
                  onAuthenticated()
                }
              },
            },
          )
        }}
      >
        {notice}
        <TextField
          autoComplete="off"
          description={t('login.setupCode.help')}
          errorMessage={codeProblem}
          isInvalid={codeProblem !== undefined}
          isReadOnly={create.isPending}
          isRequired
          label={t('login.setupCode')}
          name="setup-code"
          onChange={(value) => {
            setSetupCode(value)
            setCodeRefused(false)
          }}
          spellCheck="false"
          validationBehavior="aria"
          value={setupCode}
        />
        <TextField
          autoComplete="username"
          isInvalid={submitted && username.trim().length === 0}
          isReadOnly={create.isPending}
          isRequired
          label={t('login.username')}
          name="username"
          onChange={setUsername}
          validationBehavior="aria"
          value={username}
        />
        <NewPasswordFields
          confirmLabel={t('login.confirmPassword')}
          isPending={create.isPending}
          onChange={setSecret}
          passwordLabel={t('login.password')}
          showProblems={submitted}
          value={secret}
        />
        <div>
          <Button isPending={create.isPending} type="submit" variant="primary">
            {create.isPending ? t('login.admin.submitting') : t('login.admin.submit')}
          </Button>
        </div>
        {/* A 403 is said where it belongs: on the code, or by the sign-in step. */}
        {create.isError && !(create.error instanceof HostError && create.error.status === 403) ? (
          <Failure>{signInFailure(t, create.error, 'login.setupClosed')}</Failure>
        ) : null}
      </form>
    </Panel>
  )
}
