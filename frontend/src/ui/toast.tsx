import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'

import { useTranslate } from '../i18n/i18n-context'
import { Button } from './button'
import { Icon } from './icon'

/** How long a passing toast stays, unless it is being hovered or read. */
export const TOAST_MS = 5000

export type ToastCardProps = {
  message: string
  /** A second line under the message, such as a failure's reason. */
  detail?: string | undefined
  /** A link beside the message: where the thing it reports can be seen. */
  action?: ReactNode
  /** Stays until dismissed: a notice that needs a person. */
  persistent?: boolean | undefined
  tone?: 'neutral' | 'critical' | undefined
  onDismiss: () => void
}

/**
 * One toast. Polite: its message is a `status` region, so it is announced
 * without moving focus. A passing toast leaves after five seconds, paused
 * while it is hovered or holds focus; a persistent one waits for Dismiss.
 * Nothing moves, so there is nothing to reduce for reduced motion.
 */
export function ToastCard({
  action,
  detail,
  message,
  onDismiss,
  persistent = false,
  tone = 'neutral',
}: Readonly<ToastCardProps>) {
  const t = useTranslate()
  const [hovered, setHovered] = useState(false)
  const [focused, setFocused] = useState(false)
  useEffect(() => {
    if (persistent || hovered || focused) return
    const timer = setTimeout(onDismiss, TOAST_MS)
    return () => clearTimeout(timer)
  }, [persistent, hovered, focused, onDismiss])

  return (
    <div
      className={[
        'flex items-center gap-3 rounded-sm border border-border-strong bg-surface-raised p-3 text-fg shadow-raised',
        tone === 'critical' ? 'border-s-4 border-s-status-critical' : '',
      ]
        .join(' ')
        .trimEnd()}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onFocus={() => setFocused(true)}
      onBlur={() => setFocused(false)}
    >
      <div className="grid min-w-0 flex-1 gap-1">
        <p className="text-body break-words" role="status">
          {message}
          {detail === undefined ? null : (
            <span className="block text-body-sm text-fg-muted">{detail}</span>
          )}
        </p>
        {action}
      </div>
      <Button aria-label={t('action.dismiss')} onPress={onDismiss} variant="ghost">
        <Icon name="close" />
      </Button>
    </div>
  )
}

export const TOAST_HOST_ID = 'solarr-toasts'

/** The one element every toast is drawn into, made on first use. */
function toastHost(): HTMLElement {
  const existing = document.getElementById(TOAST_HOST_ID)
  if (existing !== null) return existing
  const host = document.createElement('div')
  host.id = TOAST_HOST_ID
  host.className = 'fixed inset-x-4 bottom-4 z-50 grid gap-2 sm:left-auto sm:w-full sm:max-w-sm'
  document.body.append(host)
  return host
}

/**
 * Toasts at the foot of the viewport. Every stack draws into one shared host,
 * so a save receipt and activity notices stack in arrival order instead of
 * covering each other.
 */
export function ToastStack({ children }: Readonly<{ children: ReactNode }>) {
  if (typeof document === 'undefined') return null
  return createPortal(children, toastHost())
}

/** A non-blocking success receipt. Errors remain in the owning form. */
export function Toast({ message }: Readonly<{ message: string }>) {
  const [visible, setVisible] = useState(true)
  const dismiss = useCallback(() => setVisible(false), [])
  if (!visible) return null
  return (
    <ToastStack>
      <ToastCard message={message} onDismiss={dismiss} />
    </ToastStack>
  )
}
