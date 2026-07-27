import aiohttp
import pandas as pd
from azure.identity import ClientSecretCredential
from pytest_mock import MockerFixture

# ----------- Access Token Mocks -----------


def mock_token_success(
    mocker: MockerFixture, token_value: str = "mocked_token", expires_in: int = 3600
):
    """Mocks a successful Azure AD token retrieval."""
    mock_cred = mocker.MagicMock(spec=ClientSecretCredential)
    mock_token = mocker.MagicMock()
    mock_token.token = token_value
    mock_token.expires_on = 9999999999  # Use a large number instead of time.time()
    mock_cred.get_token.return_value = mock_token
    mocker.patch("azure.identity.ClientSecretCredential", return_value=mock_cred)


# ----------- aiohttp Session Mocks -----------


def always_failing_session(mocker: MockerFixture):
    """Mocks an aiohttp session that always fails."""
    mock_post = mocker.AsyncMock()
    mock_post.__aenter__.side_effect = aiohttp.ClientConnectionError("simulated failure")
    mock_post.__aexit__.return_value = None

    mock_session = mocker.AsyncMock()
    mock_session.post.return_value = mock_post
    return mock_session


def create_retry_success_session(
    mocker: MockerFixture,
    success_on_attempt: int = 3,
    json_data: dict = None,
    delay_seconds: int = 0,
):
    """Mocks a session that retries and succeeds."""
    call_counter = {"count": 0}
    json_data = json_data or {"data": {"getMetrics": [{"value": 1}]}}

    mock_response = mocker.AsyncMock()
    mock_response.status = 200
    mock_response.json = mocker.AsyncMock(return_value=json_data)

    mock_post = mocker.AsyncMock()

    async def mock_aenter(self):
        nonlocal call_counter
        call_counter["count"] += 1
        if call_counter["count"] < success_on_attempt:
            raise aiohttp.ClientConnectionError("fail")
        return self

    async def mock_aexit(self, *args):
        pass

    mock_post.__aenter__ = mock_aenter
    mock_post.__aexit__ = mock_aexit
    mock_post.status = 200
    mock_post.json = mock_response.json

    mock_session = mocker.AsyncMock()
    mock_session.post.return_value = mock_post

    return mock_session, call_counter


# ----------- Assertion Helper -----------


def assert_valid_dataframe(df: pd.DataFrame, status: int, expected_columns: list[str] = None):
    """Asserts that the DataFrame and status are valid."""
    assert status == 200
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    if expected_columns:
        for col in expected_columns:
            assert col in df.columns
