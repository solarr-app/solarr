import { type ReactNode, useEffect, useState } from 'react'

import { useTranslate } from '../../i18n/i18n-context'
import { BottomSheet, Button, Icon } from '../../ui'

/**
 * For what scrolls under the top bar, this bar and the tabs stuck below it: what
 * takes the keyboard focus in there is scrolled clear of all three.
 */
export const belowBarsClass =
  '[&_:is(a,button,input,summary)]:scroll-mt-[calc(var(--shell-bar-h,3.5rem)+var(--page-bar-h,0px)+4rem)]'

/**
 * A phone's search and filters, held below the top bar while the list scrolls
 * under them. At the top rather than the foot of the screen: phone browsers
 * move the foot with their own toolbar and keyboard.
 *
 * It sticks within its parent, which must hold the list too and must not be a
 * grid: a grid item sticks only within its own row.
 */
export function PhoneFilterBar({
  active,
  children,
  search,
  testId,
}: Readonly<{
  /** How many filters are in force. */
  active: number
  /** The filters, opened in a sheet; without them there is no button. */
  children?: ReactNode
  search: ReactNode
  testId: string
}>) {
  const t = useTranslate()
  const [isOpen, setIsOpen] = useState(false)
  useEffect(() => {
    const root = document.documentElement.style
    // Its height, for what sticks below it.
    root.setProperty('--page-bar-h', 'calc(var(--solarr-control-height) + 1rem)')
    return () => {
      root.removeProperty('--page-bar-h')
    }
  }, [])
  return (
    <>
      <div
        // To the screen's edges, as the panes swiped past below it are.
        className="sticky top-[var(--shell-bar-h,3.5rem)] z-10 flex items-center gap-2 bg-surface py-2 -mx-3 px-3 sm:-mx-4 sm:px-4"
        data-testid={testId}
      >
        {search}
        {children === undefined ? null : (
          <Button className="shrink-0" onPress={() => setIsOpen(true)}>
            <Icon className="size-4 shrink-0" name="filter" />
            <span className="sr-only min-[24rem]:not-sr-only">{t('requests.filters.title')}</span>
            {active === 0 ? null : (
              <>
                {' '}
                <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-accent text-label tabular-nums text-fg-on-accent">
                  {active}
                </span>{' '}
                <span className="sr-only">{t('requests.filters.active')}</span>
              </>
            )}
          </Button>
        )}
      </div>
      {children === undefined ? null : (
        <BottomSheet isOpen={isOpen} onOpenChange={setIsOpen} title={t('requests.filters.title')}>
          <div className="grid gap-4">
            {children}
            <Button className="w-full" onPress={() => setIsOpen(false)} variant="primary">
              {t('requests.filters.done')}
            </Button>
          </div>
        </BottomSheet>
      )}
    </>
  )
}
