import { useQuery } from '@tanstack/react-query'
import { useId, useState } from 'react'

import {
  namingQuery,
  usePreviewNaming,
  useSaveNaming,
  type NamingPreview,
  type NamingScheme,
} from '../api/naming'
import type { NamingExampleResponse, NamingFieldResponse } from '../api/generated/types.gen'
import type { MessageKey } from '../i18n/catalog'
import { useI18n, useTranslate, type Translate } from '../i18n/i18n-context'
import { usePermission } from '../shell/permissions'
import { Button, Disclosure, Select, TextField } from '../ui'
import { ReadState } from './read-state'
import { SettingsListSection } from './settings-layout'
import { WriteState } from './write-state'

/** Owner and setting words the host sends as keys; the page owns their labels. */
const schemeTitles: Readonly<Record<string, MessageKey>> = {
  audiobook: 'naming.scheme.audiobook',
  movie: 'naming.scheme.movie',
  tv: 'naming.scheme.tv',
}

const fieldLabels: Readonly<Record<string, MessageKey>> = {
  anime_episode: 'naming.field.anime_episode',
  author_folder: 'naming.field.author_folder',
  book_folder: 'naming.field.book_folder',
  part_file: 'naming.field.part_file',
  series_book_folder: 'naming.field.series_book_folder',
  single_file: 'naming.field.single_file',
  colon_replacement: 'naming.field.colon_replacement',
  daily_episode: 'naming.field.daily_episode',
  movie_file: 'naming.field.movie_file',
  movie_folder: 'naming.field.movie_folder',
  multi_episode_style: 'naming.field.multi_episode_style',
  replace_illegal_characters: 'naming.field.replace_illegal_characters',
  season_folder: 'naming.field.season_folder',
  series_folder: 'naming.field.series_folder',
  specials_folder: 'naming.field.specials_folder',
  standard_episode: 'naming.field.standard_episode',
}

const exampleLabels: Readonly<Record<string, MessageKey>> = {
  anime_episode: 'naming.example.anime_episode',
  anime_multi_episode: 'naming.example.anime_multi_episode',
  book_folder: 'naming.example.book_folder',
  part_file: 'naming.example.part_file',
  series_book_folder: 'naming.example.series_book_folder',
  single_file: 'naming.example.single_file',
  daily_episode: 'naming.example.daily_episode',
  episode: 'naming.example.episode',
  movie: 'naming.example.movie',
  movie_edition: 'naming.example.movie_edition',
  movie_folder: 'naming.example.movie_folder',
  multi_episode: 'naming.example.multi_episode',
  series_folder: 'naming.example.series_folder',
  special_episode: 'naming.example.special_episode',
}

const choiceLabels: Readonly<Record<string, MessageKey>> = {
  dash: 'naming.choice.dash',
  delete: 'naming.choice.delete',
  duplicate: 'naming.style.duplicate',
  extend: 'naming.style.extend',
  prefixed_range: 'naming.style.prefixed_range',
  range: 'naming.style.range',
  repeat: 'naming.style.repeat',
  scene: 'naming.style.scene',
  smart: 'naming.choice.smart',
  space_dash: 'naming.choice.space_dash',
  space_dash_space: 'naming.choice.space_dash_space',
  no: 'naming.choice.no',
  yes: 'naming.choice.yes',
}

/**
 * The page's word for a host key. A key this page has no word for yet (a
 * newer media module's) is named by its place in the list rather than shown
 * as the host's identifier, so two of them stay apart.
 */
function label(
  t: Translate,
  labels: Readonly<Record<string, MessageKey>>,
  key: string,
  other: { message: MessageKey; number: number },
): string {
  const message = labels[key]
  return message === undefined ? t(other.message, { number: other.number }) : t(message)
}

function saved(scheme: NamingScheme): Record<string, string> {
  return Object.fromEntries(scheme.fields.map((field) => [field.key, field.value]))
}

/**
 * How future target folders and imported files are named.
 *
 * Every rule about what a template may say lives on the host, per media module;
 * this page renders the fields a scheme declares and asks the host to preview a
 * draft before saving it, so a refusal names the field to fix rather than
 * arriving as one failed save. Saving never moves or renames what is already
 * on disk, and the page says so where the save button is.
 */
export function NamingPage() {
  const t = useTranslate()
  const query = useQuery(namingQuery())
  return (
    <SettingsListSection description={t('naming.description')} title={t('naming.title')}>
      <ReadState
        data={query.data}
        error={query.error}
        isPending={query.isPending}
        onRetry={() => void query.refetch()}
        subject={t('naming.pending')}
      >
        {(schemes) => (
          <div className="grid gap-4">
            {schemes.map((scheme, index) => (
              <SchemeEditor key={scheme.owner} number={index + 1} scheme={scheme} />
            ))}
          </div>
        )}
      </ReadState>
    </SettingsListSection>
  )
}

