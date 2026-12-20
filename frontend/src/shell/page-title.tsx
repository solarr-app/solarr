import {
  createContext,
  useContext,
  useEffect,
  useLayoutEffect,
  useState,
  type ReactNode,
} from 'react'
import { createPortal } from 'react-dom'

type PageTitleValue = {
  title: string | null
  setTitle: (title: string | null) => void
  /** The browser tab's name, where it says more than the heading. */
  tab: string | null
  setTab: (tab: string | null) => void
  /** Whether the page draws its own `h1`, as a title page does beside its poster. */
  inPage: boolean
  setInPage: (inPage: boolean) => void
  /** Where `PageActions` render: beside the page heading, once it is mounted. */
  actions: HTMLElement | null
  setActions: (element: HTMLElement | null) => void
}

const PageTitleContext = createContext<PageTitleValue | null>(null)

/**
 * Where a page states its own heading.
 *
 * Most routes name themselves statically, but a target's heading is its title
 * — the thing a reader came for and the thing a screen reader should announce
 * first. The heading opens the content rather than the shell's top bar, so this also
   carries where the page's primary actions go: beside it.
 */
export function PageTitleProvider({ children }: Readonly<{ children: ReactNode }>) {
  const [title, setTitle] = useState<string | null>(null)
  const [tab, setTab] = useState<string | null>(null)
  const [inPage, setInPage] = useState(false)
  const [actions, setActions] = useState<HTMLElement | null>(null)
  return (
    <PageTitleContext.Provider
      value={{ actions, inPage, setActions, setInPage, setTab, setTitle, tab, title }}
    >
      {children}
    </PageTitleContext.Provider>
  )
}

/** The heading a page stated, or null when it left the route's own name alone. */
export function usePageTitleOverride(): string | null {
  return useContext(PageTitleContext)?.title ?? null
}

/** The browser tab's name a page stated beside its heading, if any. */
export function usePageTabTitle(): string | null {
  return useContext(PageTitleContext)?.tab ?? null
}

/** Whether the stated heading is drawn by the page itself, so only the tab needs it. */
export function usePageTitleInPage(): boolean {
  return useContext(PageTitleContext)?.inPage ?? false
}

/**
 * State this page's heading for as long as it is mounted.
 *
 * Cleared on the way out, so a route that names itself is never left wearing
 * the previous page's name. `inPage` says the page renders that `h1` itself
 * (a title page, beside its poster); the stated title then names the tab only.
 * `tab` names the browser tab where the heading leaves out what a tab strip
 * needs, as a settings group's heading leaves its section to the tab bar.
 */
export function useStatePageTitle(
  title: string | null,
  { inPage = false, tab = null }: { inPage?: boolean; tab?: string | null } = {},
): void {
  const context = useContext(PageTitleContext)
  // Before paint: the shell decides from `inPage` whether to draw the heading,
  // and a page that draws its own must never be shown with a second one.
  useLayoutEffect(() => {
    context?.setTitle(title)
    context?.setInPage(inPage)
    context?.setTab(tab)
    return () => {
      context?.setTitle(null)
      context?.setInPage(false)
      context?.setTab(null)
    }
    // The setters are stable; the stated values are the dependencies that matter.
  }, [context, inPage, tab, title])
}

/**
 * The page's heading, opening the content: the page's one `h1`, with its
 * primary actions beside it (rendered there through `PageActions`).
 */
export function PageHeader({ title }: Readonly<{ title: string }>) {
  return (
    <div className="flex min-w-0 flex-wrap items-center justify-between gap-3">
      <h1 className="min-w-0 break-words text-heading text-fg">{title}</h1>
      <PageActionsSlot />
    </div>
  )
}

/** Where `PageActions` render; empty, it takes no room. */
export function PageActionsSlot() {
  const setActions = useContext(PageTitleContext)?.setActions
  return <div className="flex min-w-0 flex-wrap items-center gap-2 empty:hidden" ref={setActions} />
}

/**
 * A page's primary actions, drawn beside its heading rather than inside its
 * first panel. Nothing renders until that heading is mounted.
 */
export function PageActions({ children }: Readonly<{ children: ReactNode }>) {
  const target = useContext(PageTitleContext)?.actions ?? null
  return target === null ? null : createPortal(children, target)
}

/**
 * The tab's name, which is the page's name and then the host's.
 *
 * One title for every route makes ten open tabs indistinguishable and the back
 * button unreadable, so the page comes first: it is what a reader scans a tab
 * strip for.
 */
export function useDocumentTitle(title: string, brand: string): void {
  useEffect(() => {
    document.title = title.length > 0 ? `${title} · ${brand}` : brand
  }, [brand, title])
}
