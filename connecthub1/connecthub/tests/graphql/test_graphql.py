import aiohttp
import pandas as pd
import pytest
import requests
import requests_mock
from aioresponses import aioresponses
from aioresponses.core import CallbackResult
from azure.identity import ClientSecretCredential
from pytest_mock import MockerFixture

from connecthub.graphql import GraphQLConnector
from connecthub.tests.graphql.constants import (
    EMPTY_QUERY,
    GRAPHQL_EMPTY_DATA,
    GRAPHQL_ENDPOINT,
    GRAPHQL_SUCCESS_RESPONSE,
    GRAPHQL_UNEXPECTED_PAYLOAD,
    INVALID_TOKEN,
    TEST_QUERY,
    TEST_TOKEN,
)


@pytest.fixture
def connector():
    return GraphQLConnector(
        graphql_endpoint=GRAPHQL_ENDPOINT,
        tenant_id="test-tenant-id",
        client_id="test-client-id",
        client_secret="test-client-secret",
        scope="test-scope/.default",
    )


# Access Token Tests


def test_get_access_token_fresh_token(mocker: MockerFixture, connector):
    mock_cred = mocker.MagicMock(spec=ClientSecretCredential)
    mock_token = mocker.MagicMock()
    mock_token.token = TEST_TOKEN
    mock_token.expires_on = 9999999999
    mock_cred.get_token.return_value = mock_token

    mocker.patch("connecthub.graphql.ClientSecretCredential", return_value=mock_cred)

    token = connector.get_access_token()
    assert token == TEST_TOKEN
    assert connector._access_token == TEST_TOKEN


def test_get_access_token_cached(connector):
    connector._access_token = "cached"
    connector._token_expiration = pd.Timestamp.utcnow() + pd.Timedelta(minutes=5)
    token = connector.get_access_token()
    assert token == "cached"


def test_get_access_token_failure(mocker: MockerFixture, connector):
    mocker.patch("connecthub.graphql.ClientSecretCredential", side_effect=Exception("auth error"))
    token = connector.get_access_token()
    assert token is None


# fetch_graphql_data Tests


@pytest.mark.asyncio
async def test_fetch_graphql_data_success(connector):
    with aioresponses() as m:
        m.post(GRAPHQL_ENDPOINT, payload=GRAPHQL_SUCCESS_RESPONSE, status=200)
        df, status = await connector.fetch_graphql_data(GRAPHQL_ENDPOINT, TEST_QUERY, TEST_TOKEN)
        assert status == 200
        assert not df.empty
        assert "value" in df.columns


@pytest.mark.asyncio
async def test_fetch_graphql_data_unauthorized(connector):
    with aioresponses() as m:
        m.post(GRAPHQL_ENDPOINT, status=401, body="Unauthorized")
        with pytest.raises(aiohttp.ClientResponseError) as exc_info:
            await connector.fetch_graphql_data(GRAPHQL_ENDPOINT, EMPTY_QUERY, INVALID_TOKEN)
        assert exc_info.value.status == 401


@pytest.mark.asyncio
async def test_fetch_graphql_data_missing_data_key(connector):
    with aioresponses() as m:
        m.post(GRAPHQL_ENDPOINT, payload=GRAPHQL_UNEXPECTED_PAYLOAD, status=200)
        df, status = await connector.fetch_graphql_data(GRAPHQL_ENDPOINT, EMPTY_QUERY, TEST_TOKEN)
        assert df.empty
        assert status == 200


@pytest.mark.asyncio
async def test_fetch_graphql_data_empty_data(connector):
    with aioresponses() as m:
        m.post(GRAPHQL_ENDPOINT, payload=GRAPHQL_EMPTY_DATA, status=200)
        df, status = await connector.fetch_graphql_data(GRAPHQL_ENDPOINT, EMPTY_QUERY, TEST_TOKEN)
        assert df.empty
        assert status == 200


@pytest.mark.asyncio
async def test_fetch_graphql_data_invalid_args(connector):
    with pytest.raises(ValueError):
        await connector.fetch_graphql_data("", {}, "")


@pytest.mark.asyncio
async def test_fetch_graphql_data_client_errors(mocker: MockerFixture, connector):
    with aioresponses() as m:
        m.post(GRAPHQL_ENDPOINT, exception=aiohttp.ClientConnectionError("simulated error"))
        with pytest.raises(aiohttp.ClientConnectionError):
            await connector.fetch_graphql_data(GRAPHQL_ENDPOINT, TEST_QUERY, TEST_TOKEN)


@pytest.mark.asyncio
async def test_fetch_graphql_data_payload_error(mocker: MockerFixture, connector):
    with aioresponses() as m:
        m.post(GRAPHQL_ENDPOINT, exception=aiohttp.ClientPayloadError("payload error"))
        with pytest.raises(aiohttp.ClientPayloadError):
            await connector.fetch_graphql_data(GRAPHQL_ENDPOINT, TEST_QUERY, TEST_TOKEN)


@pytest.mark.asyncio
async def test_fetch_graphql_data_unexpected_error(mocker: MockerFixture, connector):
    with aioresponses() as m:
        m.post(GRAPHQL_ENDPOINT, exception=RuntimeError("unexpected error"))
        with pytest.raises(RuntimeError, match="unexpected error"):
            await connector.fetch_graphql_data(GRAPHQL_ENDPOINT, TEST_QUERY, TEST_TOKEN)


# fetch_data (with retry logic)


