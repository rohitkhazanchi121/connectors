from unittest.mock import MagicMock, patch

import psycopg
import pytest
from azure.core.exceptions import ClientAuthenticationError

from connecthub.postgres import Postgres


@pytest.fixture
def postgres_instance():
    return Postgres()


@pytest.fixture
def mock_env_vars(mocker):
    return mocker.patch(
        "os.environ.get",
        side_effect=lambda k, d=None: {
            "PG_DATABASE": None,
            "PG_USERNAME": None,
            "PG_HOST": None,
            "PG_PORT": "5432",
            "PG_PASSWORD": "fake-password",
        }.get(k, d),
    )


@pytest.fixture
def mock_token(postgres_instance, mocker):
    return mocker.patch.object(postgres_instance, "_get_token", return_value="fake-token")


def test_connection_success(mocker, postgres_instance, mock_env_vars, mock_token):
    mock_conn = mocker.MagicMock()
    mock_connect = mocker.patch("connecthub.postgres.psycopg.connect", return_value=mock_conn)

    conn = postgres_instance.connect()

    assert conn == mock_conn
    mock_connect.assert_called_once_with(
        dbname=None, user=None, host=None, port="5432", password="fake-password"
    )


def test_connect_operational_error(mocker, postgres_instance, mock_token):
    mock_connect = mocker.patch("connecthub.postgres.psycopg.connect")
    mock_connect.side_effect = psycopg.OperationalError("Operational error")

    with pytest.raises(psycopg.OperationalError, match="Operational error"):
        postgres_instance.connect()

    assert mock_connect.call_count == 3


def test_connect_unexpected_error(mocker, postgres_instance, mock_token, caplog):
    mock_connect = mocker.patch(
        "connecthub.postgres.psycopg.connect", side_effect=Exception("Unexpected Error")
    )

    with pytest.raises(Exception, match="Unexpected Error"):
        postgres_instance.connect()

    assert mock_connect.call_count == 1
    assert "Check database status" in caplog.text


# --- Test for _get_token method


@patch("connecthub.postgres.DefaultAzureCredential")
def test_get_token_success(mock_cred, postgres_instance):
    mock_token = MagicMock()
    mock_token.token = "fake_token"
    mock_token.expires_on = 9999999999
    mock_cred.return_value.get_token.return_value = mock_token

    token = postgres_instance._get_token()

    assert (
        token == "fake_token"
    )  # urllib.parse.quote_plus("fake_token") = "fake_token" since it's ASCII safe
    assert postgres_instance._cached_token == "fake_token"
    assert postgres_instance._token_expiry == 9999999999
    mock_cred.return_value.get_token.assert_called_once_with(
        "https://ossrdbms-aad.database.windows.net/.default"
    )


@patch("connecthub.postgres.DefaultAzureCredential")
def test_get_token_failure(mock_cred, postgres_instance, caplog):
    mock_cred.return_value.get_token.side_effect = ClientAuthenticationError("auth failed")

    with pytest.raises(ClientAuthenticationError):
        postgres_instance._get_token()

    assert "Failed to get Azure AD token" in caplog.text