function SchemeEditor({ number, scheme }: Readonly<{ number: number; scheme: NamingScheme }>) {
  const t = useTranslate()
  const preview = usePreviewNaming()
  const save = useSaveNaming()
  // Any role may try a template against the examples (the host's preview needs
  // only library.read); only settings.manage stores one.
  const canManage = usePermission('settings.manage')
  const [draft, setDraft] = useState<Record<string, string>>(() => saved(scheme))
  const [checked, setChecked] = useState<NamingPreview | null>(null)
  const [savedNow, setSavedNow] = useState(false)
  const title = label(t, schemeTitles, scheme.owner, { message: 'naming.scheme.other', number })
  const problems = checked?.problems ?? {}
  const changed = scheme.fields.some((field) => draft[field.key] !== field.value)
  const busy = preview.isPending || save.isPending

  const edit = (key: string, value: string) => {
    setDraft((current) => ({ ...current, [key]: value }))
    setChecked(null)
    setSavedNow(false)
  }

  const check = (then?: (result: NamingPreview) => void) =>
    preview.mutate(
      { owner: scheme.owner, values: draft },
      {
        onSuccess: (result) => {
          setChecked(result)
          then?.(result)
        },
      },
    )

  const submit = () =>
    // The host refuses a bad template on save too; previewing first is what
    // turns that refusal into a message on the field it is about.
    check((result) => {
      if (Object.keys(result.problems).length > 0) return
      save.mutate(
        { owner: scheme.owner, values: draft },
        {
          // The draft restarts from what the host stored, not what was typed.
          onSuccess: (stored) => {
            setDraft(saved(stored))
            setChecked(null)
            setSavedNow(true)
          },
        },
      )
    })

  const headingId = useId()
  const examples: readonly NamingExampleResponse[] =
    checked === null ? scheme.examples : checked.examples
  const invalid = Object.keys(problems).length > 0

  return (
    <section
      aria-labelledby={headingId}
      className="grid min-w-0 gap-4 border-t border-border/50 pt-5 first:border-t-0 first:pt-0"
    >
      <div className="grid gap-1">
        <h3 className="text-body font-semibold text-fg" id={headingId}>
          {title}
        </h3>
        <p className="max-w-prose text-body-sm text-fg-muted">{t('naming.scheme.description')}</p>
      </div>
      <form
        aria-label={t('naming.form.label', { scheme: title })}
        className="grid gap-4"
        onSubmit={(event) => {
          event.preventDefault()
          // A field stays focusable while a write is out, so a second
          // Enter must not send a second one.
          if (busy) return
          // Enter in a field previews for a role that cannot store the result.
          if (canManage) {
            if (changed) submit()
          } else {
            check()
          }
        }}
      >
        <div className="grid gap-4 lg:grid-cols-2">
          {scheme.fields.map((field, index) => (
            <NamingFieldInput
              field={field}
              isPending={busy}
              key={field.key}
              number={index + 1}
              onChange={(value) => edit(field.key, value)}
              problem={problems[field.key]}
              value={draft[field.key] ?? field.value}
            />
          ))}
        </div>
        <Tokens fields={scheme.fields} />
        <div className="flex flex-wrap items-center gap-2">
          {canManage ? (
            <Button isDisabled={!changed} isPending={busy} type="submit" variant="primary">
              {t('naming.save')}
            </Button>
          ) : null}
          <Button
            isDisabled={save.isPending}
            isPending={preview.isPending}
            onPress={() => check()}
            variant="secondary"
          >
            {t('naming.preview')}
          </Button>
          {canManage ? (
            <Button
              isDisabled={busy}
              onPress={() => {
                setDraft(
                  Object.fromEntries(scheme.fields.map((field) => [field.key, field.default])),
                )
                setChecked(null)
                setSavedNow(false)
              }}
              variant="ghost"
            >
              {t('naming.defaults')}
            </Button>
          ) : null}
        </div>
        <p className="text-body-sm text-fg-muted">{t('naming.futureOnly')}</p>
        <WriteState
          error={preview.error}
          failedTitle={t('naming.preview.failed')}
          isPending={preview.isPending}
          onDismiss={() => preview.reset()}
          subject={t('naming.preview.subject')}
        />
        <WriteState
          error={save.error}
          failedTitle={t('naming.save.failed')}
          errorInPlace
          floating
          isPending={save.isPending}
          onDismiss={() => {
            save.reset()
            setSavedNow(false)
          }}
          outcome={savedNow ? t('naming.saved') : null}
          subject={t('naming.save.subject')}
        />
        {invalid ? (
          <p className="text-body-sm text-status-critical" role="alert">
            {t('naming.invalid')}
          </p>
        ) : null}
      </form>
      <Examples
        caption={checked === null ? t('naming.examples.saved') : t('naming.examples.draft')}
        examples={examples}
      />
    </section>
  )
}

