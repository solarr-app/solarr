import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'

import { useTranslate } from '../i18n/i18n-context'
import { Button } from './button'
import { Icon } from './icon'

/** How long a passing toast stays, unless it is being hovered or read. */
export const TOAST_MS = 5000

export type ToastCardProps = {
  /** What happened: a sentence, or a receipt with a line per thing that failed. */
  message: ReactNode
  /** A second line under the message, such as a failure's reason. */
  detail?: string | undefined
  /** A link beside the message: where the thing it reports can be seen. */
  action?: ReactNode
  /** Stays until dismissed: a notice that needs a person. */
  persistent?: boolean | undefined
  tone?: 'neutral' | 'critical' | undefined
  /** Announced at once: the answer to a control just pressed is a refusal. */
  isAlert?: boolean | undefined
  /** Names Dismiss where several toasts can be up at once. */
  dismissLabel?: string | undefined
  onDismiss: () => void
}

/**
 * One toast. Polite unless `isAlert`: its message is a `status` region, so it is
 * announced without moving focus. A passing toast leaves after five seconds, paused
 * while it is hovered or holds focus; a persistent one waits for Dismiss.
 * Nothing moves, so there is nothing to reduce for reduced motion.
 */
export function ToastCard({
  action,
  detail,
  dismissLabel,
  isAlert = false,
  message,
  onDismiss,
  persistent = false,
  tone = 'neutral',
}: Readonly<ToastCardProps>) {
  const t = useTranslate()
  const [hovered, setHovered] = useState(false)
  const [focused, setFocused] = useState(false)
  // Where focus came in from, which Dismiss hands it back to.
  const cameFrom = useRef<Element | null>(null)
  // The latest callback without restarting the clock: a page that polls redraws
  // more often than a toast lasts.
  const dismiss = useRef(onDismiss)
  useEffect(() => {
    dismiss.current = onDismiss
  }, [onDismiss])
  useEffect(() => {
    if (persistent || hovered || focused) return
    const timer = setTimeout(() => dismiss.current(), TOAST_MS)
    return () => clearTimeout(timer)
  }, [persistent, hovered, focused])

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
      onFocus={(event) => {
        setFocused(true)
        if (event.relatedTarget !== null && !event.currentTarget.contains(event.relatedTarget))
          cameFrom.current = event.relatedTarget
      }}
      onBlur={() => setFocused(false)}
    >
      <div className="grid min-w-0 flex-1 gap-1">
        <div
          className="max-h-[40dvh] overflow-y-auto text-body break-words"
          role={isAlert ? 'alert' : 'status'}
        >
          {message}
          {detail === undefined ? null : (
            <span className="block text-body-sm text-fg-muted">{detail}</span>
          )}
        </div>
        {action}
      </div>
      <Button
        aria-label={dismissLabel ?? t('action.dismiss')}
        onPress={() => {
          const back = cameFrom.current
          onDismiss()
          if (back instanceof HTMLElement && back.isConnected) back.focus({ preventScroll: true })
        }}
        variant="ghost"
      >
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
  // Above a page's own controls at the foot of the screen, where it has any.
  host.className =
    'fixed inset-x-4 bottom-[calc(1rem+var(--page-dock-h,0px))] z-30 grid gap-2 sm:left-auto sm:w-full sm:max-w-sm'
  document.body.append(host)
  return host
}

/**
 * Toasts at the foot of the viewport. Every stack draws into one shared host,
 * so a save receipt and activity notices stack in arrival order instead of
 * covering each other. Under a dialog's scrim (z-40): an open dialog makes the
 * host inert, so a toast over its buttons could be neither read past nor closed.
 */
export function ToastStack({ children }: Readonly<{ children: ReactNode }>) {
  if (typeof document === 'undefined') return null
  return createPortal(children, toastHost())
}

/** A non-blocking success receipt. A write's errors are `WriteState`'s to place. */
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
