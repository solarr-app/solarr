import { useCallback, useRef, type ReactNode } from 'react'
import {
  Button as AriaButton,
  Dialog,
  DialogTrigger,
  Heading,
  Popover,
} from 'react-aria-components'

import { Tooltip } from './tooltip'

export type PopoverButtonProps = {
  /** The trigger's accessible name; it must contain any visible trigger text. */
  label: string
  /** What the trigger shows. */
  trigger: ReactNode
  /** The panel's heading, which also names it. */
  title: string
  /** Shown on hover and focus for a trigger that shows only an icon. */
  tooltip?: string | undefined
  /** The panel; given `close` so a link inside can put the panel away. */
  children: (close: () => void) => ReactNode
  onOpenChange?: ((open: boolean) => void) | undefined
}

const triggerClass = [
  'relative inline-flex min-h-control min-w-9 items-center justify-center gap-1.5 rounded-sm border border-transparent px-2',
  'text-body font-medium text-fg-secondary outline-hidden',
  'transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
  'data-hovered:bg-surface-sunken data-hovered:text-fg data-pressed:bg-surface-sunken',
  'data-focus-visible:outline-2 data-focus-visible:outline-offset-2 data-focus-visible:outline-accent',
].join(' ')

/**
 * A button that opens a small non-modal panel of links and facts.
 *
 * React Aria owns the dialog: Enter or Space opens it, Tab walks its links,
 * Escape and an outside press close it and return focus to the trigger. The
 * panel never grows past the viewport, so it works at phone width.
 */
export function PopoverButton({
  children,
  label,
  onOpenChange,
  title,
  tooltip,
  trigger,
}: PopoverButtonProps) {
  const triggerRef = useRef<HTMLButtonElement>(null)
  // Focus leaving for the trigger is not leaving: closing on that blur and
  // then toggling on the press would reopen the panel at once. The trigger's
  // own press closes it instead.
  const closesOn = useCallback(
    (element: Element) => !(triggerRef.current?.contains(element) ?? false),
    [],
  )
  const button = (
    <AriaButton aria-label={label} className={triggerClass} ref={triggerRef}>
      {trigger}
    </AriaButton>
  )
  return (
    <DialogTrigger {...(onOpenChange === undefined ? {} : { onOpenChange })}>
      {tooltip === undefined ? button : <Tooltip label={tooltip}>{button}</Tooltip>}
      {/* Non-modal: the page stays scrollable and readable while it is open;
          Escape and moving focus away still close it. */}
      <Popover
        isNonModal
        shouldCloseOnInteractOutside={closesOn}
        className="max-h-[min(32rem,calc(100dvh-5rem))] w-[min(24rem,calc(100vw-1.5rem))] overflow-y-auto rounded-md border border-border bg-surface-overlay shadow-overlay"
        placement="bottom end"
        // Override React Aria's inline zIndex: 100000 so ModalDialog (z-40) stacks above popovers.
        style={{ zIndex: 30 }}
      >
        <Dialog className="grid gap-3 p-3 outline-hidden">
          {({ close }) => (
            <>
              <Heading className="text-title text-fg" slot="title">
                {title}
              </Heading>
              {children(close)}
            </>
          )}
        </Dialog>
      </Popover>
    </DialogTrigger>
  )
}
