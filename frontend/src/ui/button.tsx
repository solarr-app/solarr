import { useState, type Ref } from 'react'
import { Button as AriaButton, type ButtonProps as AriaButtonProps } from 'react-aria-components'

import { Icon } from './icon'

/** `critical` is a destructive confirmation's button: the act that forgets or removes. */
export type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'critical'

export type ButtonProps = Omit<AriaButtonProps, 'className' | 'ref'> & {
  /** Persisted selection, distinct from the transient pointer press. */
  isSelected?: boolean | undefined
  className?: string | undefined
  variant?: ButtonVariant | undefined
  /**
   * `icon` is a square 36px target holding only an icon; it needs an
   * `aria-label`. A caller cannot get there with `className`: classes are not
   * merged, so an override like `px-0` loses to the base padding and the
   * icon is squeezed to a sliver.
   */
  shape?: 'text' | 'icon' | undefined
  // Restated so an optional ref may be `undefined` under
  // `exactOptionalPropertyTypes`: a caller that manages focus — the confirm
  // pattern does — needs the element, and a caller that does not passes nothing.
  ref?: Ref<HTMLButtonElement> | undefined
}

const base = [
  'inline-flex min-h-control cursor-pointer items-center justify-center gap-1.5 rounded-sm border',
  'baseline-strut [--strut-gap:--spacing(1.5)]',
  // Labels wrap between words, never inside one: next to a long release name
  // in a table, a label that may break anywhere is squeezed to "Gra / b".
  'text-body font-medium whitespace-normal break-normal transition-colors ease-standard',
  'duration-[var(--solarr-duration-fast)]',
  'data-disabled:cursor-not-allowed data-disabled:opacity-55',
].join(' ')

// A pending write keeps the button focusable (React Aria refuses presses),
// so the person who pressed it does not lose their place.
const pendingLook = 'data-pending:cursor-progress data-pending:opacity-75'
// A held button (below) is pending to React Aria but reads as disabled.
const heldLook = 'cursor-not-allowed opacity-55'

// `min-h-control` sets the height; the vertical padding only spaces a wrapped
// label. A one-line label plus padding and border must fit the compact control
// height, or a button stands taller than the input it sits beside.
const shapes = { icon: 'size-9 shrink-0', text: 'px-3 py-0.5' } as const

const variants: Record<ButtonVariant, string> = {
  // No hover token of its own: the critical fill only dims, so it never reads
  // as a different tone while pointed at.
  critical:
    'border-status-critical bg-status-critical text-fg-on-accent shadow-raised data-hovered:opacity-90 data-pressed:opacity-80',
  ghost: 'border-transparent text-fg-secondary data-hovered:bg-surface-sunken data-hovered:text-fg',
  primary:
    'border-accent bg-accent text-fg-on-accent shadow-raised data-hovered:border-accent-hover data-hovered:bg-accent-hover data-pressed:bg-accent-pressed',
  secondary:
    'border-border-strong bg-surface-raised text-fg shadow-raised data-hovered:bg-surface-sunken data-pressed:bg-surface-sunken',
}

/**
 * The one button in the application. React Aria owns press, hover and focus
 * behaviour on every pointer type; this wrapper owns the token vocabulary so no
 * feature page reaches for a raw colour.
 */
export function Button({
  children,
  className,
  isSelected,
  shape = 'text',
  variant = 'secondary',
  ...props
}: ButtonProps) {
  const [focused, setFocused] = useState(false)
  // A button that turns disabled while it holds focus — Save once nothing is
  // left to save, Search once its search runs — would drop focus to the page. It is held
  // instead: React Aria's pending path keeps it focusable
  // (`aria-disabled`) and drops every handler, a trigger's from context
  // included (a DialogTrigger's press), with no hover or press state and no
  // form submit. Once focus leaves it, it is really disabled.
  const held = (props.isDisabled ?? false) && focused
  const pending = props.isPending ?? false
  return (
    <AriaButton
      {...props}
      {...(held ? { 'data-held': '', isDisabled: false, isPending: true } : {})}
      {...(isSelected === undefined ? {} : { 'aria-pressed': isSelected })}
      onBlur={(event) => {
        props.onBlur?.(event)
        // The window losing focus (another app, a tab switch) blurs the
        // button too, towards nothing; focus comes back to it on return, so
        // the hold stays.
        if (event.relatedTarget === null && !document.hasFocus()) return
        setFocused(false)
      }}
      onFocus={(event) => {
        props.onFocus?.(event)
        setFocused(true)
      }}
      className={[
        base,
        held && !pending ? heldLook : pendingLook,
        shapes[shape],
        isSelected
          ? 'border-accent bg-accent-surface text-accent data-hovered:bg-accent-surface'
          : variants[variant],
        className ?? '',
      ]
        .join(' ')
        .trimEnd()}
    >
      {(values) => (
        <>
          {isSelected ? <Icon className="size-4 shrink-0" name="check" /> : null}
          {typeof children === 'function' ? children(values) : children}
        </>
      )}
    </AriaButton>
  )
}
