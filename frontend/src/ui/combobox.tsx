import type { Key, Ref } from 'react'
import {
  ComboBox as AriaComboBox,
  Input,
  Label,
  ListBox,
  ListBoxItem,
  Popover,
  Text,
} from 'react-aria-components'

export type ComboBoxOption<TValue extends string> = {
  /** Doubles as the React Aria collection key and the value handed back. */
  id: TValue
  label: string
  /** Read after the label on the same option: what distinguishes it. */
  description?: string | undefined
}

export type ComboBoxProps<TValue extends string> = {
  /** The control's visible, and therefore accessible, name. */
  label: string
  /** Hides the label visually while leaving it in the accessibility tree. */
  labelHidden?: boolean | undefined
  /** Read after the label: how the control is meant to be used. */
  description?: string | undefined
  /** Keeps the description for assistive technology only. */
  descriptionHidden?: boolean | undefined
  /**
   * The text input itself, for a caller that focuses it from elsewhere — a
   * keyboard shortcut has to be able to reach the field it opens.
   */
  inputRef?: Ref<HTMLInputElement> | undefined
  /** Controlled, because the caller decides what a keystroke costs. */
  inputValue: string
  onInputChange: (value: string) => void
  onSelect: (id: TValue) => void
  options: readonly ComboBoxOption<TValue>[]
  placeholder?: string | undefined
  /**
   * What the current text found, in words. Announced politely rather than
   * only drawn, so the count reaches a reader who cannot see the list.
   */
  resultSummary?: string | undefined
  /** Shown in place of the list when the caller has nothing to offer. */
  emptyLabel: string
  isDisabled?: boolean | undefined
  /**
   * A key that reaches this field from anywhere, which the caller binds. It is
   * drawn at the field's end and announced through `aria-keyshortcuts`.
   */
  shortcut?: string | undefined
  className?: string | undefined
  'data-testid'?: string | undefined
}

const labelClass = 'text-label text-fg-secondary'
const inputClass = [
  'h-control w-full min-w-0 rounded-sm border border-border-strong bg-surface-raised px-2.5 shadow-raised',
  'text-body text-fg transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
  'placeholder:text-fg-muted data-hovered:border-border-control data-disabled:opacity-55',
  'data-focused:border-accent data-focused:ring-1 data-focused:ring-accent',
].join(' ')

const itemClass = [
  'grid cursor-default gap-0.5 rounded-sm px-2.5 py-1.5 text-body text-fg outline-hidden',
  'data-focused:bg-surface-selected data-focused:text-accent',
  'data-selected:font-semibold',
].join(' ')

/**
 * A text field whose suggestions are a listbox.
 *
 * React Aria owns everything that is hard to get right here: the input keeps
 * focus while the arrow keys walk the list, the active option is described to
 * the input through `aria-activedescendant` rather than by moving focus,
 * Escape dismisses and returns, and the popover is positioned and dismissed on
 * outside press. This wrapper owns only the token vocabulary and the shape of
 * an option, so no feature file reaches for `react-aria-components` (ADR-0031).
 *
 * The collection is the caller's to filter. A combobox over a remote read has
 * already been narrowed by the host, and filtering the answer a second time on
 * the client would hide rows the host deliberately returned.
 */
export function ComboBox<TValue extends string>({
  className,
  'data-testid': testId,
  description,
  descriptionHidden,
  emptyLabel,
  inputRef,
  inputValue,
  isDisabled,
  label,
  labelHidden,
  onInputChange,
  onSelect,
  options,
  placeholder,
  resultSummary,
  shortcut,
}: ComboBoxProps<TValue>) {
  return (
    <AriaComboBox
      // The caller has already filtered, so every option it passed is shown.
      allowsEmptyCollection
      className={['grid min-w-0 gap-1.5', className ?? ''].join(' ').trimEnd()}
      data-testid={testId}
      inputValue={inputValue}
      isDisabled={isDisabled ?? false}
      items={options}
      menuTrigger="input"
      onInputChange={onInputChange}
      // Selection is left uncontrolled deliberately. Pinning `selectedKey` to
      // null is the obvious way to say "choosing is an action, not a value",
      // but it also stalls React Aria's revert path, and Escape then dismisses
      // nothing — the caller owns the text, so a stale key is harmless while a
      // dead Escape is not.
      onSelectionChange={(key: Key | null) => {
        if (key !== null) onSelect(String(key) as TValue)
      }}
    >
      <Label className={labelHidden === true ? 'sr-only' : labelClass}>{label}</Label>
      <div className="relative min-w-0">
        <Input
          // Touch screens have no key to press, so the keycap and its room go.
          className={
            shortcut === undefined ? inputClass : `${inputClass} pe-8 pointer-coarse:pe-2.5`
          }
          {...(placeholder === undefined ? {} : { placeholder })}
          {...(inputRef === undefined ? {} : { ref: inputRef })}
          {...(shortcut === undefined ? {} : { 'aria-keyshortcuts': shortcut })}
        />
        {shortcut === undefined ? null : (
          <kbd
            aria-hidden="true"
            className="pointer-events-none absolute end-2 pointer-coarse:hidden top-1/2 -translate-y-1/2 rounded-sm border border-border px-1.5 font-mono text-label text-fg-muted"
          >
            {shortcut}
          </kbd>
        )}
      </div>
      {description === undefined ? null : (
        <Text
          className={descriptionHidden === true ? 'sr-only' : 'text-body-sm text-fg-muted'}
          slot="description"
        >
          {description}
        </Text>
      )}
      <Popover className="w-(--trigger-width) min-w-64 rounded-md border border-border bg-surface-overlay p-1 shadow-overlay">
        {/* Inside the popover, not beside the input: React Aria hides the rest
            of the document from assistive technology while the list is open,
            so a live region anywhere else is announced to nobody. */}
        {resultSummary === undefined ? null : (
          <span className="sr-only" role="status">
            {resultSummary}
          </span>
        )}
        <ListBox
          className="grid max-h-80 gap-0.5 overflow-y-auto outline-hidden"
          renderEmptyState={() => (
            <p className="px-2.5 py-1.5 text-body-sm text-fg-muted">{emptyLabel}</p>
          )}
        >
          {(option: ComboBoxOption<TValue>) => (
            <ListBoxItem className={itemClass} id={option.id} textValue={option.label}>
              <span className="truncate">{option.label}</span>
              {option.description === undefined ? null : (
                <span className="truncate text-body-sm text-fg-muted">{option.description}</span>
              )}
            </ListBoxItem>
          )}
        </ListBox>
      </Popover>
    </AriaComboBox>
  )
}
