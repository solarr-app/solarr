/**
 * Accounts and the signed-in session (ADR-0054): who may sign in, with which
 * role, and the writes a person makes to their own session.
 */

import {
  queryOptions,
  useMutation,
  type QueryClient,
  useQueryClient,
  type UseMutationResult,
} from '@tanstack/react-query'

import { hostBaseUrl } from './deployment'
import { HostError, installHostErrors } from './host-error'
import {
  changeOwnPassword,
  createUser,
  deleteSession,
  listUsers,
  removeUser,
  updateUser,
} from './generated/sdk.gen'
import { announceSignIn } from './session-sync'
import type { UserResponse } from './generated/types.gen'
import { sessionKey, signedOut, toSession, type Role, type Session } from './queries'

function calling() {
  installHostErrors()
  return {
    baseUrl: hostBaseUrl(),
    credentials: 'same-origin' as const,
    throwOnError: true as const,
  }
}

export type RequestAllowance = {
  kind: string
  allowed: boolean
  weeklyLimit: number | null
}

export type UserRow = {
  id: number
  username: string
  role: Role
  created: string
  requests: readonly RequestAllowance[] | null
}

function toUser(body: UserResponse): UserRow {
  return {
    created: body.created_at,
    id: body.id,
    requests:
      body.requests === null || body.requests === undefined
        ? null
        : body.requests.map((entry) => ({
            allowed: entry.allowed,
            kind: entry.kind,
            weeklyLimit: entry.weekly_limit,
          })),
    role: body.role,
    username: body.username,
  }
}

function toAllowanceBody(allowances: readonly RequestAllowance[]) {
  return allowances.map((entry) => ({
    allowed: entry.allowed,
    kind: entry.kind,
    weekly_limit: entry.weeklyLimit,
  }))
}

const usersKey = ['users'] as const

export const usersQuery = () =>
  queryOptions({
    queryKey: usersKey,
    queryFn: async (): Promise<readonly UserRow[]> => (await listUsers(calling())).data.map(toUser),
    staleTime: 0,
  })

/** `setupCode` is the one-time code from the host's log, for the first admin only. */
export type NewUser = {
  username: string
  password: string
  role: Role
  setupCode?: string
  requests?: readonly RequestAllowance[]
}

/** Add an account; by an administrator, or with the setup code for the first admin. */
export function useCreateUser(): UseMutationResult<UserRow, Error, NewUser> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ requests, setupCode, ...input }) =>
      toUser(
        (
          await createUser({
            ...calling(),
            body: {
              ...input,
              ...(setupCode === undefined ? {} : { setup_code: setupCode }),
              ...(requests === undefined ? {} : { requests: toAllowanceBody(requests) }),
            },
          })
        ).data,
      ),
    onSuccess: (_user, { setupCode }) => {
      void queryClient.invalidateQueries({ queryKey: usersKey })
      // The session says whether the menu offers Requests. The first admin's
      // page reads the session itself, once signed in.
      if (setupCode === undefined) void queryClient.invalidateQueries({ queryKey: sessionKey })
    },
    retry: false,
  })
}

export type UserChange = {
  id: number
  role?: Role
  password?: string
  requests?: readonly RequestAllowance[]
  isSelf?: boolean
}

/** Change one account's role, password or request allowances; its other sessions end. */
export function useUpdateUser(): UseMutationResult<UserRow, Error, UserChange> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ id, password, requests, role }) =>
      toUser(
        (
          await updateUser({
            ...calling(),
            body: {
              ...(password === undefined ? {} : { password }),
              ...(requests === undefined ? {} : { requests: toAllowanceBody(requests) }),
              ...(role === undefined ? {} : { role }),
            },
            path: { user_id: id },
          })
        ).data,
      ),
    onSuccess: (_user, { isSelf, role }) => {
      // Demoting oneself changes what this page may offer.
      void queryClient.invalidateQueries({ queryKey: sessionKey })
      // Becoming a requester ends every session, one's own included: as on
      // removing oneself, the list would only earn a 401.
      if (isSelf === true && role === 'requester') announceSignIn()
      else void queryClient.invalidateQueries({ queryKey: usersKey })
    },
    retry: false,
  })
}

export type UserRemoval = { id: number; isSelf: boolean }

export function useRemoveUser(): UseMutationResult<number, Error, UserRemoval> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ id }) => {
      await removeUser({ ...calling(), path: { user_id: id } })
      return id
    },
    onSuccess: (_id, { isSelf }) => {
      // Removing one's own account ends this session with it. Reading the list
      // again would only earn a 401 to flash on screen; the session read is
      // what signs this browser out. Any removal can change what the session
      // says about requests.
      void queryClient.invalidateQueries({ queryKey: sessionKey })
      if (isSelf) announceSignIn()
      else void queryClient.invalidateQueries({ queryKey: usersKey })
    },
    retry: false,
  })
}

/**
 * Drop everything read under a session but the session itself.
 *
 * Used whenever the reader at this browser changes or stops being one: the
 * next person signs in to their own view, not to a cache of the last one's.
 */
export function forgetReads(queryClient: QueryClient): void {
  queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== sessionKey[0] })
}

export type PasswordChange = { currentPassword: string; newPassword: string }

/** Change the signed-in account's own password; this session stays signed in. */
export function useChangePassword(): UseMutationResult<Session, Error, PasswordChange> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ currentPassword, newPassword }) =>
      toSession(
        (
          await changeOwnPassword({
            ...calling(),
            body: { current_password: currentPassword, new_password: newPassword },
          })
        ).data,
      ),
    onSuccess: (session) => queryClient.setQueryData(sessionKey, session),
    retry: false,
  })
}

/**
 * End this session.
 *
 * Everything read under it is dropped as well: the next person at this browser
 * signs in to their own view, not to a cache of the last one's.
 */
export function useSignOut(): UseMutationResult<Session, Error, void> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async () => {
      try {
        return toSession((await deleteSession(calling())).data)
      } catch (error) {
        // A session the host already ended (revoked, expired) is signed out:
        // that is what was asked for, so it is not a failure to report.
        if (error instanceof HostError && error.status === 401) return signedOut
        throw error
      }
    },
    onSuccess: (session) => {
      forgetReads(queryClient)
      queryClient.setQueryData(sessionKey, session)
      announceSignIn()
    },
    retry: false,
  })
}
