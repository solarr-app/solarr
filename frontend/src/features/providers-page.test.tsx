import { QueryClient } from '@tanstack/react-query'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vite-plus/test'

import { createI18n } from '../i18n/i18n-context'
import { expectNoAccessibilityViolations } from '../test/axe'
import { renderApp } from '../test/render'
import { ProvidersPage } from './providers-page'

/**
 * Provider configuration, exercised as a person performs it.
 *
 * Every form on this page is built from a manifest the stubbed host serves, so
 * the fixtures below are the only place any concrete plugin's field names
 * appear — if the page ever hard-coded a field list, these tests would still
 * pass with the manifest emptied, which is why each one asserts the request
 * body the host actually receives.
 *
 * Labels are resolved through the same catalog the page uses rather than
 * spelled out, because the keys this feature added are typed here before the
 * English catalog is recompiled.
 */
const t = createI18n('en').t

type Recorded = {
  method: string
  path: string
  body: unknown
}

/**
 * The host, keyed by `METHOD /path`. A route named in `gates` answers only once
 * its promise settles, which is how a pending write is observed rather than
 * raced.
 */
function stubHost(
  bodies: Readonly<Record<string, unknown>>,
  gates: Readonly<Record<string, Promise<void>>> = {},
): { requests: Recorded[] } {
  const requests: Recorded[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const url = new URL(request.url)
      const route = `${request.method} ${url.pathname}`
      const body =
        request.method === 'POST' || request.method === 'PUT' ? await request.clone().json() : null
      requests.push({ body, method: request.method, path: url.pathname })
      const gate = gates[route]
      if (gate !== undefined) await gate
      const answer = bodies[route]
      if (answer === undefined) return Response.json({ detail: 'no' }, { status: 404 })
      if (answer instanceof Response) return answer.clone()
      return Response.json(answer)
    }),
  )
  return { requests }
}

type FieldFixture = {
  name: string
  required: boolean
  secret: boolean
  label?: string
  help?: string
  example?: string
  default?: string
  choices?: { value: string; label: string }[]
}

/**
 * A manifest as the host serves it, its fields as the JSON Schema the host
 * emits (ADR-0065). A field or plugin that declares no words of its own has
 * no `title` or `description`, which is what a third-party plugin written
 * before plugins described their settings looks like.
 */
function manifest(
  pluginId: string,
  kind: string,
  configSchemaVersion: number,
  configuration: readonly FieldFixture[],
  displayName: string | null = null,
) {
  return {
    capabilities: [],
    config_schema_version: configSchemaVersion,
    configuration_schema: {
      $schema: 'https://json-schema.org/draft/2020-12/schema',
      additionalProperties: false,
      properties: Object.fromEntries(
        configuration.map((field) => [
          field.name,
          {
            minLength: 1,
            pattern: '\\S',
            type: 'string',
            ...(field.label === undefined ? {} : { title: field.label }),
            ...(field.help === undefined ? {} : { description: field.help }),
            ...(field.example === undefined ? {} : { examples: [field.example] }),
            ...(field.default === undefined ? {} : { default: field.default }),
            ...(field.secret ? { writeOnly: true } : {}),
            ...(field.choices === undefined
              ? {}
              : {
                  oneOf: field.choices.map((choice) => ({
                    const: choice.value,
                    title: choice.label,
                  })),
                }),
          },
        ]),
      ),
      required: configuration.filter((field) => field.required).map((field) => field.name),
      type: 'object',
    },
    contract_version: 1,
    display_name: displayName,
    implementation_version: '1.0.0',
    kind,
    plugin_id: pluginId,
  }
}

const newznab = manifest(
  'org.example.newznab',
  'indexer',
  3,
  [
    { name: 'base_url', required: true, secret: false },
    { name: 'api_key', required: true, secret: true },
  ],
  'Newznab',
)

const torznab = manifest(
  'org.example.torznab',
  'indexer',
  4,
  [
    { label: 'Indexer URL', name: 'url', required: true, secret: false },
    { name: 'categories', required: false, secret: false },
    { default: '25', label: 'Priority', name: 'priority', required: false, secret: false },
  ],
  'Torznab',
)

const discord = manifest('discord', 'notifier', 2, [
  { name: 'webhook_url', required: true, secret: false },
  { name: 'token', required: true, secret: true },
])

const jellyfin = manifest('jellyfin', 'media-server', 1, [
  { name: 'base_url', required: true, secret: false },
  { name: 'api_key', required: true, secret: true },
])

const discordInstance = {
  config_schema_version: 2,
  // The host masks every declared secret: this is what an edit form is handed.
  configuration: { token: '********', webhook_url: 'https://hooks.example/1' },
  enabled: true,
  id: 1,
  key: 'discord',
  message: 'adapter available',
  name: 'Discord',
  plugin_id: 'discord',
  provenance: null,
  status: 'available',
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('a Jellyfin media server is asked for in its own words, tested, and saved', async () => {
  // The plugin names itself and says what each field is for.
  const described = manifest(
    'org.example.jellyfin',
    'media-server',
    1,
    [
      {
        example: 'http://jellyfin.local:8096',
        help: 'The address you open Jellyfin at.',
        label: 'Server URL',
        name: 'base_url',
        required: true,
        secret: false,
      },
      { label: 'API key', name: 'api_key', required: true, secret: true },
    ],
    'Jellyfin',
  )
  const { requests } = stubHost({
    'GET /api/v1/media-servers': [],
    'GET /api/v1/plugins': [described],
    'POST /api/v1/media-servers': {
      config_schema_version: 1,
      configuration: { api_key: '********', base_url: 'https://jellyfin.example' },
      enabled: true,
      id: 7,
      key: 'jellyfin',
      message: 'adapter available',
      name: 'Jellyfin',
      plugin_id: 'org.example.jellyfin',
      provenance: null,
      status: 'available',
    },
    'POST /api/v1/media-servers/test': { message: '3 accounts reachable', ok: true },
  })
  const user = userEvent.setup()

  renderApp(<ProvidersPage kind="media-server" />)
  await user.click(await screen.findByRole('button', { name: t('providers.add.mediaServer') }))
  // One plugin of this kind: there is nothing to choose, so the form opens.
  const dialog = await screen.findByRole('dialog', {
    name: t('providers.editor.new', { plugin: 'Jellyfin' }),
  })
  expect(within(dialog).queryByRole('list', { name: t('providers.picker.label') })).toBeNull()
  // A name is all a person gives, and it starts as the plugin's.
  expect(within(dialog).getByLabelText(t('providers.name'))).toHaveValue('Jellyfin')
  const url = within(dialog).getByLabelText('Server URL')
  expect(url).toHaveAttribute(
    'placeholder',
    t('schemaForm.example', { value: 'http://jellyfin.local:8096' }),
  )
  expect(url).toHaveAccessibleDescription('The address you open Jellyfin at.')
  await user.type(url, 'https://jellyfin.example')
  await user.type(within(dialog).getByLabelText('API key'), 'secret')

  await user.click(within(dialog).getByRole('button', { name: t('providers.test') }))
  expect(await within(dialog).findByText('3 accounts reachable')).toBeInTheDocument()
  await user.click(within(dialog).getByRole('button', { name: t('providers.save') }))
  // Saved is done, as in every other settings editor.
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())

  expect(requests.find((entry) => entry.path === '/api/v1/media-servers/test')?.body).toEqual({
    config_schema_version: 1,
    configuration: { api_key: 'secret', base_url: 'https://jellyfin.example' },
    instance_key: null,
    plugin_id: 'org.example.jellyfin',
    retain_secret_fields: [],
  })
  expect(
    requests.find((entry) => entry.path === '/api/v1/media-servers' && entry.method === 'POST')
      ?.body,
  ).toEqual({
    config_schema_version: 1,
    configuration: { api_key: 'secret', base_url: 'https://jellyfin.example' },
    enabled: true,
    name: 'Jellyfin',
    plugin_id: 'org.example.jellyfin',
  })
})

