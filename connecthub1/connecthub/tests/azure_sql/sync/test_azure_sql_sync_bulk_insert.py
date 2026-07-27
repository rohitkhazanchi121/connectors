import pyodbc
import pytest

from connecthub.azure_sql_sync import SyncAzureSQLClient


class BulkInsertTestError(Exception):
    pass


@pytest.fixture(autouse=True)
def env_vars(monkeypatch):
    monkeypatch.setenv("AZURE_SQL_DATABASE", "testdb")
    monkeypatch.setenv("AZURE_SQL_USERNAME", "testuser")
    monkeypatch.setenv("AZURE_SQL_HOST", "test-server.database.windows.net")
    monkeypatch.setenv("AZURE_SQL_PORT", "1433")
    monkeypatch.setenv("AZURE_SQL_PASSWORD", "testpassword")
    yield


@pytest.fixture
def azure_sql_instance():
    return SyncAzureSQLClient()


@pytest.fixture
def mock_azure_sql_connection(mocker):
    mock_conn = mocker.MagicMock()
    mock_cursor = mocker.MagicMock()

    mock_conn.cursor.return_value.__enter__ = mocker.MagicMock(return_value=mock_cursor)
    mock_conn.cursor.return_value.__exit__ = mocker.MagicMock(return_value=None)

    yield mock_conn, mock_cursor


def test_sync_bulk_insert_success(mocker, azure_sql_instance, mock_azure_sql_connection):
    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [[1, "data1"], [2, "data2"]]

    mock_conn, mock_cursor = mock_azure_sql_connection

    mocker.patch.object(azure_sql_instance, "connect", return_value=mock_conn)
    azure_sql_instance.sync_bulk_insert(table_name, table_col_name, chunk)

    mock_conn.cursor.assert_called_once()
    mock_cursor.executemany.assert_called_once()
    mock_conn.commit.assert_called_once()
    mock_conn.close.assert_called_once()


def test_sync_bulk_insert_operational_error(mocker, azure_sql_instance, mock_azure_sql_connection):
    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [[1, "data1"], [2, "data2"]]

    mock_conn, mock_cursor = mock_azure_sql_connection
    mock_cursor.executemany.side_effect = pyodbc.OperationalError("Connection error")

    mocker.patch.object(azure_sql_instance, "connect", return_value=mock_conn)
    with pytest.raises(pyodbc.OperationalError):
        azure_sql_instance.sync_bulk_insert(table_name, table_col_name, chunk)


def test_sync_bulk_insert_database_error(mocker, azure_sql_instance, mock_azure_sql_connection):
    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [[1, "data1"], [2, "data2"]]

    mock_conn, mock_cursor = mock_azure_sql_connection
    mock_cursor.executemany.side_effect = pyodbc.DatabaseError("Error with Database")

    mocker.patch.object(azure_sql_instance, "connect", return_value=mock_conn)
    with pytest.raises(pyodbc.DatabaseError, match="Error with Database"):
        azure_sql_instance.sync_bulk_insert(table_name, table_col_name, chunk)


def test_sync_bulk_insert_general_error(mocker, azure_sql_instance, mock_azure_sql_connection):
    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [[1, "data1"], [2, "data2"]]

    mock_conn, mock_cursor = mock_azure_sql_connection
    mock_cursor.executemany.side_effect = BulkInsertTestError("Unexpected error")
    mocker.patch.object(azure_sql_instance, "connect", return_value=mock_conn)
    with pytest.raises(BulkInsertTestError):
        azure_sql_instance.sync_bulk_insert(table_name, table_col_name, chunk)
