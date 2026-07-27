import os
import time
from unittest.mock import MagicMock, patch

import pytest

from connecthub.databricks_connect import Databricks

mock_env = {
    "AZURE_TENANT_ID": "test-tenant",
    "AZURE_CLIENT_ID": "test-client",
    "AZURE_CLIENT_SECRET": "test-secret",
    "DATABRICKS_TOKEN_SCOPE": "https://test/.default",
    "DB_SERVER_HOSTNAME": "test-host",
    "DB_HTTP_PATH": "test-path",
}


@patch.dict(os.environ, mock_env)
def test_missing_env_variables():
    with patch.dict(os.environ, {}, clear=True):
        with pytest.raises(
            RuntimeError,
            match="Environment variable 'AZURE_TENANT_ID' is not set.",
        ):
            Databricks()


@patch.dict(os.environ, mock_env)
@patch("connecthub.databricks_connect.ClientSecretCredential")
def test_get_token(mock_cred):
    mock_token = MagicMock()
    mock_token.token = "test-token"
    mock_token.expires_on = time.time() + 3600
    mock_cred.return_value.get_token.return_value = mock_token

    db = Databricks()
    token = db._get_token()

    assert token == "test-token"
    mock_cred.assert_called_once()


@patch.dict(os.environ, mock_env)
@patch("connecthub.databricks_connect.ClientSecretCredential")
def test_get_token_exception(mock_cred):
    mock_cred.return_value.get_token.side_effect = RuntimeError("Token error")

    db = Databricks()

    with pytest.raises(RuntimeError, match="Token error"):
        db._get_token()


@patch.dict(os.environ, mock_env)
@patch("connecthub.databricks_connect.dbsql.connect")
@patch.object(Databricks, "_get_token", return_value="test-token")
def test_connect(mock_get_token, mock_connect):
    mock_conn = MagicMock()
    mock_connect.return_value = mock_conn

    db = Databricks()
    conn = db._connect()

    assert conn == mock_conn
    mock_connect.assert_called_once()


@patch.dict(os.environ, mock_env)
@patch("connecthub.databricks_connect.dbsql.connect")
@patch.object(Databricks, "_get_token", return_value="test-token")
def test_connect_exception(mock_get_token, mock_connect):
    mock_connect.side_effect = RuntimeError("Connection error")

    db = Databricks()

    with pytest.raises(RuntimeError, match="Connection error"):
        db._connect()


@patch.dict(os.environ, mock_env)
@patch.object(Databricks, "_connect", return_value=MagicMock())
def test_get_connection_existing_connection(mock_connect):
    db = Databricks()

    existing_connection = MagicMock()
    type(db)._connect_singleton = existing_connection
    db._token_expiry = time.time() + 3600

    connection = db._get_connection()

    assert connection == existing_connection
    mock_connect.assert_not_called()


@patch.dict(os.environ, mock_env)
@patch.object(Databricks, "_connect", return_value=MagicMock())
def test_get_connection_new_connection(mock_connect):
    db = Databricks()
    type(db)._connect_singleton = None

    connection = db._get_connection()

    assert connection == mock_connect.return_value
    mock_connect.assert_called_once()