test('a closed field is picked from the values the plugin lists, and sent as shown', async () => {
  const webhook = manifest(
    'org.example.webhook',
    'notifier',
    1,
    [
      { name: 'url', required: true, secret: false },
      {
        choices: [
          { label: 'Sonarr', value: 'sonarr' },
          { label: 'Radarr', value: 'radarr' },
        ],
        help: 'Which body the receiver expects.',
        label: 'Payload format',
        name: 'surface',
        required: true,
        secret: false,
      },
    ],
    'Webhook',
  )
  const { requests } = stubHost({
    'GET /api/v1/notifiers': [],
    'GET /api/v1/plugins': [webhook],
    'POST /api/v1/notifiers': { ...discordInstance, plugin_id: 'org.example.webhook' },
  })
  const user = userEvent.setup()

  renderApp(<ProvidersPage kind="notifier" />)
  await user.click(await screen.findByRole('button', { name: t('providers.add.notifier') }))
  const dialog = await screen.findByRole('dialog')
  await user.type(within(dialog).getByLabelText('URL'), 'https://hooks.example/2')
  const surface = within(dialog).getByRole('button', { name: /Payload format/ })
  expect(surface).toHaveTextContent('Sonarr')
  // A blank name is refused before anything is sent.
  await user.clear(within(dialog).getByLabelText(t('providers.name')))
  expect(within(dialog).getByText(t('providers.name.required'))).toBeInTheDocument()
  expect(within(dialog).getByRole('button', { name: t('providers.save') })).toBeDisabled()
  await user.type(within(dialog).getByLabelText(t('providers.name')), 'Hook')
  await user.click(within(dialog).getByRole('button', { name: t('providers.save') }))

  await expect.poll(() => requests.some((entry) => entry.method === 'POST')).toBe(true)
  expect(requests.find((entry) => entry.method === 'POST')?.body).toMatchObject({
    configuration: { surface: 'sonarr', url: 'https://hooks.example/2' },
    name: 'Hook',
  })
})

test('a setting the plugin refuses is explained beside the form, which stays open to fix it', async () => {
  // The host answers a plugin's own refusal as a 422 carrying its words.
  const refusal = Response.json(
    { detail: 'Jellyfin base URL must be an http or https URL' },
    { status: 422 },
  )
  stubHost({
    'GET /api/v1/media-servers': [],
    'GET /api/v1/plugins': [jellyfin],
    'POST /api/v1/media-servers': refusal,
    'POST /api/v1/media-servers/test': refusal,
  })
  const user = userEvent.setup()

  renderApp(<ProvidersPage kind="media-server" />)
  await user.click(await screen.findByRole('button', { name: t('providers.add.mediaServer') }))
  const dialog = await screen.findByRole('dialog')
  await user.type(within(dialog).getByLabelText('Base URL'), 'jellyfin.example.com')
  await user.type(within(dialog).getByLabelText('API key'), 'secret')

  await user.click(within(dialog).getByRole('button', { name: t('providers.test') }))
  const tested = await within(dialog).findByRole('alert')
  expect(tested).toHaveTextContent(t('providers.test.failed'))
  expect(tested).toHaveTextContent('Jellyfin base URL must be an http or https URL')

  await user.click(within(tested).getByRole('button', { name: t('action.dismiss') }))
  await user.click(within(dialog).getByRole('button', { name: t('providers.save') }))
  await waitFor(() => {
    expect(within(dialog).getByRole('alert')).toHaveTextContent(t('providers.save.failed'))
  })
  expect(within(dialog).getByRole('alert')).toHaveTextContent(
    'Jellyfin base URL must be an http or https URL',
  )
  // The entered settings are still there to correct.
  expect(within(dialog).getByLabelText('Base URL')).toHaveValue('jellyfin.example.com')
})

