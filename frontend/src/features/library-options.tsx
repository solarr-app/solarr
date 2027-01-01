import { useEffect, useRef, useState } from 'react'

import { useSavePreferences, type PreferencesChange } from '../api/preferences'
import type { LibraryViewsOptions } from '../api/generated/types.gen'
import {
  noLibraryViews,
  type LibraryViewOptions,
  type PosterSizeChoice,
  type ViewFieldId,
} from '../api/queries'
import type { DefaultLibraryViews } from '../api/reads'
import type { LibraryView } from '../routing/state'
import { useTranslate } from '../i18n/i18n-context'
import type { MessageKey } from '../i18n/catalog'
import { Button, Checkbox, OptionsPopover, RadioGroup, ReorderItem, ReorderList } from '../ui'
import { fieldLabelKeys, isLibraryFieldId, type LibraryField } from './library-fields'

/**
 * The Library's view options (walkthrough R06).
 *
 * Every layout draws from the host's field catalog: the table picks its
 * columns and their order, the list and posters pick the facts under each
 * title, and posters also pick a size. The choices are saved to the account
 * (ADR-0062), each layout's Options patching only its own keys.
 */

/** The table's columns when the account has chosen none: the pre-catalog set. */
export const DEFAULT_TABLE_COLUMNS: readonly ViewFieldId[] = [
  'year',
  'kind',
  'items',
  'files',
  'missing',
  'monitored',
]

/**
 * The facts under a title in the list when the account has chosen none.
 * Without the item count, which "27 of 62 with files" already says.
 */
export const DEFAULT_FACTS: readonly ViewFieldId[] = ['kind', 'files', 'missing']

/**
 * Poster cards stay scannable by default: title and year only; extra facts
 * remain opt-in through the poster layout's Options menu.
 */
export const DEFAULT_POSTER_FACTS: readonly ViewFieldId[] = []

export const DEFAULT_POSTER_SIZE: PosterSizeChoice = 'medium'

export const posterSizes: readonly PosterSizeChoice[] = ['small', 'medium', 'large']

/**
 * Fields every list row and poster already draws beside the title, so they are
 * not offered again as a fact.
 */
const drawnBesideTitle: ReadonlySet<string> = new Set(['title', 'year', 'monitored'])

/** What each layout draws, resolved against the catalog and any link override. */
export type ResolvedViews = {
  /** The columns drawn: the saved ones less any a link puts away. */
  tableColumns: readonly LibraryField[]
  /** The saved (or built-in) columns, which Options edits, link or no link. */
  savedTableColumns: readonly LibraryField[]
  listFacts: readonly LibraryField[]
  posterFacts: readonly LibraryField[]
  posterSize: PosterSizeChoice
}

function pick(
  catalog: readonly LibraryField[],
  ids: readonly string[],
  allowed: (field: LibraryField) => boolean,
): readonly LibraryField[] {
  return ids.flatMap((id) => {
    // Until the catalog is read (or when it cannot be), the chosen fields the
    // client can draw are drawn, unsortable, rather than flashing an empty row.
    const field =
      catalog.length === 0 && isLibraryFieldId(id)
        ? {
            descendingFirst: false,
            filterable: false,
            format: 'text',
            id,
            mediaKinds: null,
            sortable: false,
          }
        : catalog.find((one) => one.id === id)
    return field !== undefined && allowed(field) ? [field] : []
  })
}

function resolveFieldList(
  catalog: readonly LibraryField[],
  perKindIds: readonly string[] | null | undefined,
  legacyIds: readonly string[] | null | undefined,
  defaultIds: readonly string[],
  allowed: (field: LibraryField) => boolean,
): readonly LibraryField[] {
  if (perKindIds !== null && perKindIds !== undefined) {
    return pick(catalog, perKindIds, allowed)
  }
  if (legacyIds !== null && legacyIds !== undefined) {
    if (legacyIds.length === 0) return []
    const filtered = pick(catalog, legacyIds, allowed)
    return filtered.length > 0 ? filtered : pick(catalog, defaultIds, allowed)
  }
  return pick(catalog, defaultIds, allowed)
}

