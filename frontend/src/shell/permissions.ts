import { useQuery } from '@tanstack/react-query'

import { hostMessage, isPermissionRefusal } from '../api/host-error'
import { sessionQuery, type Permission } from '../api/queries'
import { useTranslate } from '../i18n/i18n-context'

/**
 * Whether the signed-in reader's role grants one permission (ADR-0054).
 *
 * Pages ask for a permission, never a role name, so a role added later needs
 * no page changes. Until the session is known the answer is no: the root gate
 * reads the session before any page renders, so that is only ever a moment,
 * and offering a control the host is about to refuse would be the worse error.
 * The host stays the authority; hiding a control is a courtesy, not a guard.
 */
export function usePermission(permission: Permission): boolean {
  const session = useQuery(sessionQuery())
  return session.data?.permissions.includes(permission) ?? false
}

/**
 * The words for a failed request, with a role refusal said as one.
 *
 * A host refusing a permission answers "this requires the library.manage
 * permission", which is accurate and no use to a person: what they need to know
 * is that their role cannot do this and that someone else can.
 */
export function useFailureMessage(): (error: unknown, fallback: string) => string {
  const t = useTranslate()
  return (error, fallback) =>
    isPermissionRefusal(error) ? t('access.refused') : hostMessage(error, fallback)
}