test('an indexer starts by choosing its plugin, then asks for what that plugin declares', async () => {
  const { requests } = stubHost({
    'GET /api/v1/indexers': [],
    'GET /api/v1/plugins': [newznab, torznab],
    'GET /api/v1/tags': [{ id: 2, label: 'Anime' }],
    'POST /api/v1/indexers': {
      config_schema_version: 4,
      configuration: { categories: '5000', url: 'https://tor.example' },
      enabled: true,
      id: 2,
      key: 'geek',
      message: 'adapter available',
      name: 'Geek',
      plugin_id: 'org.example.torznab',
      provenance: null,
      status: 'available',
    },
  })
  const user = userEvent.setup()

  const { container } = renderApp(<ProvidersPage kind="indexer" />)

  expect(await screen.findByText(t('providers.empty.indexer'))).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: t('providers.add.indexer') }))

  // Two plugins: each is picked by its own name, never by its id.
  const dialog = await screen.findByRole('dialog', { name: t('providers.add.indexer') })
  const picker = within(dialog).getByRole('list', { name: t('providers.picker.label') })
  expect(
    within(picker)
      .getAllByRole('button')
      .map((button) => button.textContent),
  ).toEqual(['Newznab', 'Torznab'])
  await user.click(within(picker).getByRole('button', { name: 'Newznab' }))
  expect(await within(dialog).findByLabelText('Base URL')).toBeInTheDocument()
  expect(within(dialog).getByLabelText('API key')).toHaveAttribute('type', 'password')

  // Back to the choice, and another plugin asks for what it declares instead.
  await user.click(within(dialog).getByRole('button', { name: t('providers.back') }))
  await user.click(within(dialog).getByRole('button', { name: 'Torznab' }))
  expect(dialog).toHaveAccessibleName(t('providers.editor.new', { plugin: 'Torznab' }))
  expect(await within(dialog).findByLabelText('Indexer URL')).toBeInTheDocument()
  expect(within(dialog).queryByLabelText('Base URL')).toBeNull()
  // What leaving an optional field blank does is said beside it.
  expect(within(dialog).getByLabelText('Categories')).toHaveAccessibleDescription(
    t('schemaForm.optional'),
  )
  const priority = within(dialog).getByLabelText('Priority')
  expect(priority).toHaveAccessibleDescription(t('schemaForm.default', { value: '25' }))
  // A default is said once, in words, not also as a placeholder.
  expect(priority).not.toHaveAttribute('placeholder')

  await user.clear(within(dialog).getByLabelText(t('providers.name')))
  await user.type(within(dialog).getByLabelText(t('providers.name')), 'Geek')
  await user.type(within(dialog).getByLabelText('Indexer URL'), 'https://tor.example')
  await user.type(within(dialog).getByLabelText('Categories'), '5000')
  await user.click(within(dialog).getByRole('checkbox', { name: 'Anime' }))
  // The manifest's other optional field is deliberately left blank. Sending
  // an empty string would replace the plugin's own default.
  expect(priority).toHaveValue('')
  await user.click(within(dialog).getByRole('button', { name: t('providers.save') }))

  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  const written = requests.find((entry) => entry.method === 'POST')
  expect(written?.path).toBe('/api/v1/indexers')
  expect(written?.body).toEqual({
    // The manifest's own schema version travels with the write.
    config_schema_version: 4,
    configuration: { categories: '5000', url: 'https://tor.example' },
    enabled: true,
    name: 'Geek',
    plugin_id: 'org.example.torznab',
    tag_ids: [2],
  })

  await expectNoAccessibilityViolations(container)
})

test('a candidate configuration is tested before it is stored, and says so while it runs', async () => {
  let answer = (): void => undefined
  const gate = new Promise<void>((resolve) => {
    answer = () => resolve()
  })
  const { requests } = stubHost(
    {
      'GET /api/v1/indexers': [],
      'GET /api/v1/plugins': [newznab],
      'POST /api/v1/indexers/test': { message: '3 categories reachable', ok: true },
    },
    { 'POST /api/v1/indexers/test': gate },
  )
  const user = userEvent.setup()

  renderApp(<ProvidersPage kind="indexer" />)

  await user.click(await screen.findByRole('button', { name: t('providers.add.indexer') }))
  await user.type(await screen.findByLabelText('Base URL'), 'https://nzb.example')
  await user.type(screen.getByLabelText('API key'), 'sekrit')
  await user.click(screen.getByRole('button', { name: t('providers.test') }))

  // The test is in flight: the page says so rather than looking idle.
  expect(await screen.findByRole('status')).toBeInTheDocument()

  answer()
  expect(await screen.findByText('3 categories reachable')).toBeInTheDocument()
  expect(screen.getByText(t('providers.test.ok'))).toBeInTheDocument()

  const tested = requests.find((entry) => entry.path === '/api/v1/indexers/test')
  expect(tested?.body).toEqual({
    config_schema_version: 3,
    configuration: { api_key: 'sekrit', base_url: 'https://nzb.example' },
    instance_key: null,
    plugin_id: 'org.example.newznab',
    retain_secret_fields: [],
  })
  // Nothing was stored by a test.
  expect(
    requests.some((entry) => entry.path === '/api/v1/indexers' && entry.method === 'POST'),
  ).toBe(false)
})

test('by keyboard, Test and Save keep focus while they are out and are not sent twice', async () => {
  let answerTest = (): void => undefined
  let answerSave = (): void => undefined
  const { requests } = stubHost(
    {
      'GET /api/v1/indexers': [],
      'GET /api/v1/plugins': [newznab],
      'POST /api/v1/indexers': {
        config_schema_version: 3,
        configuration: { api_key: '********', base_url: 'https://nzb.example' },
        enabled: true,
        id: 4,
        key: 'newznab',
        message: 'adapter available',
        name: 'Newznab',
        plugin_id: 'org.example.newznab',
        provenance: null,
        status: 'available',
        tag_ids: [],
      },
      'POST /api/v1/indexers/test': { message: '3 categories reachable', ok: true },
    },
    {
      'POST /api/v1/indexers': new Promise<void>((resolve) => {
        answerSave = () => resolve()
      }),
      'POST /api/v1/indexers/test': new Promise<void>((resolve) => {
        answerTest = () => resolve()
      }),
    },
  )
  const sent = (path: string) =>
    requests.filter((entry) => entry.method === 'POST' && entry.path === path)
  const user = userEvent.setup()

  renderApp(<ProvidersPage kind="indexer" />)
  await user.click(await screen.findByRole('button', { name: t('providers.add.indexer') }))
  const dialog = await screen.findByRole('dialog')
  await user.type(within(dialog).getByLabelText('Base URL'), 'https://nzb.example')
  const key = within(dialog).getByLabelText('API key')
  await user.type(key, 'sekrit')

  // Pending, not disabled: the pressed button keeps focus.
  const test = within(dialog).getByRole('button', { name: t('providers.test') })
  test.focus()
  await user.keyboard('{Enter}')
  await waitFor(() => expect(sent('/api/v1/indexers/test')).toHaveLength(1))
  expect(test).toHaveFocus()
  expect(test).toHaveAttribute('aria-disabled', 'true')
  await user.keyboard('{Enter}')
  answerTest()
  expect(await within(dialog).findByText('3 categories reachable')).toBeInTheDocument()
  expect(test).toHaveFocus()
  expect(sent('/api/v1/indexers/test')).toHaveLength(1)

  // Enter in a field submits; the field stays focused, read-only, and a
  // second Enter sends nothing more.
  key.focus()
  await user.keyboard('{Enter}')
  await waitFor(() => expect(sent('/api/v1/indexers')).toHaveLength(1))
  expect(key).toHaveFocus()
  expect(key).toHaveAttribute('readonly')
  await user.keyboard('{Enter}')
  const save = within(dialog).getByRole('button', { name: t('providers.saving') })
  expect(save).toHaveAttribute('aria-disabled', 'true')
  save.focus()
  await user.keyboard('{Enter}')
  expect(save).toHaveFocus()
  expect(sent('/api/v1/indexers')).toHaveLength(1)

  answerSave()
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(sent('/api/v1/indexers')).toHaveLength(1)
})

