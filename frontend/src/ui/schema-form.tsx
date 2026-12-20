import { useId, useState, type ReactNode } from 'react'

import { useTranslate, type Translate } from '../i18n/i18n-context'
import { Checkbox } from './checkbox'
import { TextField } from './field'
import { Select } from './select'

/**
 * A form drawn from a JSON Schema (2020-12) object (ADR-0065).
 *
 * The control for each property follows from the property's own shape, so a
 * schema this client has never seen is still a form: nothing here knows what
 * any particular setting is.
 *
 * | Shape                              | Control                         |
 * | ---------------------------------- | ------------------------------- |
 * | `oneOf` of `const`/`title`, `enum` | select                          |
 * | `writeOnly`                        | password, or `widgets.writeOnly`|
 * | `type: boolean`                    | checkbox                        |
 * | `type: integer` / `number`         | numeric text, kept as a number  |
 * | `type: string`                     | text (`format: uri` as a URL)   |
 *
 * `title`, `description`, `examples` and `default` become the label, help,
 * placeholder and "leave blank" hint. Any other shape — a nested object, an
 * array, a composition — is named as not editable here rather than guessed
 * at, and is left to the host to judge.
 *
 * The value holds only what has been given: a blank control removes its key,
 * so "left blank" and "typed nothing" are the same thing to whoever reads it.
 * A stored value arrives as text (the host stores configuration as text);
 * `seedSchemaValue` reads it as the property's type.
 */
export type JsonSchema = { readonly [keyword: string]: unknown }
export type SchemaValue = { readonly [name: string]: unknown }

export type SchemaWidgetProps = {
  /** The property's name in the schema and in the value. */
  name: string
  schema: JsonSchema
  label: string
  description: string | undefined
  isRequired: boolean
  /**
   * A write is out: text stays focusable but read-only, since Enter in it is
   * what submitted; choices and switches wait disabled.
   */
  isPending: boolean
  error: string | undefined
  value: unknown
  onChange: (value: unknown) => void
}

export type SchemaFormProps = {
  schema: JsonSchema
  value: SchemaValue
  onChange: (value: SchemaValue) => void
  isPending?: boolean
  /** Errors are said once a person has tried to submit, not while typing. */
  showErrors?: boolean
  /** Names a caller counts as given although they hold no value (a kept secret). */
  satisfied?: ReadonlySet<string>
  /** Words for a property that declares no `title`. */
  labelFor?: (name: string) => string
  /** Replaces the control for a shape; the only one a caller needs today. */
  widgets?: { writeOnly?: (props: SchemaWidgetProps) => ReactNode }
}

export function SchemaForm({
  isPending = false,
  labelFor,
  onChange,
  satisfied,
  schema,
  showErrors = false,
  value,
  widgets,
}: SchemaFormProps) {
  const t = useTranslate()
  const problems = showErrors
    ? schemaProblems(t, schema, value, satisfied)
    : new Map<string, string>()
  const required = new Set(strings(schema['required']))
  return (
    <div className="grid gap-3">
      {properties(schema).map(([name, property]) => (
        <Property
          error={problems.get(name)}
          isPending={isPending}
          isRequired={required.has(name)}
          key={name}
          label={text(property['title']) ?? labelFor?.(name) ?? name}
          name={name}
          onChange={(next) => {
            const updated: Record<string, unknown> = { ...value }
            if (next === undefined) delete updated[name]
            else updated[name] = next
            onChange(updated)
          }}
          schema={property}
          value={value[name]}
          widgets={widgets}
        />
      ))}
    </div>
  )
}

/** How a property is drawn; `null` for a shape this form does not draw. */
type Shape = 'choice' | 'secret' | 'boolean' | 'number' | 'text'

function shapeOf(schema: JsonSchema): Shape | null {
  if (choicesOf(schema) !== null) return 'choice'
  const type = schema['type']
  if (type === 'string' || (type === undefined && !composed(schema))) {
    return schema['writeOnly'] === true ? 'secret' : 'text'
  }
  if (type === 'boolean') return 'boolean'
  if (type === 'integer' || type === 'number') return 'number'
  return null
}

function composed(schema: JsonSchema): boolean {
  return ['$ref', 'allOf', 'anyOf', 'oneOf', 'not', 'if', 'const', 'properties', 'items'].some(
    (keyword) => keyword in schema,
  )
}

