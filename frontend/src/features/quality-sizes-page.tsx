import { useQuery } from '@tanstack/react-query'
import { useBlocker } from '@tanstack/react-router'
import { useCallback, useEffect, useState } from 'react'

import { useResetQualitySize, useResetQualitySizes, useSaveQualitySizes } from '../api/mutations'
import { qualityDefinitionsQuery, qualitySizesQuery } from '../api/queries'
import type { QualityDefinitionRow, QualitySizeRow } from '../api/reads'
import type { MessageKey } from '../i18n/catalog'
import { useI18n, useTranslate, type Translate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import {
  Badge,
  Button,
  ConfirmAction,
  ModalDialog,
  ModalFooter,
  RangeSlider,
  RowActions,
  TextField,
} from '../ui'
import { ReadState } from './read-state'
import { SettingsListSection } from './settings-layout'
import { WriteState } from './write-state'

/** The media kinds the host enforces sizes for, in the order they are shown. */
const kinds: readonly { kind: string; titleKey: MessageKey }[] = [
  { kind: 'tv', titleKey: 'qualitySizes.kind.tv' },
  { kind: 'movie', titleKey: 'qualitySizes.kind.movie' },
]

/**
 * A range as the page holds it: MB per minute, `null` maximum for no limit,
 * `null` preferred for "prefer the largest".
 */
type Limits = { minimum: number; maximum: number | null; preferred: number | null }

/** Rows by `kind/definition`; definition ids are slugs, so the key is unambiguous. */
type Held = ReadonlyMap<string, Limits>

type NumberFormat = (value: number, options?: Intl.NumberFormatOptions) => string

/**
 * The slider's scale: square root over 0–1000 MB/min, so the small
 * sizes most qualities live in get most of the track. Position `p` of
 * `STEPS` stands for `TOP · (p / STEPS)²`; the maximum thumb at the top of the
 * track is no limit. Upstream Sonarr and Radarr use a `x^(1/1.1)` scale over
 * 0–1000 and 0–2000 (`QualityDefinition.js`, verified 2026-10-18); the square
 * root was the maintainer's choice, spreading the low end further.
 */
const TOP = 1000
const STEPS = 200

/** The size a track position stands for, rounded to what the step can tell apart. */
function positionSize(position: number): number {
  const size = TOP * (position / STEPS) ** 2
  const places = size < 10 ? 100 : size < 100 ? 10 : 1
  return Math.round(size * places) / places
}

/** The nearest track position to a size; anything above the scale sits at the top. */
function sizePosition(size: number | null): number {
  if (size === null || size >= TOP) return STEPS
  return Math.min(STEPS, Math.max(0, Math.round(STEPS * Math.sqrt(size / TOP))))
}

/** 0 and null both mean no maximum on the host (ADR-0048). */
function limits(row: QualitySizeRow): Limits {
  return {
    maximum: row.maximum === 0 ? null : row.maximum,
    minimum: row.minimum,
    preferred: row.preferred,
  }
}

/** The captured upstream default the row returns to on a reset. */
function defaults(row: QualitySizeRow): Limits {
  return {
    maximum: row.defaultMaximum === 0 ? null : row.defaultMaximum,
    minimum: row.defaultMinimum,
    preferred: row.defaultPreferred,
  }
}

function same(left: Limits, right: Limits): boolean {
  return (
    left.minimum === right.minimum &&
    left.maximum === right.maximum &&
    left.preferred === right.preferred
  )
}

/**
 * Where the preferred thumb sits. "Prefer the largest" is the top of the
 * track, like "no limit"; under a maximum below the top (a preference stored
 * as none beside a limit) it waits at the maximum, since thumbs never cross.
 */
function preferredPosition(value: Limits): number {
  return Math.min(sizePosition(value.preferred), sizePosition(value.maximum))
}

const rowKey = (row: Pick<QualitySizeRow, 'kind' | 'definition'>) => `${row.kind}/${row.definition}`

/** The stored size where a moved thumb came back to it, else the track's. */
function settledAt(position: number, stored: number | null): number {
  return stored !== null && position === sizePosition(stored) ? stored : positionSize(position)
}

/**
 * The range a slider move asks for, from the minimum, preferred and maximum
 * thumb positions. A thumb that did not move keeps its exact size, so a
 * stored 199.9 is not rounded to the track because another thumb moved; one
 * moved back to where the stored size sits takes that size again, so nudging
 * away and back leaves nothing to save. A maximum or preference moved to the
 * top is no limit or "prefer the largest", even on a row whose stored value
 * lies above the track. The ends never pass each other: two exact sizes can
 * share a track position, and the step's rounding must not turn that into an
 * order the host would refuse. An end moved onto the preference pushes it, so the
   preference is clamped into the new range rather than
 * stopping the end; a preference outside the range (a compat client may store
 * one above the maximum) is brought inside it the same way, so any edit of
 * the row saves something the host accepts.
 *
 * An end is looked at before the preference, since a pushed preference moved
 * with it. `value` is what the thumbs were last drawn from — the dragged
 * range during a drag — so a thumb that only followed another (the
 * preference waiting at the maximum) is not taken for one the person moved.
 */
function moved(value: Limits, stored: Limits, positions: readonly number[]): Limits {
  const [low = 0, middle = 0, high = 0] = positions
  const lowMoved = low !== sizePosition(value.minimum)
  const middleMoved = middle !== preferredPosition(value)
  const highMoved = high !== sizePosition(value.maximum)
  const top = Number.POSITIVE_INFINITY
  let { maximum, minimum, preferred } = value
  if (lowMoved) {
    minimum = Math.min(settledAt(low, stored.minimum), maximum ?? top)
  } else if (highMoved) {
    maximum = high === STEPS ? null : Math.max(settledAt(high, stored.maximum), minimum)
  } else if (middleMoved) {
    preferred =
      middle === STEPS
        ? null
        : Math.min(Math.max(settledAt(middle, stored.preferred), minimum), maximum ?? top)
  }
  if (preferred !== null) preferred = Math.min(Math.max(preferred, minimum), maximum ?? top)
  return { maximum, minimum, preferred }
}

/** A range as one phrase, for the confirmation that names the default. */
function phrase(t: Translate, format: NumberFormat, value: Limits): string {
  const minimum = perMinute(format, value.minimum)
  if (value.maximum === null)
    return value.minimum === 0
      ? t('qualitySizes.range.none')
      : t('qualitySizes.range.atLeast', { minimum })
  const maximum = perMinute(format, value.maximum)
  return value.minimum === 0
    ? t('qualitySizes.range.upTo', { maximum })
    : t('qualitySizes.range.between', { maximum, minimum })
}

/**
 * The size range each quality may be, per minute of runtime (ADR-0048).
 *
 * One list per media kind, because each keeps the limits of the application
 * that manages it: a Sonarr sync changes series limits and never movie ones.
 * Each quality is a three-thumb slider (minimum, preferred, maximum)
 * edited in place; edits are held until one Save changes sends them together.
 */
export function QualitySizesPage() {
  const t = useTranslate()
  const { formatNumber } = useI18n()
  const sizes = useQuery(qualitySizesQuery())
  const definitions = useQuery(qualityDefinitionsQuery())
  const [held, setHeld] = useState<Held>(new Map())
  const [exactKey, setExactKey] = useState<string | null>(null)
  const [confirming, setConfirming] = useState<QualitySizeRow | null>(null)
  const save = useSaveQualitySizes()
  const reset = useResetQualitySize()
  const resetAll = useResetQualitySizes()
  const canManage = usePermission('settings.manage')
  const names = new Map(
    (definitions.data ?? []).map((row: QualityDefinitionRow) => [row.id, row.name]),
  )
  const name = (id: string) => names.get(id) ?? id
  // Nothing moves while a write is out: an edit made then could be lost to,
  // or overwritten by, the answer the host is about to give.
  const writing = save.isPending || reset.isPending || resetAll.isPending

  /** Hold a range for a row, or let it go when it is back to what is stored. */
  const hold = (row: QualitySizeRow, next: Limits) => {
    save.reset()
    setHeld((current) => {
      const updated = new Map(current)
      if (same(next, limits(row))) updated.delete(rowKey(row))
      else updated.set(rowKey(row), next)
      return updated
    })
  }
  const forget = (key: string) =>
    setHeld((current) => {
      const updated = new Map(current)
      updated.delete(key)
      return updated
    })
  const resetStored = (row: QualitySizeRow) =>
    reset.mutate(
      { definition: row.definition, kind: row.kind },
      // A failed reset keeps the held edit; a done one has nothing to hold.
      { onSuccess: () => forget(rowKey(row)) },
    )

  /** Held edits that still differ from what the host now answers. */
  const pending = (rows: readonly QualitySizeRow[]) =>
    rows.flatMap((row) => {
      const value = held.get(rowKey(row))
      return value === undefined || same(value, limits(row)) ? [] : [{ row, value }]
    })

  const unsavedCount = sizes.data === undefined ? 0 : pending(sizes.data).length
  const anyStored = sizes.data?.some((row) => row.configured) ?? false
  // Held edits live only in this page: leaving it, by a link or by closing
  // the tab, asks first. A new function only when the answer changes,
  // since the router re-registers its blocker for each one.
  const shouldBlock = useCallback(() => unsavedCount > 0, [unsavedCount])
  const leaving = useBlocker({
    enableBeforeUnload: unsavedCount > 0,
    shouldBlockFn: shouldBlock,
    withResolver: true,
  })
  // A leave asked for while a save is out waits for its answer rather than
  // claim the edits are unsaved: a save that lands lets it through,
  // and a failed one asks as any other leave, its failure on the save bar.
  // The wait says so and can be called off. Held edits that a
  // refetch shows the host already holds leave nothing to lose, so a leave
  // asked about then goes through too: the person asked to leave.
  const waiting = leaving.status === 'blocked' && save.isPending
  const saved = leaving.status === 'blocked' && !save.isPending && unsavedCount === 0
  useEffect(() => {
    if (saved) leaving.proceed?.()
  }, [leaving, saved])

  const view: RowView = {
    canManage,
    current: (row) => held.get(rowKey(row)) ?? limits(row),
    formatNumber,
    isHeld: (row) => {
      const value = held.get(rowKey(row))
      return value !== undefined && !same(value, limits(row))
    },
    isWriting: writing,
    name,
    onChange: hold,
    onExact: (row) => setExactKey(rowKey(row)),
    onReset: (row) => {
      if (row.configured) setConfirming(row)
      else forget(rowKey(row))
    },
    resetState: (row) =>
      reset.variables !== undefined && rowKey(reset.variables) === rowKey(row) ? reset : null,
    t,
  }

  return (
    <SettingsListSection
      actions={
        canManage ? (
          <ConfirmAction
            confirmLabel={t('qualitySizes.resetAll')}
            isDisabled={!anyStored || (writing && !resetAll.isPending)}
            isPending={resetAll.isPending}
            label={t('qualitySizes.resetAll')}
            onConfirm={() =>
              resetAll.mutate(undefined, {
                // Every row is back at its default; an edit held over it is stale.
                onSuccess: () => {
                  save.reset()
                  reset.reset()
                  setHeld(new Map())
                },
              })
            }
            question={t('qualitySizes.resetAll.question')}
            tone="critical"
          >
            <p className="text-body text-fg-secondary">{t('qualitySizes.resetAll.consequence')}</p>
          </ConfirmAction>
        ) : undefined
      }
      description={t('qualitySizes.description')}
      title={t('qualitySizes.title')}
      titleHidden
    >
      <WriteState
        error={resetAll.error}
        failedTitle={t('qualitySizes.resetAll.failed')}
        isPending={resetAll.isPending}
        onDismiss={() => resetAll.reset()}
        subject={t('qualitySizes.reset.subject')}
      />
      <ReadState
        data={sizes.data}
        error={sizes.error}
        isPending={sizes.isPending}
        onRetry={() => void sizes.refetch()}
        pending="rows"
        subject={t('qualitySizes.pending')}
      >
        {(rows) => {
          const unsaved = pending(rows)
          const exact = rows.find((row) => rowKey(row) === exactKey)
          return (
            <div className="grid gap-6">
              {kinds.map(({ kind, titleKey }) => (
                <section
                  aria-labelledby={`quality-sizes-${kind}`}
                  className="grid gap-2"
                  key={kind}
                >
                  <h2 className="text-title" id={`quality-sizes-${kind}`}>
                    {t(titleKey)}
                  </h2>
                  <ul
                    aria-labelledby={`quality-sizes-${kind}`}
                    className="grid divide-y divide-border border-y border-border"
                    data-testid={`quality-sizes-${kind}`}
                  >
                    {rows
                      .filter((row) => row.kind === kind)
                      .map((row) => (
                        <QualityRow key={rowKey(row)} row={row} view={view} />
                      ))}
                  </ul>
                </section>
              ))}
              {unsaved.length === 0 ? null : (
                <SaveBar
                  count={unsaved.length}
                  isBlocked={reset.isPending || resetAll.isPending}
                  onDiscard={() => {
                    save.reset()
                    setHeld(new Map())
                  }}
                  onSave={() => {
                    const sent = unsaved.map(({ row, value }) => ({
                      definition: row.definition,
                      kind: row.kind,
                      ...value,
                    }))
                    save.mutate(sent, {
                      // Drop only what was sent and is still held as sent.
                      onSuccess: () =>
                        setHeld((current) => {
                          const updated = new Map(current)
                          for (const entry of sent) {
                            const value = updated.get(rowKey(entry))
                            if (value !== undefined && same(value, entry))
                              updated.delete(rowKey(entry))
                          }
                          return updated
                        }),
                    })
                  }}
                  save={save}
                />
              )}
              {exact === undefined ? null : (
                <SizeEditor
                  initial={view.current(exact)}
                  key={rowKey(exact)}
                  kindLabel={kindLabel(t, exact.kind)}
                  name={name(exact.definition)}
                  onApply={(next) => {
                    hold(exact, next)
                    setExactKey(null)
                  }}
                  onDone={() => setExactKey(null)}
                />
              )}
            </div>
          )
        }}
      </ReadState>
      {confirming === null ? null : (
        <ConfirmAction
          confirmLabel={t('qualitySizes.reset')}
          isOpen
          onConfirm={() => resetStored(confirming)}
          onOpenChange={(open) => {
            if (!open) setConfirming(null)
          }}
          tone="critical"
          question={t('qualitySizes.reset.question', {
            quality: name(confirming.definition),
            range: phrase(t, formatNumber, defaults(confirming)),
          })}
        >
          <p className="text-body text-fg-secondary">{t('qualitySizes.reset.consequence')}</p>
        </ConfirmAction>
      )}
      {waiting ? (
        <ModalDialog
          isOpen
          onOpenChange={(open) => {
            if (!open) leaving.reset()
          }}
          title={t('qualitySizes.leave.saving')}
        >
          <div className="grid gap-5">
            <p className="text-body text-fg-secondary">
              {t('qualitySizes.leave.saving.consequence')}
            </p>
            <div className="flex flex-wrap justify-end gap-2">
              <Button autoFocus onPress={() => leaving.reset()} variant="ghost">
                {t('qualitySizes.leave.stay')}
              </Button>
            </div>
          </div>
        </ModalDialog>
      ) : null}
      {leaving.status === 'blocked' && !waiting && !saved ? (
        <ModalDialog
          isOpen
          onOpenChange={(open) => {
            if (!open) leaving.reset()
          }}
          title={t('qualitySizes.leave.question', { count: unsavedCount })}
        >
          <div className="grid gap-5">
            <p className="text-body text-fg-secondary">{t('qualitySizes.leave.consequence')}</p>
            <div className="flex flex-wrap justify-end gap-2">
              <Button autoFocus onPress={() => leaving.reset()} variant="ghost">
                {t('qualitySizes.leave.stay')}
              </Button>
              <Button onPress={() => leaving.proceed()} variant="critical">
                {t('qualitySizes.leave.confirm')}
              </Button>
            </div>
          </div>
        </ModalDialog>
      ) : null}
    </SettingsListSection>
  )
}

function SaveBar({
  count,
  isBlocked,
  onDiscard,
  onSave,
  save,
}: Readonly<{
  count: number
  /** Another write is out (a reset); saving now could race it. */
  isBlocked: boolean
  onDiscard: () => void
  onSave: () => void
  save: ReturnType<typeof useSaveQualitySizes>
}>) {
  const t = useTranslate()
  return (
    <div
      className="sticky bottom-0 z-10 -mx-panel -mb-panel grid gap-2 rounded-b-lg border-t border-border bg-surface-raised px-panel py-3"
      data-testid="quality-sizes-save"
    >
      <WriteState
        error={save.error}
        failedTitle={t('qualitySizes.save.failed')}
        isPending={save.isPending}
        onDismiss={() => save.reset()}
        subject={t('qualitySizes.save.subject')}
      />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-body-sm text-fg-secondary" role="status">
          {t('qualitySizes.unsaved', { count })}
        </p>
        <div className="flex flex-wrap gap-2">
          <Button isDisabled={save.isPending} onPress={onDiscard} variant="ghost">
            {t('qualitySizes.discard')}
          </Button>
          <Button
            isDisabled={isBlocked}
            isPending={save.isPending}
            onPress={onSave}
            variant="primary"
          >
            {t('qualitySizes.save')}
          </Button>
        </div>
      </div>
    </div>
  )
}

function kindLabel(t: Translate, kind: string): string {
  const known = kinds.find((entry) => entry.kind === kind)
  return known === undefined ? kind : t(known.titleKey)
}

type RowView = {
  t: Translate
  formatNumber: NumberFormat
  canManage: boolean
  /** A save or reset is out; sliders and menus wait for its answer. */
  isWriting: boolean
  name: (id: string) => string
  current: (row: QualitySizeRow) => Limits
  isHeld: (row: QualitySizeRow) => boolean
  onChange: (row: QualitySizeRow, next: Limits) => void
  onExact: (row: QualitySizeRow) => void
  onReset: (row: QualitySizeRow) => void
  /** The reset write, when it is this row's. */
  resetState: (row: QualitySizeRow) => ReturnType<typeof useResetQualitySize> | null
}

/** MB per minute, as precise as the host stores it. */
function perMinute(format: NumberFormat, size: number): string {
  return format(size, { maximumFractionDigits: 2 })
}

/**
 * GB per hour for the same rate: MB/min × 60 ÷ 1024, binary units as the host
 * measures releases. Approximate by nature, so one decimal (two below 1 GB).
 */
function perHour(format: NumberFormat, size: number): string {
  const hourly = (size * 60) / 1024
  return format(hourly, { maximumFractionDigits: hourly < 1 ? 2 : 1 })
}

/** One value's readout: the rate and about how much an hour of runtime is. */
function Readout({
  align = 'start',
  hourly,
  size,
}: Readonly<{ size: string; hourly: string; align?: 'start' | 'center' | 'end' }>) {
  const aligned = {
    center: 'justify-center text-center',
    end: 'justify-end text-end',
    start: '',
  }[align]
  return (
    <span className={`flex flex-wrap gap-x-1.5 ${aligned}`.trimEnd()}>
      <span className="text-fg">{size}</span>
      <span className="text-fg-muted">{hourly}</span>
    </span>
  )
}

/**
 * One quality: its name, then the slider across the remaining width with the
 * two ends and the preferred size read out above it, then the ⋮ menu. Below 48rem the slider takes
 * a line of its own under the name, at full width.
 */
function QualityRow({ row, view }: Readonly<{ row: QualitySizeRow; view: RowView }>) {
  const { formatNumber, t } = view
  // While a thumb is dragged the range lives here, so each pointer move
  // re-renders this row alone; the page holds it once the thumb comes to
  // rest. Held at page level, every move re-rendered every row's slider,
  // menu and readouts, and the drag trailed the pointer visibly.
  const [dragged, setDragged] = useState<Limits | null>(null)
  const settled = view.current(row)
  const value = dragged ?? settled
  const quality = view.name(row.definition)
  const resetting = view.resetState(row)
  // Stored is not enough: a full Sonarr or Recyclarr sync stores every row,
  // most of them at the default.
  const changed = row.configured && !same(limits(row), defaults(row))
  // A stored row equal to the default can still be forgotten; only a row
  // that is neither stored nor held has nothing to reset.
  const atDefault = !row.configured && !view.isHeld(row)
  const ends = {
    hourly: (size: number) => t('qualitySizes.perHour', { size: perHour(formatNumber, size) }),
    size: (size: number) => t('qualitySizes.perMinute', { size: perMinute(formatNumber, size) }),
  }
  return (
    <li className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 py-row md:grid-cols-[minmax(8rem,13rem)_minmax(0,1fr)_auto]">
      <div className="col-start-1 row-start-1 flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
        <span className="min-w-0 text-body font-medium break-words text-fg">{quality}</span>
        {changed ? <Badge tone="accent">{t('qualitySizes.state.changed')}</Badge> : null}
      </div>
      <div className="col-span-2 col-start-1 row-start-2 grid min-w-0 gap-0.5 md:col-span-1 md:col-start-2 md:row-start-1">
        <div className="grid grid-cols-[1fr_auto_1fr] gap-2 text-body-sm whitespace-nowrap tabular-nums md:grid-cols-3 md:gap-3">
          {value.minimum === 0 ? (
            <span className="text-fg-muted">{t('qualitySizes.noMinimum')}</span>
          ) : (
            <Readout hourly={ends.hourly(value.minimum)} size={ends.size(value.minimum)} />
          )}
          {value.preferred === null ? (
            <span className="text-center text-fg-muted">{t('qualitySizes.preferLargest')}</span>
          ) : (
            <Readout
              align="center"
              hourly={ends.hourly(value.preferred)}
              size={t('qualitySizes.preferredValue', {
                size: perMinute(formatNumber, value.preferred),
              })}
            />
          )}
          {value.maximum === null ? (
            <span className="text-end text-fg-muted">{t('qualitySizes.unlimited')}</span>
          ) : (
            <Readout
              align="end"
              hourly={ends.hourly(value.maximum)}
              size={ends.size(value.maximum)}
            />
          )}
        </div>
        <RangeSlider
          isDisabled={!view.canManage || view.isWriting}
          label={quality}
          maxValue={STEPS}
          onChange={(positions) => setDragged(moved(value, limits(row), positions))}
          onChangeEnd={(positions) => {
            setDragged(null)
            view.onChange(row, moved(value, limits(row), positions))
          }}
          ringThumbs={[1]}
          thumbLabels={[
            t('qualitySizes.thumb.minimum'),
            t('qualitySizes.thumb.preferred'),
            t('qualitySizes.thumb.maximum'),
          ]}
          value={[
            sizePosition(value.minimum),
            preferredPosition(value),
            sizePosition(value.maximum),
          ]}
          valueText={(index) => {
            const size = [value.minimum, value.preferred, value.maximum][index] ?? null
            return size === null
              ? t(index === 1 ? 'qualitySizes.preferLargest' : 'qualitySizes.unlimited')
              : t('qualitySizes.thumb.value', {
                  hourly: perHour(formatNumber, size),
                  size: perMinute(formatNumber, size),
                })
          }}
        />
      </div>
      {view.canManage ? (
        <div className="col-start-2 row-start-1 md:col-start-3">
          <RowActions
            more={{
              actions: [
                {
                  icon: 'edit',
                  id: 'exact',
                  isDisabled: view.isWriting,
                  label: t('qualitySizes.exact'),
                  onAction: () => view.onExact(row),
                },
                {
                  // Always offered, so a reader learns where it lives; at the
                  // default already it stays, disabled, and says why.
                  description: atDefault ? t('qualitySizes.reset.atDefault') : undefined,
                  icon: 'retry',
                  id: 'reset',
                  isDisabled: atDefault || view.isWriting,
                  label: t('qualitySizes.reset'),
                  onAction: () => view.onReset(row),
                  // Forgetting stored values is destructive and confirmed.
                  tone: row.configured ? 'critical' : undefined,
                },
              ],
              label: t('qualitySizes.more', { quality }),
              tooltip: t('qualitySizes.more.tooltip'),
            }}
          />
        </div>
      ) : null}
      {resetting === null ? null : (
        <div className="col-span-full">
          <WriteState
            error={resetting.error}
            about={quality}
            failedTitle={t('qualitySizes.reset.failed')}
            floating
            isPending={resetting.isPending}
            onDismiss={() => resetting.reset()}
            subject={t('qualitySizes.reset.subject')}
          />
        </div>
      )}
    </li>
  )
}

/**
 * A decimal a person typed, or undefined when it is not one. Either decimal
 * separator is accepted ("2,5" and "2.5"), and a leading one (".5").
 */
function parsed(text: string): number | undefined {
  const trimmed = text.trim()
  if (!/^(\d+([.,]\d+)?|[.,]\d+)$/.test(trimmed)) return undefined
  return Number(trimmed.replace(',', '.'))
}

/** Exact values for one quality, held with the slider edits until Save changes. */
function SizeEditor({
  initial,
  kindLabel,
  name,
  onApply,
  onDone,
}: Readonly<{
  initial: Limits
  kindLabel: string
  name: string
  onApply: (next: Limits) => void
  onDone: () => void
}>) {
  const t = useTranslate()
  const [minimum, setMinimum] = useState(String(initial.minimum))
  const [maximum, setMaximum] = useState(initial.maximum === null ? '' : String(initial.maximum))
  const [preferred, setPreferred] = useState(
    initial.preferred === null ? '' : String(initial.preferred),
  )
  const low = parsed(minimum)
  const high = maximum.trim() === '' ? null : parsed(maximum)
  const middle = preferred.trim() === '' ? null : parsed(preferred)
  const minimumError = low === undefined ? t('qualitySizes.error.number') : undefined
  const maximumError =
    high === undefined
      ? t('qualitySizes.error.number')
      : high !== null && low !== undefined && high < low
        ? t('qualitySizes.error.order')
        : undefined
  const preferredError =
    middle === undefined
      ? t('qualitySizes.error.number')
      : middle !== null &&
          ((low !== undefined && middle < low) ||
            (high !== undefined && high !== null && high !== 0 && middle > high))
        ? t('qualitySizes.error.preferred')
        : undefined
  const valid =
    minimumError === undefined && maximumError === undefined && preferredError === undefined

  return (
    <ModalDialog
      description={t('qualitySizes.editor.description')}
      isOpen
      onOpenChange={(open) => {
        if (!open) onDone()
      }}
      title={t('qualitySizes.editor.title', { kind: kindLabel, quality: name })}
    >
      <form
        className="grid gap-4"
        onSubmit={(event) => {
          event.preventDefault()
          if (!valid || low === undefined || high === undefined || middle === undefined) return
          onApply({ maximum: high === 0 ? null : high, minimum: low, preferred: middle })
        }}
      >
        <TextField
          description={t('qualitySizes.minimum.description')}
          errorMessage={minimumError}
          inputMode="decimal"
          isInvalid={minimumError !== undefined}
          label={t('qualitySizes.minimum')}
          onChange={setMinimum}
          value={minimum}
        />
        <TextField
          description={t('qualitySizes.maximum.description')}
          errorMessage={maximumError}
          inputMode="decimal"
          isInvalid={maximumError !== undefined}
          label={t('qualitySizes.maximum')}
          onChange={setMaximum}
          value={maximum}
        />
        <TextField
          description={t('qualitySizes.preferred.description')}
          errorMessage={preferredError}
          inputMode="decimal"
          isInvalid={preferredError !== undefined}
          label={t('qualitySizes.preferred')}
          onChange={setPreferred}
          value={preferred}
        />
        <ModalFooter>
          <Button isDisabled={!valid} type="submit" variant="primary">
            {t('qualitySizes.apply')}
          </Button>
          <Button
            onPress={() => {
              setMinimum('0')
              setMaximum('')
              setPreferred('')
            }}
            variant="secondary"
          >
            {t('qualitySizes.disable')}
          </Button>
          <Button onPress={onDone} variant="ghost">
            {t('action.cancel')}
          </Button>
        </ModalFooter>
      </form>
    </ModalDialog>
  )
}