/**
 * The account's per-kind options, falling back to legacy global options
 * filtered to fields applicable to `kind` (treating a non-empty legacy list
 * that filters down to zero applicable fields as unsaved, while preserving an
 * explicit empty list `[]`). `hidden` is a link's own put-away columns.
 */
export function resolveViewsForKind(
  catalog: readonly LibraryField[],
  kind: string | undefined,
  defaultViews: DefaultLibraryViews | undefined,
  savedByKind: Readonly<Record<string, LibraryViewOptions>> | undefined,
  legacySaved: LibraryViewOptions | undefined,
  hidden: readonly string[] | null,
): ResolvedViews {
  const perKind = kind === undefined ? undefined : savedByKind?.[kind]
  const legacy = legacySaved ?? noLibraryViews
  const applies = (field: LibraryField) =>
    kind === undefined
      ? true
      : field.id !== 'kind' && (field.mediaKinds === null || field.mediaKinds.includes(kind))
  const notTitle = (field: LibraryField) => field.id !== 'title' && applies(field)
  const fact = (field: LibraryField) => !drawnBesideTitle.has(field.id) && applies(field)
  const columns = resolveFieldList(
    catalog,
    perKind?.tableColumns,
    legacy.tableColumns,
    defaultViews?.tableColumns ?? DEFAULT_TABLE_COLUMNS,
    notTitle,
  )
  return {
    listFacts: resolveFieldList(
      catalog,
      perKind?.listFacts,
      legacy.listFacts,
      defaultViews?.listFacts ?? DEFAULT_FACTS,
      fact,
    ),
    posterFacts: resolveFieldList(
      catalog,
      perKind?.posterFacts,
      legacy.posterFacts,
      defaultViews?.posterFacts ?? DEFAULT_POSTER_FACTS,
      fact,
    ),
    posterSize: perKind?.posterSize ?? legacy.posterSize ?? DEFAULT_POSTER_SIZE,
    savedTableColumns: columns,
    tableColumns: hidden === null ? columns : columns.filter((one) => !hidden.includes(one.id)),
  }
}

/**
 * The account's options (or the built-in ones), narrowed to the fields the
 * host's catalog offers. `hidden` is a link's own put-away columns: like a
 * link's `view`, it wins for this visit and changes nothing saved.
 */
export function resolveViews(
  catalog: readonly LibraryField[],
  saved: LibraryViewOptions | undefined,
  hidden: readonly string[] | null,
): ResolvedViews {
  return resolveViewsForKind(catalog, undefined, undefined, undefined, saved, hidden)
}

const titleKeys: Readonly<Record<LibraryView, MessageKey>> = {
  list: 'library.options.title.list',
  poster: 'library.options.title.poster',
  table: 'library.options.title.table',
}

const sizeKeys: Readonly<Record<PosterSizeChoice, MessageKey>> = {
  large: 'library.options.size.large',
  medium: 'library.options.size.medium',
  small: 'library.options.size.small',
}

export type LibraryOptionsProps = {
  view: LibraryView
  kind?: string | undefined
  defaultViews?: DefaultLibraryViews | undefined
  legacySaved?: LibraryViewOptions | undefined
  catalog: readonly LibraryField[]
  resolved: ResolvedViews
  /**
   * Called after a choice is sent, so the page drops a link's override: the
   * reader is now editing the saved set, and draws what they saved.
   */
  onChanged: () => void
}

/**
 * One **Options** control for the layout on screen, at the toolbar's trailing
 * edge (DESIGN.md toolbar rule). Every change saves at once, patching only the
 * keys of this layout's own choice, so the page behind redraws as the reader
 * decides.
 */
