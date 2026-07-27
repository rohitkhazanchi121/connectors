from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from connecthub.http_client import ApiRequestError, AsyncHTTPClient


def _mock_response(
    content_type="application/json", json_body=None, text_body="ok", status_code=200
):
    response = MagicMock()
    response.headers = {"content-type": content_type}
    response.json.return_value = json_body if json_body is not None else {"success": True}
    response.text = text_body
    response.status_code = status_code
    return response


def _mock_async_client(response=None):
    client = MagicMock()
    client.is_closed = False
    client.request = AsyncMock(return_value=response or _mock_response())
    client.aclose = AsyncMock()
    return client


@pytest.mark.asyncio
async def test_async_http_client_wrapper():
    """
    Verify the AsyncHTTPClient wrapper works as expected.
    """
    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_instance = _mock_async_client()
        mock_client_cls.return_value = mock_instance
        client = AsyncHTTPClient(headers={"Auth": "Token"})

        response, body, duration = await client.make_api_request(
            "https://api.example.com/users", "GET"
        )
        mock_client_cls.assert_called_with(timeout=10.0)
        mock_instance.request.assert_called_with(
            method="GET",
            url="https://api.example.com/users",
            json=None,
            headers={"Auth": "Token"},
            params=None,
        )
        assert body == {"success": True}

        response, body, duration = await client.make_api_request(
            "https://api.example.com/users", "POST", body={"name": "test"}
        )
        mock_instance.request.assert_called_with(
            method="POST",
            url="https://api.example.com/users",
            json={"name": "test"},
            headers={"Auth": "Token"},
            params=None,
        )


@pytest.mark.asyncio
async def test_async_http_client_reuses_persistent_client():
    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_instance = _mock_async_client()
        mock_client_cls.return_value = mock_instance
        client = AsyncHTTPClient(headers={"Auth": "Token"})

        await client.make_api_request("https://api.example.com/users", "GET")
        await client.make_api_request("https://api.example.com/sites", "GET")

        mock_client_cls.assert_called_once_with(timeout=10.0)
        assert mock_instance.request.await_count == 2


@pytest.mark.asyncio
async def test_async_http_client_close_closes_and_clears_client():
    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_instance = _mock_async_client()
        mock_client_cls.return_value = mock_instance
        client = AsyncHTTPClient(headers={"Auth": "Token"})

        await client.make_api_request("https://api.example.com/users", "GET")
        await client.close()

        mock_instance.aclose.assert_awaited_once()
        assert client._client is None


@pytest.mark.asyncio
async def test_async_http_client_recreate_client_replaces_existing_client():
    with patch("httpx.AsyncClient") as mock_client_cls:
        old_client = _mock_async_client()
        new_client = _mock_async_client()
        mock_client_cls.side_effect = [old_client, new_client]
        client = AsyncHTTPClient(headers={"Auth": "Token"})

        await client.make_api_request("https://api.example.com/users", "GET")
        recreated = await client.recreate_client()

        old_client.aclose.assert_awaited_once()
        assert recreated is new_client
        assert client._client is new_client
        assert mock_client_cls.call_count == 2


@pytest.mark.asyncio
async def test_async_http_client_request_headers_override_default_headers():
    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_instance = _mock_async_client()
        mock_client_cls.return_value = mock_instance
        client = AsyncHTTPClient(headers={"Authorization": "Bearer old", "Accept": "text/plain"})

        await client.make_api_request(
            "https://api.example.com/users",
            "GET",
            headers={"Authorization": "Bearer new", "Content-Type": "application/json"},
        )

        mock_instance.request.assert_called_with(
            method="GET",
            url="https://api.example.com/users",
            json=None,
            headers={
                "Authorization": "Bearer new",
                "Accept": "text/plain",
                "Content-Type": "application/json",
            },
            params=None,
        )


@pytest.mark.asyncio
async def test_async_http_client_empty_headers_avoid_automatic_auth_headers():
    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_instance = _mock_async_client()
        mock_client_cls.return_value = mock_instance
        client = AsyncHTTPClient()

        await client.make_api_request("https://api.example.com/users", "GET")

        mock_instance.request.assert_called_with(
            method="GET",
            url="https://api.example.com/users",
            json=None,
            headers={},
            params=None,
        )


@pytest.mark.asyncio
async def test_async_http_client_context_manager_closes_client():
    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_instance = _mock_async_client()
        mock_client_cls.return_value = mock_instance

        async with AsyncHTTPClient() as client:
            await client.make_api_request("https://api.example.com/users", "GET")

        mock_instance.aclose.assert_awaited_once()
        assert client._client is None


@pytest.mark.asyncio
async def test_async_http_client_empty_request_headers_skip_default_headers():
    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_instance = _mock_async_client()
        mock_client_cls.return_value = mock_instance
        client = AsyncHTTPClient(headers={"Authorization": "Bearer token"})

        await client.make_api_request(
            "https://api.example.com/users",
            "GET",
            headers={},
        )

        mock_instance.request.assert_called_with(
            method="GET",
            url="https://api.example.com/users",
            json=None,
            headers={},
            params=None,
        )


@pytest.mark.asyncio
async def test_async_http_client_query_params_are_passed_through():
    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_instance = _mock_async_client()
        mock_client_cls.return_value = mock_instance
        client = AsyncHTTPClient(headers={"Auth": "Token"})

        await client.make_api_request(
            "https://api.example.com/users",
            "GET",
            params={"limit": 10, "site": "qb"},
        )

        mock_instance.request.assert_called_with(
            method="GET",
            url="https://api.example.com/users",
            json=None,
            headers={"Auth": "Token"},
            params={"limit": 10, "site": "qb"},
        )


@pytest.mark.asyncio
async def test_async_http_client_parses_text_response():
    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_instance = _mock_async_client(
            response=_mock_response(content_type="text/plain", text_body="plain response")
        )
        mock_client_cls.return_value = mock_instance
        client = AsyncHTTPClient(headers={"Auth": "Token"})

        response, body, duration = await client.make_api_request(
            "https://api.example.com/users", "GET"
        )

        assert body == "plain response"


@pytest.mark.asyncio
async def test_async_http_client_unsupported_method_raises_api_request_error():
    client = AsyncHTTPClient(headers={"Auth": "Token"})

    with pytest.raises(ApiRequestError, match="Unsupported HTTP method"):
        await client.make_api_request("https://api.example.com/users", "PATCH")


@pytest.mark.asyncio
async def test_async_http_client_transport_error_raises_api_request_error():
    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_instance = _mock_async_client()
        mock_instance.request.side_effect = httpx.ConnectError("connection failed")
        mock_client_cls.return_value = mock_instance
        client = AsyncHTTPClient(headers={"Auth": "Token"})

        with pytest.raises(ApiRequestError, match="API request failed") as exc_info:
            await client.make_api_request("https://api.example.com/users", "GET")

        assert isinstance(exc_info.value.__cause__, httpx.ConnectError)
