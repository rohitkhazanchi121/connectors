import asyncio

from connecthub.helpers.custom_token_cache import CustomTokenCache


class AsyncAzureTokenProvider:
    """Async wrapper for connector-scoped Azure access token caching."""

    def __init__(
        self,
        *,
        credential=None,
        scope: str | None = None,
        token_cache: CustomTokenCache | None = None,
    ):
        self._token_cache = token_cache or CustomTokenCache(credential=credential, scope=scope)
        self._lock = asyncio.Lock()

    async def get_token(self) -> str:
        """Return a raw Azure access token, refreshing it at most once per caller group."""
        async with self._lock:
            return await asyncio.to_thread(self._token_cache.get_raw_token)

    async def get_auth_headers(self) -> dict[str, str]:
        """Return Authorization headers for bearer-token HTTP requests."""
        token = await self.get_token()
        return {"Authorization": f"Bearer {token}"}

    def invalidate(self) -> None:
        """Clear this provider's cached token."""
        self._token_cache.invalidate()
