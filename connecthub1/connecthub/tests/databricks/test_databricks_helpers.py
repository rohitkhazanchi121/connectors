import os
import time
from unittest.mock import MagicMock

import pytest

from connecthub.helpers.custom_token_cache import CustomTokenCache
from connecthub.helpers.databricks import (
    build_sqlalchemy_databricks_url,
    create_databricks_token_cache,
)
from connecthub.helpers.dbconfig import DBConfig, DBDriver

mock_env = {
    "DATABRICKS_TOKEN_SCOPE": "https://test/.default",
}


def databricks_config(**overrides):
    values = {
        "driver": DBDriver.DATABRICKS,
        "host": "test-host",
        "http_path": "test-path",
        "catalog": "main",
        "db_schema": "test_schema",
        "azure_tenant_id": "test-tenant",
        "azure_client_id": "test-client",
        "azure_client_secret": "test-secret",
    }
    values.update(overrides)
    return DBConfig(**values)


def test_create_databricks_token_cache_from_config(mocker):
    mocker.patch.dict(os.environ, mock_env)
    mock_credential = mocker.patch("connecthub.helpers.databricks.ClientSecretCredential")
    cfg = databricks_config()

    cache = create_databricks_token_cache(cfg)

    assert isinstance(cache, CustomTokenCache)
    assert cache._scope == "https://test/.default"
    mock_credential.assert_called_once_with(
        tenant_id="test-tenant",
        client_id="test-client",
        client_secret="test-secret",
    )


def test_databricks_token_cache_uses_custom_token_cache_behavior(mocker):
    mocker.patch.dict(os.environ, mock_env)
    mock_token = MagicMock(token="test-token", expires_on=int(time.time()) + 3600)
    mock_credential = mocker.patch("connecthub.helpers.databricks.ClientSecretCredential")
    mock_credential.return_value.get_token.return_value = mock_token
    cfg = databricks_config()

    cache = create_databricks_token_cache(cfg)

    assert cache.get_raw_token() == "test-token"
    assert cache.get_raw_token() == "test-token"
    mock_credential.assert_called_once()
    mock_credential.return_value.get_token.assert_called_once_with("https://test/.default")


def test_databricks_token_cache_raises_token_errors(mocker):
    mocker.patch.dict(os.environ, mock_env)
    mock_credential = mocker.patch("connecthub.helpers.databricks.ClientSecretCredential")
    mock_credential.return_value.get_token.side_effect = RuntimeError("Token error")
    cfg = databricks_config()

    cache = create_databricks_token_cache(cfg)

    with pytest.raises(RuntimeError, match="Token error"):
        cache.get_raw_token()


def test_create_databricks_token_cache_missing_scope(mocker):
    mocker.patch.dict(os.environ, {}, clear=True)
    cfg = databricks_config()

    with pytest.raises(RuntimeError, match="DATABRICKS_TOKEN_SCOPE"):
        create_databricks_token_cache(cfg)


def test_build_sqlalchemy_databricks_url():
    cfg = databricks_config()

    url = build_sqlalchemy_databricks_url(cfg, "test-token")

    assert url.drivername == "databricks"
    assert url.username == "token"
    assert url.password == "test-token"
    assert url.host == "test-host"
    assert url.query["http_path"] == "test-path"
    assert url.query["catalog"] == "main"
    assert url.query["schema"] == "test_schema"
