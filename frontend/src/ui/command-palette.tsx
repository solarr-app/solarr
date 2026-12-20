import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { Dialog, Modal, ModalOverlay } from 'react-aria-components'

import { useTranslate } from '../i18n/i18n-context'
import { Icon } from './icon'
import { IndeterminateBar } from './states'

export type CommandItem = {
  id: string
  label: string
  description?: string | undefined
  leading?: ReactNode
  trailing?: ReactNode
  onSelect: () => void
}

export type CommandGroup = {
  id: string
  label: string
  items: readonly CommandItem[]
  status?: string | undefined
}

export type CommandPaletteProps = {
  isOpen: boolean
  onOpenChange: (open: boolean) => void
  label: string
  placeholder: string
  description?: string | undefined
  inputValue: string
  onInputChange: (value: string) => void
  groups: readonly CommandGroup[]
  resultSummary?: string | undefined
  emptyLabel: string
  errorMessage?: string | undefined
  pendingNotice?: string | undefined
  footer?: ReactNode
  isLoading?: boolean | undefined
  'data-testid'?: string | undefined
}

type FlatCommandEntry = {
  item: CommandItem
  domId: string
}

const overlayClass = [
  'fixed inset-0 z-50 flex items-start justify-center bg-scrim p-3 pt-[min(12vh,6rem)] backdrop-blur-[2px]',
  'transition-opacity ease-standard duration-[var(--solarr-duration-fast)]',
  'data-entering:opacity-0 data-exiting:opacity-0',
].join(' ')

/**
 * A keyboard-first command palette modal backed by React Aria focus trapping
 * and dismissal. Feature and shell code pass grouped items and never import
 * `react-aria-components` directly (ADR-0031).
 */
