import os
from unittest.mock import mock_open, patch

import pytest

from connecthub.databricks_connect import Databricks

mock_env = {  # Mock environment variables
    "AZURE_TENANT_ID": "test-tenant",
    "AZURE_CLIENT_ID": "test-client",
    "AZURE_CLIENT_SECRET": "test-secret",
    "DB_SERVER_HOSTNAME": "test-host",
    "DB_HTTP_PATH": "test-path",
}


@patch.dict(os.environ, mock_env)
@patch("builtins.open", new_callable=mock_open, read_data="SELECT * FROM test;")
def test_read_sql_file(mock_file):
    db = Databricks()
    query = db._read_sql_file("test.sql")
    assert query == "SELECT * FROM test;"
    mock_file.assert_called_once_with("test.sql")


@patch.dict(os.environ, mock_env)
@patch("builtins.open", side_effect=FileNotFoundError("File not found"))
def test_read_sql_file_not_found_exception(mock_file):
    db = Databricks()
    with pytest.raises(FileNotFoundError) as context:
        db._read_sql_file("missing.sql")

        assert any("File not found" in str(context.exception))


@patch.dict(os.environ, mock_env)
@patch("builtins.open", side_effect=Exception("Error reading SQL file"))
def test_read_sql_file_other_exception(mock_file):
    db = Databricks()
    with pytest.raises(Exception) as context:
        db._read_sql_file("missing.sql")
        assert any("Error reading SQL file" in str(context.exception))