function Property({
  widgets,
  ...props
}: Omit<SchemaWidgetProps, 'description'> & { widgets: SchemaFormProps['widgets'] }) {
  const t = useTranslate()
  const describedBy = useId()
  const widget: SchemaWidgetProps = {
    ...props,
    description: hint(t, props.schema, props.isRequired),
  }
  switch (shapeOf(props.schema)) {
    case 'choice':
      return <ChoiceField {...widget} choices={choicesOf(props.schema) ?? []} />
    case 'secret':
      return widgets?.writeOnly === undefined ? (
        <TextInput {...widget} />
      ) : (
        widgets.writeOnly(widget)
      )
    case 'boolean':
      return (
        <div className="grid gap-1">
          <Checkbox
            {...(widget.description === undefined ? {} : { 'aria-describedby': describedBy })}
            isDisabled={props.isPending}
            isSelected={
              props.value === undefined ? props.schema['default'] === true : props.value === true
            }
            label={props.label}
            onChange={props.onChange}
          />
          {widget.description === undefined ? null : (
            <p className="text-body-sm text-fg-muted" id={describedBy}>
              {widget.description}
            </p>
          )}
        </div>
      )
    case 'number':
      return <NumberInput {...widget} />
    case 'text':
      return <TextInput {...widget} />
    case null:
      return (
        <p className="text-body-sm text-fg-muted">
          {t('schemaForm.unsupported', { label: props.label })}
        </p>
      )
  }
}

/** A text control for a string property: blank removes the value. */
export function TextInput(props: SchemaWidgetProps & { type?: 'password' | 'text' | 'url' }) {
  const t = useTranslate()
  const { schema } = props
  const type =
    props.type ??
    (schema['writeOnly'] === true ? 'password' : schema['format'] === 'uri' ? 'url' : 'text')
  return (
    <TextField
      description={props.description}
      errorMessage={props.error}
      isInvalid={props.error !== undefined}
      isReadOnly={props.isPending}
      label={props.label}
      onChange={(entered) => props.onChange(entered === '' ? undefined : entered)}
      placeholder={example(t, schema)}
      type={type}
      // The form says its own problems; the browser's untranslated bubble
      // must not stop a submit first.
      validationBehavior="aria"
      value={typeof props.value === 'string' ? props.value : ''}
    />
  )
}

const DECIMAL = /^-?\d+(\.\d+)?([eE][+-]?\d+)?$/
const INTEGER = /^-?\d+$/

/**
 * A numeric property. The text is the person's: it is kept as typed, so "1."
 * on its way to "1.5" stays on screen, and the value is the number it reads
 * as — or, while it reads as none, the text, which the form reports.
 */
function formatNumber(value: unknown): string {
  return typeof value === 'number' || typeof value === 'string' ? String(value) : ''
}

function NumberInput(props: SchemaWidgetProps) {
  const t = useTranslate()
  const [typed, setTyped] = useState(() => formatNumber(props.value))
  const [lastValue, setLastValue] = useState<unknown>(props.value)
  if (!Object.is(props.value, lastValue)) {
    setLastValue(props.value)
    if (!Object.is(parseNumber(props.schema, typed), props.value)) {
      setTyped(formatNumber(props.value))
    }
  }
  return (
    <TextField
      className="max-w-48"
      description={props.description}
      errorMessage={props.error}
      inputMode={props.schema['type'] === 'integer' ? 'numeric' : 'decimal'}
      isInvalid={props.error !== undefined}
      isReadOnly={props.isPending}
      label={props.label}
      onChange={(entered) => {
        setTyped(entered)
        props.onChange(parseNumber(props.schema, entered))
      }}
      placeholder={example(t, props.schema)}
      validationBehavior="aria"
      value={typed}
    />
  )
}

/** The number some text reads as for this property, the text if none, or blank. */
function parseNumber(schema: JsonSchema, entered: string): unknown {
  const trimmed = entered.trim()
  if (trimmed === '') return undefined
  const pattern = schema['type'] === 'integer' ? INTEGER : DECIMAL
  return pattern.test(trimmed) ? Number(trimmed) : entered
}

function ChoiceField({
  choices,
  ...props
}: SchemaWidgetProps & { choices: readonly { value: string; label: string }[] }) {
  const shown = typeof props.value === 'string' ? props.value : ''
  // A value stored before the list existed still reads as itself rather than
  // as an empty select that hides what will be sent.
  const options =
    choices.some((choice) => choice.value === shown) || shown === ''
      ? choices
      : [...choices, { label: shown, value: shown }]
  return (
    <Select
      description={props.description}
      errorMessage={props.error}
      isDisabled={props.isPending}
      label={props.label}
      onChange={props.onChange}
      options={options.map((choice) => ({ id: choice.value, label: choice.label }))}
      value={shown}
    />
  )
}

/**
 * Every problem with a value, by property name, in words. A caller refuses to
 * submit while this is not empty; the form says each one beside its control.
 * A shape the form does not draw is not judged here: nobody could fix it in
 * this form, so the host's refusal is the one that names it.
 */
export function schemaProblems(
  t: Translate,
  schema: JsonSchema,
  value: SchemaValue,
  satisfied: ReadonlySet<string> = new Set(),
): Map<string, string> {
  const problems = new Map<string, string>()
  const required = new Set(strings(schema['required']))
  for (const [name, property] of properties(schema)) {
    if (shapeOf(property) === null) continue
    const given = value[name]
    const blank = given === undefined || (typeof given === 'string' && given.trim() === '')
    if (blank) {
      if (required.has(name) && !satisfied.has(name)) problems.set(name, t('schemaForm.required'))
      continue
    }
    const problem = valueProblem(t, property, given)
    if (problem !== undefined) problems.set(name, problem)
  }
  return problems
}

