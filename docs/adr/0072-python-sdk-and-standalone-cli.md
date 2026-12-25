# ADR-0072: A generated Python SDK and a standalone CLI package

Status: accepted (2026-11-08); Decision 3 amended 2026-12-25 with text output.
Builds on: ADR-0030 (OpenAPI is the frontend contract), ADR-0064 (strict typing),
ADR-0066 (offline account recovery).

## Problem

`solarr` lived in the application package. Using it from another machine meant
installing FastAPI, SQLAlchemy and Alembic, and its HTTP commands built their
request bodies from the host's domain objects, so the client could not leave the
application it talks to.

## Decision 1: `solarr-sdk-python` is generated from the native OpenAPI document

`packages/sdk-python/src/solarr_sdk` is the output of openapi-python-client 0.30
over `src/solarr/openapi.json`. The document moved there from `frontend/` because
it describes the application and now has two generators reading it; the frontend
points to it, and it ships in the application wheel.
`tools/generate_python_sdk.py --check` fails the push when it is stale. Enums are
literals, so a body field is the plain string the API takes.

Compared on this document on 2026-11-08 (reads compared against a real host):

| Generator | Result |
| --- | --- |
| openapi-python-client 0.30 | Used. No validation failure; omits only the two `image/*` routes; 240 ms import; httpx2 and attrs; keeps fields it does not know. |
| openapi-generator 7.27 | Needs a JVM and `--skip-validate-spec` because FastAPI emits the 3.2 keyword `itemSchema`; reports 3.1 support as beta; 732 ms import; drops unknown fields. |
| `@hey-api/openapi-python` 0.0.24 | Not usable: 157 of 173 methods take no arguments, so they cannot send a body or fill a path. Reconsider when it does, to share one generator family with the web client. |

The TypeScript SDK stays in `frontend/` until something outside the web client
needs it.

## Decision 2: `solarr-cli` owns the command and imports nothing of the application

`packages/cli/src/solarr_cli` holds the parser, the requests and the output.
Its only dependency is the SDK, so it installs without the host or the unpublished
parser package. `tests/test_architecture.py` enforces the import boundary.

The package owns the `solarr` script. Two packages cannot both install one, so the
application adds to it instead, registering `solarr.cli:HOST` under the
`solarr_cli.host` entry point group. That extension supplies what needs this
machine's database: `serve`, `import`, `catalog`, `parse`, and `--database`.
`python -m solarr.cli` keeps working for deployments and the tests.

A little vocabulary is stated on both sides so the client needs no application
import: username normalization, the parser's source, modifier and shape names, the
specification kinds and the settled acquisition states. `tests/test_cli_sync.py`
holds each copy to the application's.

## Decision 3: requests use the models; answers stay plain JSON

Hand-written commands build their bodies with SDK model constructors. Table
commands name their model, and `tests/test_cli_sync.py` holds their fields to it,
but send their fields as read.

The SDK is deliberately not used for reading answers, nor to validate values
before sending. Its parser raises on an enum value it does not know, so a CLI older
than its host would crash on a field it only had to print, and would refuse a value
the host accepts. The host's refusal is the one that reaches the user. Sending also stays on the CLI's own `urllib`
transport, which carries its timeout wording and proxy-safe root-folder paths: both
generated clients encode a path's `/` as `%2F`.

A result is printed in one of two formats, chosen by the global `--output json|text`:

- **JSON** is the host's answer unchanged, and the only stable format.
- **Text** is for a person, and its layout may change in any release. A generic
  layout covers every command: a list is a table of the fields that fit a cell, a
  single item is `name: value` lines. Commands whose lists people read most choose
  their columns in the command table. It reads the answer without the SDK's models
  too, so a field a host does not send, or adds, cannot break it.

Without the option, standard output decides: text on a terminal, JSON otherwise, so
`solarr … | jq`, `$(solarr …)` and a redirect keep working. A script that runs in a
terminal and lets the output through to it now shows text. The format changes nothing
else: errors go to standard error in the same words, exit codes are the same, and an
answer that is plain text, such as a log file, is printed as it came. `acquisition
watch` prints a JSON line for each state, or in text a `state: message` line for each and
then the settled entry.

Text escapes control characters, because release names come from outside and could
otherwise act on the terminal. JSON already escapes them.

The offline `--database` commands read the same SDK bodies and convert them with
the routes' own functions (`solarr.api._movie` and siblings), so a flag means one
thing on both paths.

## Consequences

- Over `--server`, `movie update` no longer resets minimum availability and `series
  update` no longer re-monitors episodes it does not name. Both now say only what
  the invocation stated, as the API documents and `--database` already did.
- A route change now also needs `uv run python tools/generate_python_sdk.py`.
- The application gains httpx2 and attrs at run time, through the CLI.
- Field names are checked ahead of time, but values are checked only by the host.
  A command therefore needs a running host to report, for example, a bad language.
- The two packages are versioned independently (`cli-v*`, `sdk-python-v*`) but not yet published, and nothing
  negotiates versions between a client and a host.
- Every native JSON success names a component, the key and the
  session cookie are the `ApiKey` and `Session` security schemes rather than a
  header parameter on each operation, and each operation declares the refusals
  its access rule and its own code raise (`solarr/routes/contract.py`), each
  answering a `Problem` body. SDK operations therefore take no `x_api_key`
  argument; a caller sets the key once on an `AuthenticatedClient` (`token=key,
  prefix="", auth_header_name="X-Api-Key"`), as the SDK README shows.

## Rejected alternatives

1. **Validating with the SDK's parsers on send.** Tried; existing tests caught the
   CLI refusing values before the host could, in its own words rather than the host's.
2. **Keeping `parse` in the client.** It would need the parser package, which is
   not published (ADR-0012), for a command that never talks to a host.
3. **Standard-library TypedDicts only.** Smaller, but it would not give the project
   a Python SDK that other callers can use.
