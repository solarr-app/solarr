# solarr-sdk-python

A Python client for the Solarr native API (`/api/v1`). Everything under
`src/solarr_sdk/` is generated from `src/solarr/openapi.json`, so change the API
and regenerate rather than editing it by hand:

```bash
uv run python tools/generate_python_sdk.py
```

The host's API key is the `ApiKey` security scheme, so it is set once on an
`AuthenticatedClient` rather than passed to each call. The key goes in the
`X-Api-Key` header as it is, with no prefix:

```python
from solarr_sdk import AuthenticatedClient
from solarr_sdk.api.default import list_movies_api_v1_movies_get as list_movies

client = AuthenticatedClient(
    "http://localhost:3018", token=key, prefix="", auth_header_name="X-Api-Key"
)
movies = list_movies.sync(client=client)
```

Part of the [Solarr](https://github.com/solarr-app/solarr) monorepo. See
[ADR-0072](../../docs/adr/0072-python-sdk-and-standalone-cli.md) for why this
generator was chosen and what it does not promise. License: GPL-3.0-or-later.