test('editing a notifier leaves a stored secret alone unless one is typed', async () => {
  const { requests } = stubHost({
    'GET /api/v1/notifiers': [discordInstance],
    'GET /api/v1/plugins': [discord],
    'POST /api/v1/notifiers/test': { message: 'ready', ok: true },
    'PUT /api/v1/notifiers/discord': { ...discordInstance, name: 'Discord home' },
  })
  const user = userEvent.setup()

  const { container } = renderApp(<ProvidersPage kind="notifier" />)

  const rows = await screen.findByTestId('provider-instances')
  // The instance's name, and its plugin as a person calls it: this plugin
  // names itself nothing, so its id is put into words. The key is not shown.
  expect(within(rows).getAllByText('Discord')).toHaveLength(2)
  expect(within(rows).queryByText('discord')).toBeNull()
  // The host's status word, as sent; a healthy instance's reason only
  // repeats it, so it is not shown.
  expect(within(rows).getByText('Available')).toBeInTheDocument()
  expect(within(rows).queryByText('adapter available')).toBeNull()

  await user.click(
    screen.getByRole('button', { name: t('providers.edit.label', { name: 'Discord' }) }),
  )

  // The mask is never put back into the form: the secret starts empty, the
  // rest of the configuration is exactly what the host answered with.
  const secret = await screen.findByLabelText('Token')
  // Titled by the instance's name, with its plugin said beneath.
  expect(
    within(
      screen.getByRole('dialog', { name: t('providers.editor.existing', { name: 'Discord' }) }),
    ).getByText(t('providers.editor.plugin', { plugin: 'Discord' })),
  ).toBeInTheDocument()
  expect(secret).toHaveValue('')
  expect(secret).toHaveAttribute('type', 'password')
  expect(
    screen.getByText(
      'A secret is already stored. Type a replacement or choose whether to keep it.',
    ),
  ).toBeInTheDocument()
  expect(screen.getByLabelText('Webhook URL')).toHaveValue('https://hooks.example/1')
  const retain = screen.getByRole('checkbox', { name: t('providers.field.secret.retain') })
  expect(retain).toBeChecked()

  await user.click(screen.getByRole('button', { name: t('providers.test') }))
  await screen.findByText('ready')
  expect(requests.find((entry) => entry.path === '/api/v1/notifiers/test')?.body).toEqual({
    config_schema_version: 2,
    configuration: { webhook_url: 'https://hooks.example/1' },
    instance_key: 'discord',
    plugin_id: 'discord',
    retain_secret_fields: ['token'],
  })

  await user.clear(screen.getByLabelText(t('providers.name')))
  await user.type(screen.getByLabelText(t('providers.name')), 'Discord home')
  await user.click(screen.getByRole('button', { name: t('providers.save') }))

  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  const edited = requests.find((entry) => entry.method === 'PUT')
  expect(edited?.path).toBe('/api/v1/notifiers/discord')
  expect(edited?.body).toEqual({
    config_schema_version: 2,
    // No `token`: the stored secret is not rewritten with its own mask.
    configuration: { webhook_url: 'https://hooks.example/1' },
    enabled: true,
    key: 'discord',
    name: 'Discord home',
    notification_events: null,
    plugin_id: 'discord',
    retain_secret_fields: ['token'],
  })

  // Typing one, on the other hand, is the one way a secret is replaced.
  await user.click(
    screen.getByRole('button', { name: t('providers.edit.label', { name: 'Discord' }) }),
  )
  await user.type(await screen.findByLabelText('Token'), 'new-token')
  expect(
    screen.getByRole('checkbox', { name: t('providers.field.secret.retain') }),
  ).not.toBeChecked()
  await user.click(screen.getByRole('button', { name: t('providers.save') }))

  await expect
    .poll(() => requests.filter((entry) => entry.method === 'PUT').length)
    .toBeGreaterThan(1)
  const replaced = requests.filter((entry) => entry.method === 'PUT').at(-1)
  expect(replaced?.body).toEqual({
    config_schema_version: 2,
    configuration: { token: 'new-token', webhook_url: 'https://hooks.example/1' },
    enabled: true,
    key: 'discord',
    name: 'Discord',
    notification_events: null,
    plugin_id: 'discord',
    retain_secret_fields: [],
  })

  await expectNoAccessibilityViolations(container)
})

test('an optional stored secret can be cleared while another authentication field replaces it', async () => {
  const tmdb = manifest('tmdb', 'metadata-provider', 1, [
    { name: 'base_url', required: true, secret: false },
    { name: 'api_token', required: false, secret: true },
    { name: 'api_key', required: false, secret: true },
  ])
  const instance = {
    ...discordInstance,
    configuration: { api_token: '********', base_url: 'https://tmdb.example' },
    key: 'tmdb',
    name: 'TMDB',
    plugin_id: 'tmdb',
  }
  const { requests } = stubHost({
    'GET /api/v1/metadata-providers': [instance],
    'GET /api/v1/plugins': [tmdb],
    'PUT /api/v1/metadata-providers/tmdb': instance,
  })
  const user = userEvent.setup()

  renderApp(<ProvidersPage kind="metadata-provider" />)
  await user.click(await screen.findByRole('button', { name: 'Edit TMDB' }))
  const retain = screen.getByRole('checkbox', { name: t('providers.field.secret.retain') })
  expect(retain).toBeChecked()
  await user.click(retain)
  await user.type(screen.getByLabelText('API key'), 'replacement-key')
  await user.click(screen.getByRole('button', { name: t('providers.save') }))

  await expect.poll(() => requests.some((entry) => entry.method === 'PUT')).toBe(true)
  expect(requests.find((entry) => entry.method === 'PUT')?.body).toEqual({
    config_schema_version: 1,
    configuration: { api_key: 'replacement-key', base_url: 'https://tmdb.example' },
    enabled: true,
    key: 'tmdb',
    name: 'TMDB',
    plugin_id: 'tmdb',
    retain_secret_fields: [],
  })
})