export function LibraryOptions({
  catalog,
  defaultViews,
  kind,
  legacySaved,
  onChanged,
  resolved,
  view,
}: LibraryOptionsProps) {
  const t = useTranslate()
  const save = useSavePreferences()
  const ids = (fields: readonly LibraryField[]) => fields.map((field) => field.id as ViewFieldId)
  const applies = (field: LibraryField) =>
    kind === undefined
      ? true
      : field.id !== 'kind' && (field.mediaKinds === null || field.mediaKinds.includes(kind))
  const patch = (views: LibraryViewsOptions): PreferencesChange =>
    kind === undefined ? { libraryViews: views } : { libraryViewsByKind: { [kind]: views } }
  const send = (change: Parameters<typeof save.mutate>[0]) => {
    save.mutate(change)
    onChanged()
  }
  const resetIds = (
    legacyValue: readonly string[] | null | undefined,
    fallback: readonly string[],
  ): ViewFieldId[] | null =>
    kind !== undefined && legacyValue != null
      ? (fallback.filter((id) => id !== 'kind' && isLibraryFieldId(id)) as ViewFieldId[])
      : null
  const resetSize = (): PosterSizeChoice | null =>
    kind !== undefined && legacySaved?.posterSize != null ? DEFAULT_POSTER_SIZE : null
  return (
    <OptionsPopover
      data-testid="library-options"
      label={t('library.options')}
      title={t(titleKeys[view])}
    >
      {view === 'table' ? (
        <FieldChooser
          choices={catalog.filter((field) => field.id !== 'title' && applies(field))}
          hint={t('library.options.columns.hint')}
          legend={t('library.options.columns')}
          onChange={(columns) => send(patch({ table: { columns } }))}
          shown={ids(resolved.savedTableColumns)}
        />
      ) : (
        <FieldChooser
          choices={catalog.filter((field) => !drawnBesideTitle.has(field.id) && applies(field))}
          hint={t('library.options.facts.hint')}
          legend={t('library.options.facts')}
          onChange={(facts) =>
            send(patch(view === 'list' ? { list: { facts } } : { poster: { facts } }))
          }
          shown={ids(view === 'list' ? resolved.listFacts : resolved.posterFacts)}
        />
      )}
      {view === 'poster' ? (
        <RadioGroup
          label={t('library.options.size')}
          onChange={(size) => send(patch({ poster: { size } }))}
          options={posterSizes.map((size) => ({ label: t(sizeKeys[size]), value: size }))}
          value={resolved.posterSize}
        />
      ) : null}
      <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
        <Button
          onPress={() =>
            send(
              patch(
                view === 'table'
                  ? {
                      table: {
                        columns: resetIds(
                          legacySaved?.tableColumns,
                          defaultViews?.tableColumns ?? DEFAULT_TABLE_COLUMNS,
                        ),
                      },
                    }
                  : view === 'list'
                    ? {
                        list: {
                          facts: resetIds(
                            legacySaved?.listFacts,
                            defaultViews?.listFacts ?? DEFAULT_FACTS,
                          ),
                        },
                      }
                    : {
                        poster: {
                          facts: resetIds(
                            legacySaved?.posterFacts,
                            defaultViews?.posterFacts ?? DEFAULT_POSTER_FACTS,
                          ),
                          size: resetSize(),
                        },
                      },
              ),
            )
          }
          variant="secondary"
        >
          {t('library.options.reset')}
        </Button>
      </div>
      {save.isError ? (
        <p className="text-body-sm text-status-critical" role="alert">
          {refusal(save.error) === ''
            ? t('library.options.failed.generic')
            : t('library.options.failed', { message: refusal(save.error) })}
        </p>
      ) : null}
    </OptionsPopover>
  )
}

/**
 * The host's reason when it is a short sentence a reader can act on; a
 * validation dump is not one, and the generic sentence stands in for it.
 */
function refusal(error: Error): string {
  const message = error.message.trim()
  return message.length > 0 && message.length <= 120 && !message.includes(';') ? message : ''
}

type FieldChooserProps = {
  legend: string
  hint: string
  /** Every field the reader may choose from, in the catalog's order. */
  choices: readonly LibraryField[]
  /** The chosen fields, in the order they are drawn. */
  shown: readonly ViewFieldId[]
  onChange: (shown: ViewFieldId[]) => void
}

/**
 * A checklist whose checked entries can be reordered: Up and Down buttons are
 * the keyboard path, a drag is the pointer shortcut (the profile editor's
 * pattern). Checked fields come first, in the order drawn; the rest follow in
 * the catalog's order. After a move, focus stays on the moved field's button
 * so a reader can press it again.
 */
