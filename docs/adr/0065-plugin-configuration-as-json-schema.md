# ADR-0065: Plugin configuration as JSON Schema

Status: accepted (2026-10-17).
Builds on: ADR-0018 (plugin host and contract), ADR-0021 (contract versioning).

## Problem

A plugin used to declare its configuration as bare field names (`url`,
`api_key`, `timeout`) plus `required` and `secret`, and the settings form had
to guess the words from the name. A client-side label map cannot know
that Jellyfin's `base_url` is a server address while TMDB's is an API
endpoint. It cannot know an optional field's default, and it cannot offer the
webhook's two payload formats as a choice. A person could only pick a plugin
by its id (`org.solarr.newznab`). Any new frontend would have to reinvent the
same guesses and a hand-written form for each shape.

## Decision

1. **The plugin owns its words (contract).**
   - `PluginManifest` gains an optional `display_name`.
   - `ConfigField` gains optional keyword-only `label`, `help`, `example`,
     `default` and `choices` (`tuple[ConfigChoice(value, label), ...]`).
   - `ConfigField` also has an optional `suggested`: a value a
     form starts a new instance with. It is for a field that is optional but
     that most people want set, such as a download client's category. It is
     not a `default`, which is what a blank field means, so a field may not
     declare both. It is emitted as the annotation `suggested`, never applied
     by the host, and never put into an existing instance.
   - These are defaulted fields on frozen dataclasses, so the change is
     source-compatible and the contract version stays 1, as in ADR-0057 and
     ADR-0061.
   - Validation:
     - Every new word must be non-blank.
     - Only optional, non-secret fields may declare a `default`.
     - A secret field may not declare choices.
     - Choice values must be unique, and a `default` must be one of them.
     - An optional field with choices must declare a `default`. A form shows
       a closed field as one of its values, so leaving the field alone needs
       a value to mean.
   - Choices are presentation only. The plugin's factory still decides what it
     accepts, and the host does not refuse other values, so an instance stored
     before the choice existed is not stranded.
   - Plugins declare typed `ConfigField` values rather than writing raw schema
     dicts. pyrefly checks them, they are validated at load, and the contract
     package stays dependency-free.

2. **The host emits JSON Schema (wire).** `GET /api/v1/plugins` serves
   `configuration_schema`, a JSON Schema 2020-12 object, in place of the old
   field list. Its shape:
   - `type: object`, `additionalProperties: false`, and a `required` list.
   - Each field is `type: string` with `minLength: 1` and `pattern: "\S"`. That
     is the non-blank text `normalize_configuration` accepts.
   - `label` becomes `title`, `help` becomes `description`, `example` becomes
     `examples[0]`, and `default` stays `default`.
   - A secret field is `writeOnly`.
   - Choices are `oneOf` entries of `const` and `title`.
   - `properties` keeps manifest order, which is the order a form asks in.

   The schema describes a complete configuration. An edit that keeps a stored
   secret leaves that field out and names it in `retain_secret_fields`. Rules
   that span fields, such as the webhook's header needing a secret or TMDB's
   token-or-key, stay with the plugin's factory and come back as its refusal.
   The OpenAPI document treats the schema as opaque, because it is a JSON
   Schema document in its own right (`tests/test_native_contract.py`).
   Plugin instances carry `plugin_display_name`, so a list can name each
   instance's plugin without fetching every plugin.

3. **Clients draw forms from the schema (`SchemaForm`).** The web client's
   `ui/schema-form.tsx` walks the schema and chooses each control from the
   property's shape:

   | Shape | Control |
   | --- | --- |
   | `oneOf` / `enum` | select |
   | `writeOnly` | password, or the caller's widget |
   | `boolean` | checkbox |
   | `integer` / `number` | numeric input, value kept as a number |
   | `string` | text (`format: uri` as a URL) |

   It also:
   - Turns `title`, `description`, `examples` and `default` into the label,
     help, placeholder and "Leave blank to use…" hint.
   - Reports `required`, `minLength`, `pattern` and `minimum`/`maximum`
     problems beside each control before anything is sent.
   - Names any other shape — a nested object, an array, a composition — as
     not editable here rather than guessing at it, and leaves judging it to
     the host, since nothing in the form could fix it.
   - Holds only what was given, so a blank control removes its key.
   - Reads stored text as each property's type (`"3"` as 3, `"false"` as
     false), and keeps only properties the schema declares, so a field a
     plugin has since dropped is not sent back for the host to refuse.
   - Falls back to the client's field-label map for a property with no
     `title`.

   The providers page supplies one widget, the stored-secret control, because
   only it knows the host masks secrets. It also supplies the instance's
   name, enabled flag, tags and events. A plugin with no `display_name` is
   named by the last segment of its id. Bundled plugins must name themselves
   and label every field (`tests/test_plugins.py`).

## Alternatives considered

- **Plugins author raw JSON Schema.** This is the most expressive option,
  allowing conditionals and nested values. It was rejected because the contract
  becomes an untyped dict, the host needs a schema validator dependency, and
  values stop being flat strings everywhere at once.
- **A schema form library (RJSF, JSON Forms).** These cover all of JSON Schema
  and validate with ajv. They were rejected because every widget and template
  would have to be re-themed onto the owned react-aria primitives (ADR-0031),
  and the subset the host emits is small.
- **Flat presentation fields on the old wire list.** This was the first cut.
  It was rejected because each client had to turn the list back into controls
  by hand, so nothing became more dynamic.

## Consequences

- Any frontend or tool can draw a provider form from a standard schema. The
  web client draws numbers and switches today, though no plugin declares them
  yet. Nested objects wait for a decision on non-flat configuration.
- Stored values remain flat, non-blank strings. Giving `ConfigField` a value
  type (integer, boolean, URL) that maps to schema `type`/`format` touches
  storage, secret redaction and the Prowlarr compat mapping. That needs its
  own decision; the form is already ready for it.
- `destination_fields` (secret retention, ADR-0018) stays internal to the host
  and is not emitted.
- The client does not translate words a plugin supplies. A localized plugin
  would need a further contract addition.
- Nothing yet checks a declared `default` against the value the adapter uses
  when the field is left out. The bundled defaults were checked by hand.
