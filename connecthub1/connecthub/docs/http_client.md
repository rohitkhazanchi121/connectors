# HTTP Client

`AsyncHTTPClient` is an authentication-neutral wrapper around `httpx.AsyncClient`. It supports persistent connections, client-level and
per-request headers, query parameters, and response timing.

## Installation

```bash
poetry install --extras http
```

## Basic usage

The underlying client is created and reused across requests. Prefer the async
context manager so it is closed automatically:

```python
from connecthub.http_client import AsyncHTTPClient

async with AsyncHTTPClient() as client:
    response, data, elapsed = await client.make_api_request(
        request_url="https://api.example.com/health",
        method="GET",
        params={"verbose": "true"},
    )
```

You can also call `close()` explicitly. `recreate_client()` closes the current
underlying client and creates a fresh one.

## Headers and authentication

Pass shared headers to the constructor:

```python
client = AsyncHTTPClient(headers={"Accept": "application/json"})
```

Per-request headers are merged over client-level headers:

```python
await client.make_api_request(
    request_url="https://api.example.com/items",
    method="GET",
    headers={"Authorization": f"Bearer {token}"},
)
```

Passing `headers={}` to a request suppresses all client-level headers for that
request. Constructing `AsyncHTTPClient()` sends no default headers.

## Azure token provider

`AsyncAzureTokenProvider` provides connector-scoped Azure token caching without
coupling token acquisition to the HTTP transport. It requires the Azure optional
dependencies.

```python
from azure.identity import ClientSecretCredential

from connecthub.helpers.azure_token_provider import AsyncAzureTokenProvider
from connecthub.http_client import AsyncHTTPClient

credential = ClientSecretCredential(
    tenant_id=tenant_id,
    client_id=client_id,
    client_secret=client_secret,
)
token_provider = AsyncAzureTokenProvider(
    credential=credential,
    scope=f"{audience}/.default",
)

async with AsyncHTTPClient() as client:
    response, data, elapsed = await client.make_api_request(
        request_url="https://api.example.com/items",
        method="GET",
        headers=await token_provider.get_auth_headers(),
    )

    if response.status_code in (401, 403):
        token_provider.invalidate()
        response, data, elapsed = await client.make_api_request(
            request_url="https://api.example.com/items",
            method="GET",
            headers=await token_provider.get_auth_headers(),
        )
```

Invalidation and retry are intentionally caller-controlled because authorization
failures are application-specific and not every `401` or `403` should be retried.

## API

### Constructor

```python
AsyncHTTPClient(
    headers: dict[str, str] | None = None,
    timeout: float = 10.0,
)
```

- `headers` contains optional client-level headers. The default is `{}`.
- `timeout` is passed to the underlying `httpx.AsyncClient`.

### Requests

```python
await client.make_api_request(
    request_url: str,
    method: str,
    body: dict[str, Any] | None = None,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
)
```

Supported methods are `GET` and `POST`. The result is a tuple containing the raw
`httpx.Response`, the parsed JSON or text body, and elapsed seconds. Transport
errors are wrapped in `ApiRequestError`; HTTP error responses are returned to the
caller normally.
