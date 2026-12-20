import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { expect, test } from 'vite-plus/test'

import { createI18n } from '../i18n/i18n-context'
import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp } from '../test/render'
import {
  type JsonSchema,
  SchemaForm,
  schemaProblems,
  type SchemaValue,
  seedSchemaValue,
} from './schema-form'

/**
 * The schema form on its own terms: a JSON Schema in, one control per
 * property chosen by the property's shape, and a value holding only what was
 * given. Nothing here is a provider; the providers page owns that journey.
 */
const t = createI18n('en').t

const schema: JsonSchema = {
  $schema: 'https://json-schema.org/draft/2020-12/schema',
  additionalProperties: false,
  properties: {
    host: {
      description: 'Where it answers.',
      examples: ['https://example.test'],
      format: 'uri',
      pattern: '^https?://',
      title: 'Host',
      type: 'string',
    },
    retries: { default: 3, maximum: 5, minimum: 0, title: 'Retries', type: 'integer' },
    ratio: { title: 'Ratio', type: 'number' },
    verify: {
      default: true,
      description: 'Refuse a certificate nobody vouches for.',
      title: 'Verify certificates',
      type: 'boolean',
    },
    mode: {
      oneOf: [
        { const: 'fast', title: 'Fast' },
        { const: 'safe', title: 'Safe' },
      ],
      title: 'Mode',
    },
    passphrase: { minLength: 8, title: 'Passphrase', type: 'string' },
    // Shapes this form does not draw: named, never guessed at or judged.
    proxy: {
      properties: { port: { type: 'integer' } },
      required: ['port'],
      title: 'Proxy',
      type: 'object',
    },
    tags: { items: { type: 'string' }, title: 'Tags', type: 'array' },
    level: { oneOf: [{ const: 1 }, { const: 2 }], title: 'Level' },
    // A property with no title is named by the caller's words.
    api_key: { minLength: 1, type: 'string', writeOnly: true },
  },
  required: ['host', 'mode', 'api_key', 'proxy'],
  type: 'object',
}

function Harness({
  initial = {},
  showErrors = false,
}: Readonly<{ initial?: SchemaValue; showErrors?: boolean }>) {
  const [value, setValue] = useState<SchemaValue>(() => seedSchemaValue(schema, initial))
  return (
    <>
      <SchemaForm
        labelFor={(name) => (name === 'api_key' ? 'API key' : name)}
        onChange={setValue}
        schema={schema}
        showErrors={showErrors}
        value={value}
      />
      <output data-testid="value">{JSON.stringify(value)}</output>
    </>
  )
}

const shown = () => JSON.parse(screen.getByTestId('value').textContent ?? '{}') as unknown

test('each property is drawn by its shape, in the order the schema lists them', async () => {
  const { container } = renderApp(<Harness />)

  const host = await screen.findByRole('textbox', { name: 'Host' })
  expect(host).toHaveAttribute('type', 'url')
  expect(host).toHaveAttribute(
    'placeholder',
    t('schemaForm.example', { value: 'https://example.test' }),
  )
  expect(host).toHaveAccessibleDescription('Where it answers.')
  expect(screen.getByRole('textbox', { name: 'Retries' })).toHaveAccessibleDescription(
    t('schemaForm.default', { value: '3' }),
  )
  const verify = screen.getByRole('checkbox', { name: 'Verify certificates' })
  expect(verify).toBeChecked()
  expect(verify).toHaveAccessibleDescription('Refuse a certificate nobody vouches for.')
  // A closed property always shows one of its values, so it is seeded with it.
  expect(screen.getByRole('button', { name: /Mode/ })).toHaveTextContent('Fast')
  expect(screen.getByLabelText('API key')).toHaveAttribute('type', 'password')
  for (const label of ['Proxy', 'Tags', 'Level']) {
    expect(screen.getByText(t('schemaForm.unsupported', { label }))).toBeInTheDocument()
  }
  expect(screen.queryByRole('textbox', { name: /port/i })).toBeNull()
  expect(shown()).toEqual({ mode: 'fast' })

  await expectNoAccessibilityViolations(container)
})

