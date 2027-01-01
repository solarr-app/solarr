import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { useRemoveRequest } from '../../api/mutations'
import type { OwnRequest } from '../../api/reads'
import { notifyRequestRemoved } from '../../api/request-jobs'
import { useTranslate } from '../../i18n/i18n-context'
import { usePermission } from '../../shell/permissions'
import { ConfirmAction, Icon, MenuButton, type ButtonVariant } from '../../ui'
import { loadFailure } from './request-status'

export type RemoveRequestActionProps = {
  /** The request row to remove. */
  request: Pick<OwnRequest, 'id' | 'partLabel' | 'title'>
  /** Who made the request, when shown on the admin's All Requests list. */
  person?: string | undefined
  /** Direct button trigger (default) or vertical overflow menu (`⋮`) for narrow rows. */
  asMenu?: boolean | undefined
  /** Compact icon trigger for dense rows, or labeled button on title pages. */
  shape?: 'icon' | 'text' | undefined
  variant?: ButtonVariant | undefined
  /** Called after the request is removed. */
  onRemoved?: (() => void) | undefined
  /** Called with a readable error message if removal fails. */
  onError?: ((message: string) => void) | undefined
}

/**
 * Critical confirmation action for removing one recorded request.
 *
 * Removal is record-only: library monitoring, downloads and weekly limits stay
 * unchanged, and the confirmation states that plainly before proceeding.
 */
export function RemoveRequestAction({
  asMenu = false,
  onError,
  onRemoved,
  person,
  request,
  shape = 'text',
  variant = 'ghost',
}: Readonly<RemoveRequestActionProps>) {
  const t = useTranslate()
  const isRequester = usePermission('requests.own')
  const canManageLibrary = usePermission('library.manage')
  const canViewRequests = usePermission('requests.view')
  const canRemove = isRequester || canManageLibrary || canViewRequests
  const queryClient = useQueryClient()
  const remove = useRemoveRequest()
  const [menuConfirmOpen, setMenuConfirmOpen] = useState(false)

  if (!canRemove) return null

  const subject =
    request.partLabel === null ? request.title : `${request.title} (${request.partLabel})`
  const question =
    person === undefined
      ? t('requests.remove.question.own', { subject })
      : t('requests.remove.question.other', { person, subject })
  const triggerLabel =
    person === undefined
      ? t('requests.remove.trigger.own', { subject })
      : t('requests.remove.trigger.other', { person, subject })
  const detail =
    person === undefined ? t('requests.remove.detail.own') : t('requests.remove.detail.other')

  const confirm = () => {
    remove.mutate(request.id, {
      onError: (error) => {
        onError?.(loadFailure(t, error) ?? error.message)
      },
      onSuccess: () => {
        notifyRequestRemoved(queryClient, {
          partLabel: request.partLabel,
          title: request.title,
        })
        onRemoved?.()
      },
    })
  }

  if (asMenu) {
    return (
      <>
        <MenuButton
          actions={[
            {
              icon: 'remove',
              id: 'remove',
              isDisabled: remove.isPending,
              label: t('requests.remove.confirm'),
              onAction: () => setMenuConfirmOpen(true),
              tone: 'critical',
            },
          ]}
          label={t('requests.list.actions', { subject })}
          trigger={<Icon className="size-5" filled name="more" />}
        />
        <ConfirmAction
          confirmLabel={t('requests.remove.confirm')}
          isOpen={menuConfirmOpen}
          isPending={remove.isPending}
          onConfirm={confirm}
          onOpenChange={setMenuConfirmOpen}
          question={question}
          tone="critical"
        >
          <p className="text-body text-fg-secondary">{detail}</p>
        </ConfirmAction>
      </>
    )
  }

  return (
    <ConfirmAction
      confirmLabel={t('requests.remove.confirm')}
      isPending={remove.isPending}
      label={
        shape === 'icon' ? (
          <Icon className="size-4" name="remove" />
        ) : (
          <>
            <Icon className="size-4" name="remove" />
            <span>{t('requests.remove.label')}</span>
          </>
        )
      }
      onConfirm={confirm}
      question={question}
      shape={shape}
      tone="critical"
      triggerLabel={triggerLabel}
      variant={variant}
    >
      <p className="text-body text-fg-secondary">{detail}</p>
    </ConfirmAction>
  )
}