function valueProblem(t: Translate, schema: JsonSchema, value: unknown): string | undefined {
  const type = schema['type']
  if (type === 'integer' || type === 'number') {
    if (typeof value !== 'number') {
      return t(type === 'integer' ? 'schemaForm.integer' : 'schemaForm.number')
    }
    const minimum = schema['minimum']
    const maximum = schema['maximum']
    if (typeof minimum === 'number' && value < minimum) {
      return t('schemaForm.minimum', { value: minimum })
    }
    if (typeof maximum === 'number' && value > maximum) {
      return t('schemaForm.maximum', { value: maximum })
    }
    return undefined
  }
  if (typeof value === 'string') {
    const minLength = schema['minLength']
    if (typeof minLength === 'number' && value.length < minLength) {
      return t('schemaForm.minLength', { value: minLength })
    }
    const pattern = schema['pattern']
    if (typeof pattern === 'string' && !matches(pattern, value)) return t('schemaForm.pattern')
  }
  return undefined
}

/**
 * The form's starting value from what was stored. Only declared properties are
 * kept — a field the schema no longer declares has no control to fix it, and
 * the host would refuse it. Stored text is read as the property's type, and a
 * closed property with nothing stored starts on its default or first choice,
 * since it always shows one; an open one stays blank so leaving it blank
 * keeps the owner's default. With `isNew`, a property starts on the value its
 * owner suggests; on an edit, blank is what the person left.
 */
export function seedSchemaValue(
  schema: JsonSchema,
  stored: SchemaValue,
  isNew = false,
): SchemaValue {
  const seeded: Record<string, unknown> = {}
  for (const [name, property] of properties(schema)) {
    const given = stored[name]
    if (given !== undefined) {
      seeded[name] = typed(property, given)
      continue
    }
    const suggested = isNew ? text(property['suggested']) : null
    if (suggested !== null) {
      seeded[name] = suggested
      continue
    }
    const choices = choicesOf(property)
    if (choices === null) continue
    const initial = text(property['default']) ?? choices[0]?.value
    if (initial !== undefined) seeded[name] = initial
  }
  return seeded
}

function typed(schema: JsonSchema, value: unknown): unknown {
  if (typeof value !== 'string') return value
  const type = schema['type']
  if (type === 'integer' || type === 'number') return parseNumber(schema, value)
  if (type === 'boolean' && (value === 'true' || value === 'false')) return value === 'true'
  return value
}

function properties(schema: JsonSchema): [string, JsonSchema][] {
  return Object.entries(record(schema['properties']) ?? {}).map(([name, raw]) => [
    name,
    record(raw) ?? {},
  ])
}

/** The property's own help, then what leaving it blank does. */
function hint(t: Translate, schema: JsonSchema, isRequired: boolean): string | undefined {
  const parts: string[] = []
  const help = text(schema['description'])
  if (help !== null) parts.push(help)
  const shape = shapeOf(schema)
  if (!isRequired && shape !== 'choice' && shape !== 'boolean' && shape !== null) {
    const fallback = schema['default']
    parts.push(
      fallback === undefined
        ? t('schemaForm.optional')
        : t('schemaForm.default', { value: shownDefault(fallback) }),
    )
  }
  return parts.length === 0 ? undefined : parts.join(' ')
}

function shownDefault(value: unknown): string {
  return typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean'
    ? String(value)
    : JSON.stringify(value)
}

/** A closed property's choices; `null` when it is not one this form can offer. */
function choicesOf(schema: JsonSchema): { value: string; label: string }[] | null {
  const choices = Array.isArray(schema['oneOf'])
    ? schema['oneOf'].flatMap((entry) => {
        const choice = record(entry)
        const constant = choice?.['const']
        return typeof constant === 'string'
          ? [{ label: text(choice?.['title']) ?? constant, value: constant }]
          : []
      })
    : Array.isArray(schema['enum'])
      ? strings(schema['enum']).map((value) => ({ label: value, value }))
      : []
  return choices.length === 0 ? null : choices
}

/** Marked as an example, so an empty control never reads as already filled. */
function example(t: Translate, schema: JsonSchema): string | undefined {
  const first: unknown = Array.isArray(schema['examples']) ? schema['examples'][0] : undefined
  return typeof first === 'string' || typeof first === 'number'
    ? t('schemaForm.example', { value: String(first) })
    : undefined
}

const compiled = new Map<string, RegExp | null>()

function matches(pattern: string, value: string): boolean {
  let expression = compiled.get(pattern)
  if (expression === undefined) {
    try {
      expression = new RegExp(pattern, 'u')
    } catch {
      // A pattern this engine cannot read is the host's to enforce.
      expression = null
    }
    compiled.set(pattern, expression)
  }
  return expression === null || expression.test(value)
}

function record(value: unknown): { readonly [key: string]: unknown } | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as { readonly [key: string]: unknown })
    : null
}

function text(value: unknown): string | null {
  return typeof value === 'string' ? value : null
}

function strings(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((entry): entry is string => typeof entry === 'string')
    : []
}
