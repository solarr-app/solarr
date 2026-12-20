import { useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react'

import { useTranslate } from '../i18n/i18n-context'

export type LongTextProps = {
  /** Host text, quoted as sent; it may be a paragraph or a pasted URL. */
  text: string
  /** What opens the rest; a host message says so, other prose says its own. */
  more?: string
  /** What folds it back; defaults to "Show less". */
  less?: string
  className?: string
}

/**
 * Fallback threshold for environments without layout (e.g. jsdom), where
 * scrollHeight and clientHeight are both 0.
 */
const clampAt = 140

function isClamped(element: HTMLElement, textLength: number): boolean {
  if (element.clientHeight === 0 && element.scrollHeight === 0) {
    return textLength > clampAt
  }
  return element.scrollHeight > element.clientHeight + 1
}

/**
 * A host message or prose block that may run longer than two lines.
 *
 * A long text previews its first two lines in place, then a disclosure button
 * removes the clamp on that same paragraph so the text expands without jumping
 * or duplicating itself, and remains selectable to copy. The toggle only
 * appears when the two-line clamp actually overflows the container, re-checked
 * on resize. Text with no break opportunity may break anywhere.
 */
export function LongText({ className, less, more, text }: LongTextProps): ReactNode {
  const t = useTranslate()
  const textId = useId()
  const paragraphRef = useRef<HTMLParagraphElement>(null)
  const [expandedText, setExpandedText] = useState<string | null>(null)
  const expanded = expandedText === text
  const [overflows, setOverflows] = useState(() => text.length > clampAt)

  useLayoutEffect(() => {
    const element = paragraphRef.current
    if (element === null || expanded) return
    const measure = () => setOverflows(isClamped(element, text.length))
    measure()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    return () => observer.disconnect()
  }, [expanded, text])

  const base = ['min-w-0 [overflow-wrap:anywhere]', className ?? ''].join(' ').trimEnd()
  const showToggle = expanded || overflows

  return (
    <div className={['grid gap-0.5', base].join(' ')}>
      <p className={expanded ? 'm-0' : 'm-0 line-clamp-2'} id={textId} ref={paragraphRef}>
        {text}
      </p>
      {showToggle ? (
        <button
          aria-controls={textId}
          aria-expanded={expanded}
          className="w-fit cursor-pointer rounded-xs border-0 bg-transparent p-0 text-start text-body-sm text-fg-secondary underline hover:text-fg"
          onClick={() => setExpandedText(expanded ? null : text)}
          type="button"
        >
          {expanded ? (less ?? t('longText.less')) : (more ?? t('longText.more'))}
        </button>
      ) : null}
    </div>
  )
}