@pytest.mark.asyncio
async def test_fetch_data_success(mocker: MockerFixture, connector):
    connector.get_access_token = mocker.MagicMock(return_value=TEST_TOKEN)

    with aioresponses() as m:
        m.post(GRAPHQL_ENDPOINT, payload=GRAPHQL_SUCCESS_RESPONSE, status=200)
        df, status = await connector.fetch_data(TEST_QUERY)
        assert status == 200
        assert not df.empty


@pytest.mark.asyncio
async def test_fetch_data_token_failure(mocker: MockerFixture, connector):
    connector.get_access_token = mocker.MagicMock(return_value=None)
    df, status = await connector.fetch_data(TEST_QUERY)
    assert df is None
    assert status is None


@pytest.mark.asyncio
async def test_fetch_data_with_retries(mocker: MockerFixture, connector):
    connector.get_access_token = mocker.MagicMock(return_value=TEST_TOKEN)
    call_counter = {"count": 0}

    async def response_handler(url, **kwargs):
        call_counter["count"] += 1
        if call_counter["count"] < 3:
            raise aiohttp.ClientConnectionError("simulated failure")
        return CallbackResult(status=200, payload=GRAPHQL_SUCCESS_RESPONSE)

    with aioresponses() as m:
        m.post(GRAPHQL_ENDPOINT, callback=response_handler)
        df, status = await connector.fetch_data(TEST_QUERY)

    assert call_counter["count"] == 3
    assert status == 200
    assert isinstance(df, pd.DataFrame)
    assert not df.empty


@pytest.mark.asyncio
async def test_retry_waits_on_failure(mocker: MockerFixture, connector):
    connector.get_access_token = mocker.MagicMock(return_value=TEST_TOKEN)
    mock_sleep = mocker.patch("asyncio.sleep", new_callable=mocker.AsyncMock)

    async def response_handler(url, **kwargs):
        raise aiohttp.ClientConnectionError("simulated failure")

    with aioresponses() as m:
        m.post(GRAPHQL_ENDPOINT, callback=response_handler)
        df, status = await connector.fetch_data(TEST_QUERY, max_retries=2)

    assert mock_sleep.await_count == 1
    assert isinstance(df, pd.DataFrame)
    assert df.empty
    assert status == 0


def test_fetch_graphql_data_sync_success(connector):
    with requests_mock.Mocker() as m:
        m.post(GRAPHQL_ENDPOINT, json=GRAPHQL_SUCCESS_RESPONSE, status_code=200)
        df, status = connector.fetch_graphql_data_sync(GRAPHQL_ENDPOINT, TEST_QUERY, TEST_TOKEN)
        assert status == 200
        assert isinstance(df, pd.DataFrame)
        assert not df.empty
        assert "value" in df.columns


def test_fetch_graphql_data_sync_unauthorized(connector):
    with requests_mock.Mocker() as m:
        m.post(GRAPHQL_ENDPOINT, status_code=401, text="Unauthorized")
        with pytest.raises(requests.exceptions.HTTPError) as exc_info:
            connector.fetch_graphql_data_sync(GRAPHQL_ENDPOINT, EMPTY_QUERY, INVALID_TOKEN)
        assert exc_info.value.response.status_code == 401


def test_fetch_graphql_data_sync_missing_data_key(connector):
    with requests_mock.Mocker() as m:
        m.post(GRAPHQL_ENDPOINT, json=GRAPHQL_UNEXPECTED_PAYLOAD, status_code=200)
        df, status = connector.fetch_graphql_data_sync(GRAPHQL_ENDPOINT, EMPTY_QUERY, TEST_TOKEN)
        assert df.empty
        assert status == 200


def test_fetch_graphql_data_sync_empty_data(connector):
    with requests_mock.Mocker() as m:
        m.post(GRAPHQL_ENDPOINT, json=GRAPHQL_EMPTY_DATA, status_code=200)
        df, status = connector.fetch_graphql_data_sync(GRAPHQL_ENDPOINT, EMPTY_QUERY, TEST_TOKEN)
        assert df.empty
        assert status == 200


def test_fetch_graphql_data_sync_invalid_args(connector):
    with pytest.raises(ValueError):
        connector.fetch_graphql_data_sync("", {}, "")


def test_fetch_graphql_data_sync_client_errors(mocker: MockerFixture, connector):
    mocker.patch(
        "requests.post",
        side_effect=requests.exceptions.ConnectionError("simulated error"),
    )
    with pytest.raises(requests.exceptions.ConnectionError):
        connector.fetch_graphql_data_sync(GRAPHQL_ENDPOINT, EMPTY_QUERY, TEST_TOKEN)


def test_fetch_graphql_data_sync_payload_error(mocker: MockerFixture, connector):
    mock_response = requests.Response()
    mock_response.status_code = 200
    mocker.patch("requests.post", return_value=mock_response)
    mocker.patch.object(mock_response, "json", side_effect=ValueError("payload error"))
    with pytest.raises(ValueError, match="payload error"):
        connector.fetch_graphql_data_sync(GRAPHQL_ENDPOINT, EMPTY_QUERY, TEST_TOKEN)


def test_fetch_graphql_data_sync_unexpected_error(mocker: MockerFixture, connector):
    mocker.patch("requests.post", side_effect=Exception("unexpected error"))
    with pytest.raises(Exception, match="unexpected error"):
        connector.fetch_graphql_data_sync(GRAPHQL_ENDPOINT, EMPTY_QUERY, TEST_TOKEN)