test('a configured notifier is removed by its key, after the question is answered', async () => {
  const { requests } = stubHost({
    'DELETE /api/v1/notifiers/discord': { key: 'discord', removed: true },
    'GET /api/v1/notifiers': [discordInstance],
    'GET /api/v1/plugins': [discord],
  })
  const user = userEvent.setup()

  renderApp(<ProvidersPage kind="notifier" />)

  await user.click(
    await screen.findByRole('button', { name: t('row.more.label', { subject: 'Discord' }) }),
  )
  await user.click(await screen.findByRole('menuitem', { name: t('providers.remove') }))
  // Nothing is written until the question is answered.
  expect(requests.some((entry) => entry.method === 'DELETE')).toBe(false)
  await user.click(screen.getByRole('button', { name: t('providers.remove.confirm') }))

  await expect.poll(() => requests.some((entry) => entry.method === 'DELETE')).toBe(true)
  expect(requests.find((entry) => entry.method === 'DELETE')?.path).toBe(
    '/api/v1/notifiers/discord',
  )
})

test('removing a metadata source lets a search made before it be asked again', async () => {
  // Kept for a while, so it would go on offering what the source found.
  const source = { ...discordInstance, key: 'tvdb', name: 'TheTVDB' }
  stubHost({
    'DELETE /api/v1/metadata-providers/tvdb': { key: 'tvdb', removed: true },
    'GET /api/v1/metadata-providers': [source],
    'GET /api/v1/plugins': [discord],
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const search = ['metadata-search', { query: 'dune' }]
  queryClient.setQueryData(search, { candidates: [], term: 'dune', unavailable: [] })
  const user = userEvent.setup()
  renderApp(<ProvidersPage kind="metadata-provider" />, { queryClient })

  await user.click(
    await screen.findByRole('button', { name: t('row.more.label', { subject: 'TheTVDB' }) }),
  )
  await user.click(await screen.findByRole('menuitem', { name: t('providers.remove') }))
  expect(queryClient.getQueryState(search)?.isInvalidated).toBe(false)
  await user.click(screen.getByRole('button', { name: t('providers.remove.confirm') }))

  await waitFor(() => expect(queryClient.getQueryState(search)?.isInvalidated).toBe(true))
})

test('each kind is its own section, titled as Sonarr and Radarr name it', async () => {
  // The kinds were tabs of one "Providers" page; each is now the
  // Settings section a person looks for, so the page has no kind switch.
  stubHost({ 'GET /api/v1/download-clients': [], 'GET /api/v1/plugins': [] })

  const { container } = renderApp(<ProvidersPage kind="download-client" />)

  expect(await screen.findByText(t('providers.empty.downloadClient'))).toBeInTheDocument()
  // The page heading names the settings group; the panel names the section.
  const headings = screen.getAllByRole('heading', { name: t('providers.kind.downloadClient') })
  expect(headings).toHaveLength(1)
  expect(headings[0]).not.toHaveClass('sr-only')
  expect(
    screen.getByRole('button', { name: t('providers.add.downloadClient') }),
  ).toBeInTheDocument()
  expect(screen.getByText(t('providers.kind.downloadClient.description'))).toBeInTheDocument()
  expect(screen.queryByRole('radio')).toBeNull()
  await expectNoAccessibilityViolations(container)
})

test('the media servers section says what media servers are for', async () => {
  stubHost({ 'GET /api/v1/media-servers': [], 'GET /api/v1/plugins': [] })

  renderApp(<ProvidersPage kind="media-server" />)

  expect(await screen.findByRole('heading', { name: 'Media servers' })).toBeInTheDocument()
  expect(
    screen.getByText(
      'Media servers, such as Jellyfin, that report what has been watched or played, for cleanup review.',
    ),
  ).toBeInTheDocument()
})

test('notifier events distinguish all, selected and none while retaining secrets', async () => {
  const { requests } = stubHost({
    'GET /api/v1/notifiers': [{ ...discordInstance, notification_events: [] }],
    'GET /api/v1/plugins': [discord],
    'PUT /api/v1/notifiers/discord': { ...discordInstance, notification_events: [] },
  })
  const user = userEvent.setup()
  renderApp(<ProvidersPage kind="notifier" />)
  await user.click(
    await screen.findByRole('button', { name: t('providers.edit.label', { name: 'Discord' }) }),
  )
  const all = screen.getByRole('checkbox', { name: t('providers.events.all') })
  const imported = screen.getByRole('checkbox', { name: t('providers.events.imported') })
  expect(all).not.toBeChecked()
  expect(imported).not.toBeChecked()
  imported.focus()
  await user.keyboard('[Space]')
  expect(imported).toBeChecked()
  await user.click(screen.getByRole('button', { name: t('providers.save') }))
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(requests.find((entry) => entry.method === 'PUT')?.body).toMatchObject({
    notification_events: ['download.imported'],
    retain_secret_fields: ['token'],
    configuration: { webhook_url: 'https://hooks.example/1' },
  })
  // The list still answers with no events, so the reopened form starts there.
  await user.click(
    screen.getByRole('button', { name: t('providers.edit.label', { name: 'Discord' }) }),
  )
  const reopenedAll = screen.getByRole('checkbox', { name: t('providers.events.all') })
  const reopenedImported = screen.getByRole('checkbox', { name: t('providers.events.imported') })
  await user.click(reopenedImported)
  await user.click(reopenedAll)
  expect(reopenedImported).toBeDisabled()
  await user.click(reopenedAll)
  await user.click(reopenedImported)
  await user.click(screen.getByRole('button', { name: t('providers.save') }))
  await waitFor(() => expect(requests.filter((entry) => entry.method === 'PUT')).toHaveLength(2))
  expect(requests.filter((entry) => entry.method === 'PUT')[1]?.body).toMatchObject({
    notification_events: [],
  })
})

test('the list names each plugin as it names itself, without asking for the plugins', async () => {
  const { requests } = stubHost({
    'GET /api/v1/notifiers': [
      {
        ...discordInstance,
        name: 'Alerts',
        plugin_display_name: 'Discord (bot)',
        plugin_id: 'org.example.discord',
      },
    ],
  })

  renderApp(<ProvidersPage kind="notifier" />)

  const rows = await screen.findByTestId('provider-instances')
  expect(within(rows).getByText('Discord (bot)')).toBeInTheDocument()
  // Naming a thing never costs a fetch.
  expect(requests.map((entry) => entry.path)).not.toContain('/api/v1/plugins')
})

test('copies Prowlarr synced per application say which one, so same-named rows differ', async () => {
  const synced = (key: string, provenance: string | null) => ({
    config_schema_version: 1,
    configuration: { api_key: '********', url: 'http://prowlarr:9696/7' },
    enabled: true,
    id: 1,
    key,
    message: 'adapter available',
    name: 'AnimeZ (Prowlarr)',
    plugin_id: 'org.example.torznab',
    provenance,
    status: 'available',
    tag_ids: [],
  })
  stubHost({
    'GET /api/v1/indexers': [
      synced('sonarr:indexer:1', 'sonarr:1'),
      synced('radarr:indexer:1', 'radarr:1'),
      synced('readarr:indexer:1', 'readarr:1'),
      synced('lidarr:indexer:1', 'lidarr:4'),
      { ...synced('mine', null), name: 'Mine' },
    ],
    'GET /api/v1/plugins': [newznab, torznab],
    'GET /api/v1/tags': [],
  })

  renderApp(<ProvidersPage kind="indexer" />)
  const table = await screen.findByRole('table', { name: t('providers.caption') })
  expect(within(table).getByText(t('providers.provenance.sonarr'))).toBeInTheDocument()
  expect(within(table).getByText(t('providers.provenance.radarr'))).toBeInTheDocument()
  expect(within(table).getByText(t('providers.provenance.readarr'))).toBeInTheDocument()
  // A surface the client has not seen reads as the host's own word.
  expect(within(table).getByText('lidarr:4')).toBeInTheDocument()
  const radarr = t('providers.subject.synced', {
    name: 'AnimeZ (Prowlarr)',
    source: t('providers.provenance.radarr'),
  })
  expect(
    within(table).getByRole('button', { name: t('providers.edit.label', { name: radarr }) }),
  ).toBeInTheDocument()
  // An instance added here has no provenance and keeps its plain name.
  expect(
    within(table).getByRole('button', { name: t('providers.edit.label', { name: 'Mine' }) }),
  ).toBeInTheDocument()
})

test('choosing a plugin moves focus into its form, and going back returns it', async () => {
  const { requests } = stubHost({
    'GET /api/v1/indexers': [],
    'GET /api/v1/plugins': [newznab, torznab],
  })
  const user = userEvent.setup()

  renderApp(<ProvidersPage kind="indexer" />)
  await user.click(await screen.findByRole('button', { name: t('providers.add.indexer') }))
  await user.click(await screen.findByRole('button', { name: 'Torznab' }))
  expect(await screen.findByLabelText(t('providers.name'))).toHaveFocus()
  await user.type(screen.getByLabelText('Indexer URL'), 'https://tor.example')

  await user.click(screen.getByRole('button', { name: t('providers.back') }))
  expect(await screen.findByRole('button', { name: 'Torznab' })).toHaveFocus()
  // Choosing again starts from a blank form: nothing typed for it survives.
  await user.click(screen.getByRole('button', { name: 'Torznab' }))
  expect(await screen.findByLabelText('Indexer URL')).toHaveValue('')

  await user.click(screen.getByRole('button', { name: t('providers.cancel') }))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(requests.filter((entry) => entry.method !== 'GET')).toEqual([])
})

test('a required field left blank is said beside it, and nothing is sent', async () => {
  const { requests } = stubHost({
    'GET /api/v1/indexers': [],
    'GET /api/v1/plugins': [newznab],
  })
  const user = userEvent.setup()

  renderApp(<ProvidersPage kind="indexer" />)
  await user.click(await screen.findByRole('button', { name: t('providers.add.indexer') }))
  await user.type(await screen.findByLabelText('API key'), 'sekrit')
  await user.click(screen.getByRole('button', { name: t('providers.save') }))

  const url = screen.getByLabelText('Base URL')
  expect(url).toHaveAccessibleDescription(expect.stringContaining(t('schemaForm.required')))
  // Focus goes to what needs fixing, so the refusal is heard, not only seen.
  await waitFor(() => expect(url).toHaveFocus())
  // A test of a configuration the form already knows is incomplete is not sent either.
  await user.click(screen.getByRole('button', { name: t('providers.test') }))
  expect(screen.getByRole('dialog')).toBeInTheDocument()
  expect(requests.filter((entry) => entry.method !== 'GET')).toEqual([])
})

test('a second instance starts numbered, and a name another instance holds is refused at the field', async () => {
  // Two of one name, as a compatibility client or an older host can leave them.
  const twin = { ...discordInstance, id: 2, key: 'discord-2' }
  const { requests } = stubHost({
    'GET /api/v1/notifiers': [discordInstance, twin],
    'GET /api/v1/plugins': [discord],
    'PUT /api/v1/notifiers/discord-2': { ...twin, enabled: false },
  })
  const user = userEvent.setup()

  renderApp(<ProvidersPage kind="notifier" />)
  await screen.findByTestId('provider-instances')
  await user.click(screen.getByRole('button', { name: t('providers.add.notifier') }))

  const name = await screen.findByLabelText(t('providers.name'))
  expect(name).toHaveValue('Discord 2')
  expect(name).not.toHaveAttribute('aria-invalid', 'true')

  // Case and padding do not make it another name.
  await user.clear(name)
  await user.type(name, ' discord ')
  // The clash names the kind it is within.
  expect(name).toHaveAccessibleDescription('Another connection is already called discord.')
  await user.type(screen.getByLabelText('Webhook URL'), 'https://hooks.example/2')
  await user.type(screen.getByLabelText('Token'), 'sekrit')
  await user.click(screen.getByRole('button', { name: t('providers.save') }))
  await waitFor(() => expect(name).toHaveFocus())
  expect(requests.filter((entry) => entry.method !== 'GET')).toEqual([])
  await user.click(screen.getByRole('button', { name: t('providers.cancel') }))

  // A duplicate the host already holds is not this edit's clash to fix.
  await user.click(
    screen.getAllByRole('button', { name: t('providers.edit.label', { name: 'Discord' }) })[1]!,
  )
  const kept = await screen.findByLabelText(t('providers.name'))
  expect(kept).toHaveValue('Discord')
  expect(kept).not.toHaveAttribute('aria-invalid', 'true')
  await user.click(screen.getByRole('checkbox', { name: t('providers.instanceEnabled') }))
  await user.click(screen.getByRole('button', { name: t('providers.save') }))
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(requests.find((entry) => entry.method === 'PUT')?.path).toBe('/api/v1/notifiers/discord-2')
})

const nameTakenRefusal = (name: string, noun: string) =>
  Response.json(
    {
      detail: {
        code: 'name_taken',
        message: `another ${noun} is already called '${name}'`,
        name,
      },
    },
    { status: 422 },
  )

test('a name only the host knows is taken is refused at the name field', async () => {
  // Another indexer took the name after this list was read, so only the
  // host can see the clash; it is still the name field's to say.
  let listed: unknown[] = []
  const elsewhere = {
    ...discordInstance,
    configuration: { base_url: 'https://other.example' },
    config_schema_version: 3,
    key: 'newznab-elsewhere',
    name: 'Newznab',
    plugin_id: 'org.example.newznab',
  }
  const { requests } = stubHost({
    get 'GET /api/v1/indexers'() {
      return listed
    },
    'GET /api/v1/plugins': [newznab, torznab],
    'GET /api/v1/tags': [],
    get 'POST /api/v1/indexers'() {
      // The host now holds the other one, as a fresh read of the list will say.
      listed = [elsewhere]
      return nameTakenRefusal('Newznab', 'indexer')
    },
  })
  const user = userEvent.setup()
  const posts = () => requests.filter((entry) => entry.method === 'POST')

  renderApp(<ProvidersPage kind="indexer" />)
  await user.click(await screen.findByRole('button', { name: t('providers.add.indexer') }))
  const dialog = await screen.findByRole('dialog')
  await user.click(within(dialog).getByRole('button', { name: 'Newznab' }))
  const name = await within(dialog).findByLabelText(t('providers.name'))
  expect(name).toHaveValue('Newznab')
  await user.type(within(dialog).getByLabelText('Base URL'), 'https://indexer.example')
  await user.type(within(dialog).getByLabelText('API key'), 'secret')
  await user.click(within(dialog).getByRole('button', { name: t('providers.save') }))

  await waitFor(() => expect(name).toHaveFocus())
  expect(name).toHaveAttribute('aria-invalid', 'true')
  expect(name).toHaveAccessibleDescription('Another indexer is already called Newznab.')
  // Said once, at the field: not again in the general error area.
  expect(within(dialog).queryByRole('alert')).toBeNull()
  expect(posts()).toHaveLength(1)

  // Saving the refused name again sends nothing and goes back to the field.
  await user.click(within(dialog).getByLabelText('Base URL'))
  await user.click(within(dialog).getByRole('button', { name: t('providers.save') }))
  await waitFor(() => expect(name).toHaveFocus())
  expect(name).toHaveAccessibleDescription('Another indexer is already called Newznab.')
  expect(within(dialog).queryByRole('alert')).toBeNull()
  expect(posts()).toHaveLength(1)

  // The list was read again, so another case of the name is still the clash.
  await user.clear(name)
  await user.type(name, 'NEWZNAB')
  await waitFor(() =>
    expect(name).toHaveAccessibleDescription('Another indexer is already called NEWZNAB.'),
  )
  await user.click(within(dialog).getByRole('button', { name: t('providers.save') }))
  await waitFor(() => expect(name).toHaveFocus())
  expect(posts()).toHaveLength(1)

  // A different name is a new question for the host.
  await user.type(name, ' 2')
  expect(name).not.toHaveAttribute('aria-invalid', 'true')
})

test('after a refused name, a different failure is said in the general area', async () => {
  let answers = 0
  stubHost({
    'GET /api/v1/indexers': [],
    'GET /api/v1/plugins': [newznab, torznab],
    'GET /api/v1/tags': [],
    get 'POST /api/v1/indexers'() {
      answers += 1
      return answers === 1
        ? nameTakenRefusal('Newznab', 'indexer')
        : Response.json({ detail: 'the indexer answered 401' }, { status: 422 })
    },
  })
  const user = userEvent.setup()

  renderApp(<ProvidersPage kind="indexer" />)
  await user.click(await screen.findByRole('button', { name: t('providers.add.indexer') }))
  const dialog = await screen.findByRole('dialog')
  await user.click(within(dialog).getByRole('button', { name: 'Newznab' }))
  const name = await within(dialog).findByLabelText(t('providers.name'))
  await user.type(within(dialog).getByLabelText('Base URL'), 'https://indexer.example')
  await user.type(within(dialog).getByLabelText('API key'), 'secret')
  await user.click(within(dialog).getByRole('button', { name: t('providers.save') }))
  await waitFor(() => expect(name).toHaveAttribute('aria-invalid', 'true'))
  // Even while the list still lacks the clash, the refused name is not resent.
  // The browser's own check of the invalid field usually stops the submit; a
  // submit that skips it (as this one does) is stopped by the form.
  await user.click(within(dialog).getByLabelText('Base URL'))
  fireEvent.submit(name.closest('form')!)
  await waitFor(() => expect(name).toHaveFocus())
  expect(answers).toBe(1)
  expect(within(dialog).queryByRole('alert')).toBeNull()

  await user.type(name, ' 2')
  await user.click(within(dialog).getByRole('button', { name: t('providers.save') }))
  const alert = await within(dialog).findByRole('alert')
  expect(alert).toHaveTextContent(t('providers.save.failed'))
  expect(alert).toHaveTextContent('the indexer answered 401')
  expect(name).not.toHaveAttribute('aria-invalid', 'true')
})

test('a rename the host refuses as taken is said at the name field', async () => {
  const { requests } = stubHost({
    'GET /api/v1/notifiers': [discordInstance],
    'GET /api/v1/plugins': [discord],
    'PUT /api/v1/notifiers/discord': nameTakenRefusal('Hook', 'notifier'),
  })
  const user = userEvent.setup()

  renderApp(<ProvidersPage kind="notifier" />)
  await user.click(
    await screen.findByRole('button', { name: t('providers.edit.label', { name: 'Discord' }) }),
  )
  const dialog = await screen.findByRole('dialog')
  const name = within(dialog).getByLabelText(t('providers.name'))
  await user.clear(name)
  await user.type(name, 'Hook')
  await user.click(within(dialog).getByRole('button', { name: t('providers.save') }))

  await waitFor(() => expect(name).toHaveFocus())
  expect(name).toHaveAttribute('aria-invalid', 'true')
  expect(name).toHaveAccessibleDescription('Another connection is already called Hook.')
  expect(within(dialog).queryByRole('alert')).toBeNull()
  expect(requests.filter((entry) => entry.method === 'PUT')).toHaveLength(1)
})

test('an instance whose plugin is gone says so instead of offering another plugin', async () => {
  const { requests } = stubHost({
    'GET /api/v1/notifiers': [{ ...discordInstance, plugin_id: 'org.example.gone' }],
    'GET /api/v1/plugins': [discord],
  })
  const user = userEvent.setup()

  renderApp(<ProvidersPage kind="notifier" />)
  await user.click(
    await screen.findByRole('button', { name: t('providers.edit.label', { name: 'Discord' }) }),
  )

  const dialog = await screen.findByRole('dialog')
  expect(await within(dialog).findByText(t('providers.plugin.missing'))).toBeInTheDocument()
  expect(within(dialog).queryByRole('list', { name: t('providers.picker.label') })).toBeNull()
  expect(within(dialog).queryByRole('button', { name: t('providers.save') })).toBeNull()
  await user.click(within(dialog).getByRole('button', { name: t('providers.cancel') }))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(requests.filter((entry) => entry.method !== 'GET')).toEqual([])
})

test('an edit sends only what the schema declares, and an emptied secret box keeps the stored one', async () => {
  const { requests } = stubHost({
    // `legacy` was dropped from the plugin's schema since it was stored.
    'GET /api/v1/notifiers': [
      {
        ...discordInstance,
        configuration: { ...discordInstance.configuration, legacy: 'old' },
      },
    ],
    'GET /api/v1/plugins': [discord],
    'PUT /api/v1/notifiers/discord': discordInstance,
  })
  const user = userEvent.setup()

  renderApp(<ProvidersPage kind="notifier" />)
  await user.click(
    await screen.findByRole('button', { name: t('providers.edit.label', { name: 'Discord' }) }),
  )
  const token = await screen.findByLabelText('Token')
  const keep = screen.getByRole('checkbox', { name: t('providers.field.secret.retain') })
  await user.type(token, 'x')
  expect(keep).not.toBeChecked()
  await user.clear(token)
  expect(keep).toBeChecked()
  await user.click(screen.getByRole('button', { name: t('providers.save') }))

  await expect.poll(() => requests.some((entry) => entry.method === 'PUT')).toBe(true)
  expect(requests.find((entry) => entry.method === 'PUT')?.body).toMatchObject({
    configuration: { webhook_url: 'https://hooks.example/1' },
    retain_secret_fields: ['token'],
  })
  expect(requests.find((entry) => entry.method === 'PUT')?.body).not.toHaveProperty(
    'configuration.legacy',
  )
})

test('removing a notifier keeps focus on the list, then on its Add button', async () => {
  // The ⋮ that removed an instance goes with its row.
  let instances = [
    { ...discordInstance, id: 1, key: 'alerts', name: 'Alerts' },
    { ...discordInstance, id: 2, key: 'family', name: 'Family' },
  ]
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname
      if (path === '/api/v1/plugins') return Response.json([discord])
      if (request.method === 'GET') return Response.json(instances)
      const key = path.split('/').at(-1)
      instances = instances.filter((instance) => instance.key !== key)
      return Response.json({ key, removed: true })
    }),
  )
  const user = userEvent.setup()
  renderApp(<ProvidersPage kind="notifier" />)

  const remove = async (name: string) => {
    await user.click(
      await screen.findByRole('button', { name: t('row.more.label', { subject: name }) }),
    )
    await user.click(await screen.findByRole('menuitem', { name: t('providers.remove') }))
    await user.click(screen.getByRole('button', { name: t('providers.remove.confirm') }))
  }
  await remove('Alerts')
  await waitFor(() => expect(screen.queryByText('Alerts')).toBeNull())
  await waitFor(() =>
    expect(
      screen.getByRole('button', { name: t('providers.edit.label', { name: 'Family' }) }),
    ).toHaveFocus(),
  )

  await remove('Family')
  expect(await screen.findByText(t('providers.empty.notifier'))).toBeInTheDocument()
  await waitFor(() =>
    expect(screen.getByRole('button', { name: t('providers.add.notifier') })).toHaveFocus(),
  )
})