function NamingFieldInput({
  field,
  isPending,
  number,
  onChange,
  problem,
  value,
}: Readonly<{
  field: NamingFieldResponse
  isPending: boolean
  number: number
  onChange: (value: string) => void
  problem: string | undefined
  value: string
}>) {
  const t = useTranslate()
  const name = label(t, fieldLabels, field.key, { message: 'naming.field.other', number })
  if (field.role === 'choice') {
    return (
      <Select
        // The problem is the Select's own error message, so it is announced
        // with the field it is about and marks that field invalid.
        errorMessage={problem}
        isDisabled={isPending}
        label={name}
        onChange={onChange}
        options={field.choices.map((choice, index) => ({
          id: choice,
          label: label(t, choiceLabels, choice, {
            message: 'naming.style.other',
            number: index + 1,
          }),
        }))}
        value={value}
      />
    )
  }
  return (
    <TextField
      autoComplete="off"
      errorMessage={problem}
      isInvalid={problem !== undefined}
      // Read-only, not disabled: Enter here submits, and focus stays.
      isReadOnly={isPending}
      label={name}
      onChange={onChange}
      spellCheck="false"
      value={value}
    />
  )
}

/**
 * Every token a template may use, said once.
 *
 * Grouped by the templates that take them, since a folder is named before
 * anything is known of a file. On demand: a template is written once, and the
 * list is longer than the form.
 */
function Tokens({ fields }: Readonly<{ fields: readonly NamingFieldResponse[] }>) {
  const { formatList, t } = useI18n()
  const templates = fields
    .map((field, index) => ({
      name: label(t, fieldLabels, field.key, { message: 'naming.field.other', number: index + 1 }),
      tokens: new Set(field.tokens.map((token) => token.name)),
    }))
    .filter(({ tokens }) => tokens.size > 0)
  const groups = new Map<string, { names: readonly string[]; tokens: string[] }>()
  for (const token of new Set(templates.flatMap(({ tokens }) => [...tokens]))) {
    const names = templates.filter(({ tokens }) => tokens.has(token)).map(({ name }) => name)
    const group = groups.get(names.join('\n'))
    if (group === undefined) groups.set(names.join('\n'), { names, tokens: [token] })
    else group.tokens.push(token)
  }
  if (groups.size === 0) return null
  return (
    <Disclosure label={t('naming.tokens')}>
      <dl className="grid gap-3">
        {[...groups.values()].map(({ names, tokens }) => (
          <div className="grid min-w-0 gap-1" key={names.join('\n')}>
            <dt className="text-label text-fg-secondary">
              {names.length === templates.length && names.length > 1
                ? t('naming.tokens.all')
                : formatList(names)}
            </dt>
            <dd className="m-0">
              <ul className="flex min-w-0 list-none flex-wrap gap-x-3 gap-y-1 p-0 font-mono text-body-sm">
                {tokens.map((token) => (
                  <li key={token}>{`{${token}}`}</li>
                ))}
              </ul>
            </dd>
          </div>
        ))}
      </dl>
    </Disclosure>
  )
}

function Examples({
  caption,
  examples,
}: Readonly<{ caption: string; examples: readonly NamingExampleResponse[] }>) {
  const t = useTranslate()
  return (
    <section aria-label={caption} className="grid gap-2">
      <h3 className="text-label text-fg-secondary">{caption}</h3>
      {examples.length === 0 ? (
        <p className="text-body-sm text-fg-muted">{t('naming.examples.none')}</p>
      ) : (
        <dl className="grid gap-2" data-testid="naming-examples">
          {examples.map((example, index) => (
            <div className="grid min-w-0 gap-0.5" key={example.key}>
              <dt className="text-body-sm text-fg-muted">
                {label(t, exampleLabels, example.key, {
                  message: 'naming.example.other',
                  number: index + 1,
                })}
              </dt>
              <dd className="m-0 min-w-0 font-mono text-body-sm break-all text-fg">
                {example.path}
              </dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  )
}
