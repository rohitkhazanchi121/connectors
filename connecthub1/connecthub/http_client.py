import time
from typing import Any, TypeAlias

import httpx

from connecthub.logger import get_logger

logger = get_logger()

HTTPHeaders: TypeAlias = dict[str, str]
HTTPBody: TypeAlias = dict[str, Any]
HTTPResponse: TypeAlias = tuple[httpx.Response, Any, float]

SUPPORTED_METHODS = {"GET", "POST"}


class ApiRequestError(Exception):
    """Raised when an API request fails."""


class AsyncHTTPClient:
    """
    A wrapper around httpx.AsyncClient for simplified async API testing.
    """

    def __init__(
        self,
        headers: HTTPHeaders | None = None,
        timeout: float = 10.0,
    ):
        self.timeout = timeout
        self.headers = {} if headers is None else headers
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        await self.close()

    def _get_client(self) -> httpx.AsyncClient:
        """Return the persistent async HTTP client, creating it lazily."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=self.timeout)
        return self._client

    def _build_request_headers(self, request_headers: HTTPHeaders | None = None) -> HTTPHeaders:
        """Merge default and per-request headers without forcing auth on explicit empty headers."""
        if request_headers is None:
            return self.headers
        if request_headers == {}:
            return {}
        return {**self.headers, **request_headers}

    async def close(self):
        """Close the persistent async HTTP client if it is open."""
        if self._client is not None:
            if not self._client.is_closed:
                await self._client.aclose()
            self._client = None

    async def recreate_client(self) -> httpx.AsyncClient:
        """Close the current async HTTP client and replace it with a fresh one."""
        await self.close()
        self._client = httpx.AsyncClient(timeout=self.timeout)
        return self._client

    async def make_api_request(
        self,
        request_url: str,
        method: str,
        body: HTTPBody | None = None,
        *,
        headers: HTTPHeaders | None = None,
        params: dict[str, Any] | None = None,
    ) -> HTTPResponse:
        """
        Sends an async HTTP request.

        Args:
            request_url (str): Full request URL.
            method (str): HTTP method.
            body (Optional[dict]): Optional JSON payload.
            headers (Optional[dict]): Optional headers.
            params (Optional[dict]): Optional query parameters.

        Returns:
            Tuple[Response, Any, float]:
                - httpx.Response object
                - Parsed response body (JSON or text)
                - Response time (seconds)

        Raises:
            TypeError: Invalid input types.
            ApiRequestError: Request failure.
        """

        if not request_url or not isinstance(request_url, str):
            raise TypeError(f"Invalid request URL: {request_url}")

        if not method or not isinstance(method, str):
            raise TypeError(f"Invalid HTTP method: {method}")

        method = method.upper()

        if method not in SUPPORTED_METHODS:
            raise ApiRequestError(f"Unsupported HTTP method: {method}")

        try:
            client = self._get_client()
            start_time = time.perf_counter()

            response = await client.request(
                method=method,
                url=request_url,
                json=body if body else None,
                headers=self._build_request_headers(headers),
                params=params,
            )

            response_time = time.perf_counter() - start_time

            logger.debug(
                f"HTTP {method} request to {request_url} returned "
                f"{response.status_code} in {response_time:.4f}s"
            )

            content_type = response.headers.get("content-type", "")
            if "application/json" in content_type:
                response_body = response.json()
            else:
                response_body = response.text

            return response, response_body, response_time

        except httpx.HTTPError as exc:
            logger.error(f"API request failed for {method} {request_url}: {exc}")
            raise ApiRequestError(f"API request failed: {exc}") from exc
