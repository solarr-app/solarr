import { useTranslate } from '../i18n/i18n-context'
import { Button } from './button'
import { Select } from './select'

/** How many rows a page holds, when the reader may choose it. */
export type PagerSize = {
  value: number
  choices: readonly number[]
  onChange: (size: number) => void
}

export type PagerProps = {
  page: number
  pages: number
  onPage: (page: number) => void
  /** Offers the rows-per-page choice beside the page control. */
  size?: PagerSize | undefined
  /** Every row the host holds; the size choice is hidden when one page of the smallest fits all. */
  total?: number | undefined
  className?: string
}

/**
 * The one page control. It reports the host's page count rather than counting
 * rows it holds, which is what lets every list stay bounded on a large library:
 * a page never has to have fetched the collection to know it can move.
 *
 * It is a landmark, and the position is a live region, so moving between pages
 * is announced instead of only redrawing. Where the list offers it, the rows
 * per page are chosen here too, as Sonarr's table options do; the choice stays
 * reachable on a single page, so a large size can always be undone.
 */
export function Pager({ className, onPage, page, pages, size, total }: PagerProps) {
  const t = useTranslate()
  const smallest = size === undefined ? undefined : Math.min(...size.choices)
  const sizing =
    size !== undefined && smallest !== undefined && (total === undefined || total > smallest)
  if (pages <= 1 && !sizing) return null
  const nav = (classes: string) => (
    <nav aria-label={t('pager.label')} className={classes}>
      <Button isDisabled={page <= 1} onPress={() => onPage(page - 1)} variant="secondary">
        {t('pager.previous')}
      </Button>
      <span aria-live="polite" className="tabular-nums text-body-sm text-fg-secondary">
        {t('pager.position', { page, pages })}
      </span>
      <Button isDisabled={page >= pages} onPress={() => onPage(page + 1)} variant="secondary">
        {t('pager.next')}
      </Button>
    </nav>
  )
  if (!sizing || size === undefined) {
    return nav(['flex items-center justify-between gap-3', className ?? ''].join(' ').trimEnd())
  }
  // Choices other than the offered ones (a phone's own size) still read.
  const choices = size.choices.includes(size.value) ? size.choices : [size.value, ...size.choices]
  return (
    <div
      className={['flex flex-wrap items-center justify-end gap-3', className ?? '']
        .join(' ')
        .trimEnd()}
    >
      {pages <= 1 ? null : nav('flex flex-1 items-center justify-between gap-3')}
      <Select
        className="w-auto"
        label={t('pager.size')}
        labelHidden
        onChange={(next) => size.onChange(Number(next))}
        options={choices.map((choice) => ({
          id: String(choice),
          label: t('pager.size.option', { count: choice }),
        }))}
        value={String(size.value)}
      />
    </div>
  )
}
