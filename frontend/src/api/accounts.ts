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

export type UserRow = {
  id: number
  username: string
  role: Role
  created: string
}

function toUser(body: UserResponse): UserRow {
  return { created: body.created_at, id: body.id, role: body.role, username: body.username }
}

const usersKey = ['users'] as const

export const usersQuery = () =>
  queryOptions({
    queryKey: usersKey,
    queryFn: async (): Promise<readonly UserRow[]> => (await listUsers(calling())).data.map(toUser),
    staleTime: 0,
  })

/** `setupCode` is the one-time code from the host's log, for the first admin only. */
export type NewUser = { username: string; password: string; role: Role; setupCode?: string }

/** Add an account; by an administrator, or with the setup code for the first admin. */
export function useCreateUser(): UseMutationResult<UserRow, Error, NewUser> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ setupCode, ...input }) =>
      toUser(
        (
          await createUser({
            ...calling(),
            body: setupCode === undefined ? input : { ...input, setup_code: setupCode },
          })
        ).data,
      ),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: usersKey }),
    retry: false,
  })
}

export type UserChange = { id: number; role?: Role; password?: string }

/** Change one account's role or set its password; its other sessions end. */
export function useUpdateUser(): UseMutationResult<UserRow, Error, UserChange> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ id, ...change }) =>
      toUser((await updateUser({ ...calling(), body: change, path: { user_id: id } })).data),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: usersKey })
      // Demoting oneself changes what this page may offer.
      void queryClient.invalidateQueries({ queryKey: sessionKey })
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
      // what signs this browser out.
      if (isSelf) {
        void queryClient.invalidateQueries({ queryKey: sessionKey })
        announceSignIn()
      } else void queryClient.invalidateQueries({ queryKey: usersKey })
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