test('the value holds only what was given, typed as the schema says', async () => {
  const user = userEvent.setup()
  renderApp(<Harness />)

  await user.type(await screen.findByRole('textbox', { name: 'Retries' }), '4')
  // A decimal is typed through "1." without the box rewriting it.
  const ratio = screen.getByRole('textbox', { name: 'Ratio' })
  await user.type(ratio, '1.5')
  expect(ratio).toHaveValue('1.5')
  await user.click(screen.getByRole('checkbox', { name: 'Verify certificates' }))
  expect(shown()).toEqual({ mode: 'fast', ratio: 1.5, retries: 4, verify: false })

  // Clearing a control takes its key out again.
  await user.clear(screen.getByRole('textbox', { name: 'Retries' }))
  await user.clear(ratio)
  expect(shown()).toEqual({ mode: 'fast', verify: false })
})

test('stored text is read as each property type, and undeclared fields are dropped', async () => {
  renderApp(
    <Harness initial={{ gone: 'x', ratio: '0.25', retries: '2', verify: 'false', mode: 'safe' }} />,
  )

  expect(await screen.findByRole('textbox', { name: 'Retries' })).toHaveValue('2')
  expect(screen.getByRole('checkbox', { name: 'Verify certificates' })).not.toBeChecked()
  expect(shown()).toEqual({ mode: 'safe', ratio: 0.25, retries: 2, verify: false })
})

test('a new value starts on what the owner suggests; an edit keeps what was left blank', () => {
  const suggesting = {
    properties: { category: { suggested: 'solarr', type: 'string' }, label: { type: 'string' } },
    type: 'object',
  }
  expect(seedSchemaValue(suggesting, {}, true)).toEqual({ category: 'solarr' })
  expect(seedSchemaValue(suggesting, {})).toEqual({})
  expect(seedSchemaValue(suggesting, { category: 'tv' }, true)).toEqual({ category: 'tv' })
})

test('problems are said beside each control once errors are shown', async () => {
  const user = userEvent.setup()
  renderApp(<Harness showErrors />)

  const host = await screen.findByRole('textbox', { name: 'Host' })
  expect(host).toHaveAccessibleDescription(expect.stringContaining(t('schemaForm.required')))
  await user.type(host, 'ftp://nope')
  expect(host).toHaveAccessibleDescription(expect.stringContaining(t('schemaForm.pattern')))
  await user.type(screen.getByRole('textbox', { name: 'Retries' }), '9')
  expect(screen.getByRole('textbox', { name: 'Retries' })).toHaveAccessibleDescription(
    expect.stringContaining(t('schemaForm.maximum', { value: 5 })),
  )
  // Only plain decimal notation reads as a number.
  await user.type(screen.getByRole('textbox', { name: 'Ratio' }), '0x10')
  expect(screen.getByRole('textbox', { name: 'Ratio' })).toHaveAccessibleDescription(
    expect.stringContaining(t('schemaForm.number')),
  )
  await user.type(screen.getByRole('textbox', { name: 'Passphrase' }), 'abc')
  expect(screen.getByRole('textbox', { name: 'Passphrase' })).toHaveAccessibleDescription(
    expect.stringContaining(t('schemaForm.minLength', { value: 8 })),
  )
  // A required shape the form does not draw is not judged: nothing here
  // could fix it, so the host's refusal names it instead.
  expect([...schemaProblems(t, schema, {}).keys()]).toEqual(['host', 'mode', 'api_key'])
})

test('a stored value outside the listed choices still reads as itself', async () => {
  renderApp(<Harness initial={{ mode: 'Legacy' }} />)

  expect(await screen.findByRole('button', { name: /Mode/ })).toHaveTextContent('Legacy')
  expect(shown()).toEqual({ mode: 'Legacy' })
})

test('NumberInput reconciles external value changes without clobbering in-progress decimals', async () => {
  let setExternal: (next: SchemaValue) => void = () => undefined
  function Controlled() {
    const [value, setValue] = useState<SchemaValue>({ ratio: 1 })
    setExternal = setValue
    return <SchemaForm onChange={setValue} schema={schema} value={value} />
  }
  const user = userEvent.setup()
  const { act } = await import('@testing-library/react')
  renderApp(<Controlled />)

  const ratio = await screen.findByRole('textbox', { name: 'Ratio' })
  expect(ratio).toHaveValue('1')
  await user.clear(ratio)
  await user.type(ratio, '1.')
  expect(ratio).toHaveValue('1.')

  await user.clear(ratio)
  await user.type(ratio, '1.0')
  expect(ratio).toHaveValue('1.0')

  act(() => setExternal({ ratio: 7.5 }))
  expect(ratio).toHaveValue('7.5')

  act(() => setExternal({}))
  expect(ratio).toHaveValue('')
})