export function CommandPalette({
  'data-testid': testId,
  description,
  emptyLabel,
  errorMessage,
  footer,
  groups,
  inputValue,
  isLoading = false,
  isOpen,
  label,
  onInputChange,
  onOpenChange,
  pendingNotice,
  placeholder,
  resultSummary,
}: CommandPaletteProps) {
  const t = useTranslate()
  const baseId = useId()
  const listboxId = `${baseId}-listbox`
  const descId = `${baseId}-description`
  const inputRef = useRef<HTMLInputElement>(null)
  const optionRefs = useRef<Map<string, HTMLDivElement>>(new Map())
  const [activeId, setActiveId] = useState<string | null>(null)

  const visibleGroups = groups.filter((group) => group.items.length > 0)
  const flat: FlatCommandEntry[] = []
  let optionSeq = 0
  for (const group of visibleGroups) {
    for (const item of group.items) {
      flat.push({ domId: `${baseId}-option-${optionSeq++}`, item })
    }
  }

  const matchedIndex =
    activeId === null ? -1 : flat.findIndex((entry) => entry.item.id === activeId)
  const activeIndex = matchedIndex >= 0 ? matchedIndex : flat.length > 0 ? 0 : -1
  const activeEntry = activeIndex >= 0 ? flat[activeIndex] : undefined

  useEffect(() => {
    if (isOpen) {
      inputRef.current?.focus()
    }
  }, [isOpen])

  useEffect(() => {
    if (!isOpen || activeEntry === undefined) return
    const element = optionRefs.current.get(activeEntry.item.id)
    if (typeof element?.scrollIntoView === 'function') {
      element.scrollIntoView({ block: 'nearest' })
    }
  }, [activeEntry, isOpen])

  const moveActive = (nextIndex: number) => {
    if (flat.length === 0) return
    const wrapped = ((nextIndex % flat.length) + flat.length) % flat.length
    const next = flat[wrapped]
    if (next !== undefined) setActiveId(next.item.id)
  }

  return (
    <ModalOverlay
      className={overlayClass}
      isDismissable
      isOpen={isOpen}
      onOpenChange={onOpenChange}
    >
      <Modal className="w-full max-w-xl overflow-hidden rounded-lg border border-border-strong bg-surface-overlay shadow-overlay outline-hidden">
        <Dialog
          aria-label={label}
          className="grid max-h-[min(34rem,78dvh)] grid-rows-[auto_minmax(0,1fr)_auto] outline-hidden"
          data-testid={testId}
        >
          <div className="relative flex items-center gap-2.5 border-b border-border/75 px-3.5 py-3">
            <Icon className="size-5 shrink-0 text-fg-muted" name="search" />
            <input
              aria-activedescendant={activeEntry?.domId}
              aria-autocomplete="list"
              aria-controls={flat.length > 0 ? listboxId : undefined}
              aria-describedby={description === undefined ? undefined : descId}
              aria-expanded={flat.length > 0}
              aria-label={label}
              autoFocus
              className="min-w-0 flex-1 bg-transparent text-body text-fg outline-hidden placeholder:text-fg-muted"
              onChange={(event) => {
                setActiveId(null)
                onInputChange(event.target.value)
              }}
              onKeyDown={(event) => {
                if (event.nativeEvent.isComposing) return
                switch (event.key) {
                  case 'ArrowDown':
                    event.preventDefault()
                    moveActive(activeIndex + 1)
                    break
                  case 'ArrowUp':
                    event.preventDefault()
                    moveActive(activeIndex - 1)
                    break
                  case 'Home':
                    if (flat.length > 0) {
                      event.preventDefault()
                      moveActive(0)
                    }
                    break
                  case 'End':
                    if (flat.length > 0) {
                      event.preventDefault()
                      moveActive(flat.length - 1)
                    }
                    break
                  case 'Enter':
                    if (activeEntry !== undefined) {
                      event.preventDefault()
                      activeEntry.item.onSelect()
                    }
                    break
                }
              }}
              placeholder={placeholder}
              ref={inputRef}
              role="combobox"
              type="text"
              value={inputValue}
            />
            {description === undefined ? null : (
              <span className="sr-only" id={descId}>
                {description}
              </span>
            )}
            <button
              aria-label={t('action.dismiss')}
              className="shrink-0 cursor-pointer rounded-xs border border-border bg-surface-sunken px-1.5 py-0.5 font-mono text-label text-fg-muted transition-colors ease-standard duration-[var(--solarr-duration-fast)] hover:border-border-control hover:text-fg"
              onClick={() => onOpenChange(false)}
              type="button"
            >
              Esc
            </button>
            {isLoading ? <IndeterminateBar className="absolute inset-x-0 bottom-0" /> : null}
          </div>

          {/* Live status stays inside Dialog so React Aria's outside hiding keeps it audible. */}
          {resultSummary === undefined ? null : (
            <div aria-live="polite" className="sr-only" role="status">
              {resultSummary}
            </div>
          )}

          <div className="min-h-0 overflow-y-auto overscroll-contain p-1.5">
            {errorMessage === undefined ? null : (
              <p className="px-2.5 py-2 text-body-sm text-status-critical">{errorMessage}</p>
            )}
            {flat.length > 0 ? (
              <div aria-label={label} className="grid gap-1" id={listboxId} role="listbox">
                {visibleGroups.map((group) => {
                  const groupLabelId = `${baseId}-group-${group.id}`
                  return (
                    <div
                      aria-labelledby={groupLabelId}
                      className="grid gap-0.5 py-1"
                      key={group.id}
                      role="group"
                    >
                      <div
                        className="px-2.5 py-1 text-label font-medium text-fg-muted"
                        id={groupLabelId}
                        role="presentation"
                      >
                        {group.label}
                      </div>
                      {group.items.map((item) => {
                        const entry = flat.find((one) => one.item.id === item.id)
                        const domId = entry?.domId ?? ''
                        const isActive = activeEntry?.item.id === item.id
                        return (
                          <div
                            aria-selected={isActive}
                            className={[
                              'flex min-w-0 cursor-pointer items-center gap-3 rounded-md px-2.5 py-2 text-start transition-colors ease-standard duration-[var(--solarr-duration-fast)]',
                              isActive
                                ? 'bg-surface-selected text-accent ring-1 ring-inset ring-accent/25'
                                : 'text-fg hover:bg-surface-sunken',
                            ].join(' ')}
                            id={domId}
                            key={item.id}
                            onClick={() => item.onSelect()}
                            onMouseDown={(event) => event.preventDefault()}
                            onMouseMove={() => setActiveId(item.id)}
                            ref={(node) => {
                              if (node === null) optionRefs.current.delete(item.id)
                              else optionRefs.current.set(item.id, node)
                            }}
                            role="option"
                          >
                            {item.leading === undefined ? null : (
                              <span aria-hidden="true" className="shrink-0">
                                {item.leading}
                              </span>
                            )}
                            <span className="grid min-w-0 flex-1 gap-0.5">
                              <span className="truncate text-body font-medium text-fg">
                                {item.label}
                              </span>
                              {item.description === undefined ? null : (
                                <span className="truncate text-body-sm text-fg-muted">
                                  {item.description}
                                </span>
                              )}
                            </span>
                            {item.trailing === undefined ? null : (
                              <span className="shrink-0">{item.trailing}</span>
                            )}
                          </div>
                        )
                      })}
                    </div>
                  )
                })}
              </div>
            ) : errorMessage === undefined && pendingNotice === undefined ? (
              <p className="px-3 py-6 text-center text-body-sm text-fg-muted">{emptyLabel}</p>
            ) : null}
            {pendingNotice === undefined ? null : (
              <p className="px-2.5 py-1.5 text-body-sm text-fg-muted">{pendingNotice}</p>
            )}
          </div>

          {footer === undefined ? null : (
            <div className="border-t border-border/75 bg-surface-sunken/50 px-3.5 py-2 text-label text-fg-muted">
              {footer}
            </div>
          )}
        </Dialog>
      </Modal>
    </ModalOverlay>
  )
}