function FieldChooser({ choices, hint, legend, onChange, shown }: FieldChooserProps) {
  const t = useTranslate()
  const chosen = shown.flatMap((id) => choices.filter((field) => field.id === id))
  const rest = choices.filter((field) => !shown.includes(field.id as ViewFieldId))
  const entries = [...chosen, ...rest]
  const buttons = useRef(new Map<string, HTMLButtonElement | null>())
  // The button to refocus once the new order is drawn: moving a focused node
  // in the DOM can drop its focus, and a button that became disabled at the
  // end of the list cannot keep it, so focus goes to the other direction.
  const pending = useRef<{ id: string; direction: 'up' | 'down' } | null>(null)
  // A live region announces a change of text only, so the same move made
  // twice ("Size on disk, 3 of 7" after Down then Up) alternates a trailing
  // no-break space to be read again.
  const [moved, setMoved] = useState({ count: 0, text: '' })
  const order = shown.join(',')
  useEffect(() => {
    const want = pending.current
    if (want === null) return
    pending.current = null
    const same = buttons.current.get(`${want.id}:${want.direction}`)
    const other = buttons.current.get(`${want.id}:${want.direction === 'up' ? 'down' : 'up'}`)
    // A focused button that just became disabled is held focusable, marked
    // only by aria-disabled (ui/button.tsx); it is still no place to stay.
    const usable = (button: HTMLButtonElement | null | undefined) =>
      button !== null &&
      button !== undefined &&
      !button.disabled &&
      button.getAttribute('aria-disabled') !== 'true'
    const target = usable(same) ? same : other
    target?.focus()
  }, [order])
  const setFocus = (id: string, direction: 'up' | 'down') => {
    pending.current = { direction, id }
  }
  const move = (from: number, to: number) => {
    if (to < 0 || to >= chosen.length || from >= chosen.length) return
    const next = chosen.map((field) => field.id as ViewFieldId)
    const [field] = next.splice(from, 1)
    if (field === undefined) return
    next.splice(to, 0, field)
    onChange(next)
    const text = t('library.options.moved', {
      field: t(fieldLabelKeys[field]),
      position: to + 1,
      total: next.length,
    })
    setMoved((last) => ({ count: last.count + 1, text }))
    return field
  }
  return (
    <fieldset className="grid gap-2 border-0 p-0">
      <legend className="mb-1 text-label text-fg-secondary">{legend}</legend>
      <p className="text-body-sm text-fg-muted">{hint}</p>
      <ReorderList className="grid list-none gap-1 p-0" onReorder={move}>
        {entries.map((field, index) => {
          const label = t(fieldLabelKeys[field.id])
          const isShown = index < chosen.length
          return (
            <ReorderItem
              className="flex flex-wrap items-center justify-between gap-2 rounded-sm px-1"
              index={index}
              key={field.id}
              label={label}
            >
              <span className="flex min-w-0 items-center gap-2">
                {/* Decoration: Up and Down are the keyboard path. */}
                <span aria-hidden="true" className={isShown ? 'text-fg-muted' : 'invisible'}>
                  ⠿
                </span>
                <Checkbox
                  isSelected={isShown}
                  label={label}
                  onChange={(select) =>
                    onChange(
                      select
                        ? [...shown, field.id as ViewFieldId]
                        : shown.filter((id) => id !== field.id),
                    )
                  }
                />
              </span>
              {isShown ? (
                <span className="flex gap-1">
                  <Button
                    aria-label={t('library.options.up.label', { field: label })}
                    isDisabled={index === 0}
                    onPress={() => {
                      if (move(index, index - 1) !== undefined) setFocus(field.id, 'up')
                    }}
                    ref={(element) => {
                      buttons.current.set(`${field.id}:up`, element)
                    }}
                  >
                    {t('library.options.up')}
                  </Button>
                  <Button
                    aria-label={t('library.options.down.label', { field: label })}
                    isDisabled={index === chosen.length - 1}
                    onPress={() => {
                      if (move(index, index + 1) !== undefined) setFocus(field.id, 'down')
                    }}
                    ref={(element) => {
                      buttons.current.set(`${field.id}:down`, element)
                    }}
                  >
                    {t('library.options.down')}
                  </Button>
                </span>
              ) : null}
            </ReorderItem>
          )
        })}
      </ReorderList>
      <p aria-live="polite" className="sr-only">
        {moved.count % 2 === 1 ? moved.text : `${moved.text}\u00a0`}
      </p>
    </fieldset>
  )
}