test('an indexer’s tags are counted, not shown as ids, until the tags load', async () => {
  let loadTags: () => void = () => {}
  const tagsLoaded = new Promise<void>((resolve) => {
    loadTags = resolve
  })
  stubHost(
    {
      'GET /api/v1/indexers': [
        {
          ...discordInstance,
          key: 'geek',
          name: 'Geek',
          plugin_id: 'org.example.torznab',
          tag_ids: [2, 5],
        },
      ],
      'GET /api/v1/plugins': [torznab],
      'GET /api/v1/tags': [
        { id: 2, label: 'Anime' },
        { id: 5, label: 'Kids' },
      ],
    },
    { 'GET /api/v1/tags': tagsLoaded },
  )
  renderApp(<ProvidersPage kind="indexer" />)

  const table = await screen.findByTestId('provider-instances')
  expect(within(table).getByText(t('providers.tags.count', { count: 2 }))).toBeInTheDocument()
  expect(table).not.toHaveTextContent('#2')
  loadTags()
  expect(await within(table).findByText('Anime, Kids')).toBeInTheDocument()
})

test('an instance whose plugin is gone names the plugin in words, not by its id', async () => {
  stubHost({
    'GET /api/v1/notifiers': [
      { ...discordInstance, plugin_display_name: null, plugin_id: 'org.example.pushover' },
    ],
    'GET /api/v1/plugins': [],
  })
  const user = userEvent.setup()
  renderApp(<ProvidersPage kind="notifier" />)

  await user.click(
    await screen.findByRole('button', { name: t('providers.edit.label', { name: 'Discord' }) }),
  )
  const dialog = await screen.findByRole('dialog')
  expect(
    await within(dialog).findByText(
      t('providers.plugin.missing.description', { plugin: 'Pushover' }),
    ),
  ).toBeInTheDocument()
  expect(dialog).not.toHaveTextContent('org.example.pushover')
})
