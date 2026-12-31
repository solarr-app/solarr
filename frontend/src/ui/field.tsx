import type { ReactNode } from 'react'
import {
  FieldError,
  Input,
  Label,
  Text,
  TextField as AriaTextField,
  type TextFieldProps as AriaTextFieldProps,
} from 'react-aria-components'

import { Icon } from './icon'

export type TextFieldProps = Omit<AriaTextFieldProps, 'className'> & {
  label: ReactNode
  /**
   * Keep the label for assistive technology only, for a lone search field whose
   * magnifier and placeholder already say what it does.
   */
  labelHidden?: boolean
  action?: ReactNode
  description?: ReactNode
  errorMessage?: ReactNode
  /** Shown in an empty input: an example of the value, never the instruction. */
  placeholder?: string | undefined
  /**
   * `search` draws a magnifier inside the input and joins the action to its
   * trailing edge, so the two read — and line up — as one control.
   */
  variant?: 'default' | 'search'
  /** Shown inside a non-empty `search` input to clear it in one press. */
  onClear?: (() => void) | undefined
  clearLabel?: string | undefined
  className?: string
}

const labelClass = 'text-label text-fg-secondary'
const inputClass = [
  'h-control w-full rounded-sm border border-border-strong bg-surface px-3 shadow-raised',
  'text-body text-fg transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
  'placeholder:text-fg-muted data-hovered:border-border-control data-disabled:opacity-55',
  'data-focused:border-accent data-focused:ring-2 data-focused:ring-accent/25 data-focused:outline-hidden',
  'data-invalid:border-status-critical',
].join(' ')

/**
 * Label, description and error are wired to the input by React Aria, so the
 * accessible name and `aria-describedby` cannot drift apart in feature code.
 */
export function TextField({
  action,
  className,
  clearLabel,
  description,
  errorMessage,
  label,
  labelHidden = false,
  onClear,
  placeholder,
  variant = 'default',
  ...props
}: TextFieldProps) {
  const search = variant === 'search'
  const showClear =
    search && onClear !== undefined && typeof props.value === 'string' && props.value.length > 0
  return (
    <AriaTextField
      {...props}
      className={['grid content-start gap-1.5', className ?? ''].join(' ').trimEnd()}
    >
      <Label className={labelHidden ? 'sr-only' : labelClass}>{label}</Label>
      {action === undefined && !search ? (
        <Input className={inputClass} {...(placeholder === undefined ? {} : { placeholder })} />
      ) : (
        <div className={['flex min-w-0', search ? 'items-stretch' : 'items-start gap-2'].join(' ')}>
          <div className="relative flex min-w-0 flex-1 focus-within:z-10">
            {search ? (
              <Icon
                className="pointer-events-none absolute start-2.5 top-1/2 size-4 -translate-y-1/2 text-fg-muted"
                name="search"
              />
            ) : null}
            <Input
              {...(placeholder === undefined ? {} : { placeholder })}
              className={[
                inputClass,
                'min-w-0 flex-1',
                search ? 'ps-8' : '',
                showClear ? 'pe-8 [&::-webkit-search-cancel-button]:hidden' : '',
                search && action !== undefined ? 'rounded-e-none' : '',
              ].join(' ')}
            />
            {showClear ? (
              <button
                aria-label={clearLabel ?? 'Clear'}
                className="absolute end-1 top-1/2 flex size-7 -translate-y-1/2 cursor-pointer items-center justify-center rounded-xs text-fg-muted transition-colors ease-standard duration-[var(--solarr-duration-fast)] hover:bg-surface-sunken hover:text-fg focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-accent"
                onClick={onClear}
                type="button"
              >
                <Icon className="size-3.5" name="close" />
              </button>
            ) : null}
          </div>
          {action === undefined ? null : search ? (
            // The joined edge: the action loses its leading corners and
            // overlaps the input's border by one pixel so there is one line.
            <div className="flex shrink-0 [&>*]:-ms-px [&>*]:rounded-s-none">{action}</div>
          ) : (
            action
          )}
        </div>
      )}
      {description === undefined ? null : (
        <Text className="text-body-sm text-fg-muted" slot="description">
          {description}
        </Text>
      )}
      {errorMessage === undefined ? null : (
        <FieldError className="text-body-sm text-status-critical">{errorMessage}</FieldError>
      )}
    </AriaTextField>
  )
}
