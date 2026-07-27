import pyodbc
import pytest

from connecthub.azure_sql_sync import SyncAzureSQLClient


@pytest.fixture
def azure_sql(monkeypatch):
    monkeypatch.setenv("AZURE_SQL_DATABASE", "test_db")
    monkeypatch.setenv("AZURE_SQL_USERNAME", "test_username")
    monkeypatch.setenv("AZURE_SQL_HOST", "test-server.database.windows.net")
    monkeypatch.setenv("AZURE_SQL_PORT", "1433")
    monkeypatch.setenv("AZURE_SQL_PASSWORD", "test_password")
    return SyncAzureSQLClient()


@pytest.fixture
def mock_azure_sql_connection(mocker):
    mock_conn = mocker.MagicMock()
    mock_cursor = mocker.MagicMock()

    mock_conn.cursor.return_value.__enter__ = mocker.MagicMock(return_value=mock_cursor)
    mock_conn.cursor.return_value.__exit__ = mocker.MagicMock(return_value=None)

    yield mock_conn, mock_cursor


def test_init(azure_sql):
    assert azure_sql.db_config.dbname == "test_db"
    assert azure_sql.db_config.user == "test_username"
    assert azure_sql.db_config.host == "test-server.database.windows.net"
    assert azure_sql.db_config.port == 1433


def test_fetch_data_success(mocker, azure_sql, mock_azure_sql_connection):
    mock_conn, mock_cursor = mock_azure_sql_connection
    mock_cursor.fetchall.return_value = []

    mocker.patch.object(azure_sql, "connect", return_value=mock_conn)
    result = azure_sql.sync_execute_query(
        query_or_filename="SELECT * FROM table_name",
        query_params=(),
        fetch=True,
        fetch_mode="all",
    )
    assert result == []


def test_fetch_data_success_with_file(mocker, azure_sql, mock_azure_sql_connection):
    mock_conn, mock_cursor = mock_azure_sql_connection
    mock_cursor.fetchall.return_value = []

    mocker.patch.object(azure_sql, "connect", return_value=mock_conn)
    mocker.patch.object(azure_sql.utilities, "read_file", return_value="SELECT id, value from test")
    result = azure_sql.sync_execute_query(
        query_or_filename="query.sql",
        query_params=(),
        is_file=True,
        fetch=True,
        fetch_mode="all",
    )
    assert result == []
    mock_cursor.execute.assert_called_once_with("SELECT id, value from test", ())


def test_fetch_data_success_with_header(mocker, azure_sql, mock_azure_sql_connection):
    mock_conn, mock_cursor = mock_azure_sql_connection
    mock_cursor.fetchall.return_value = [(1, 2), (3, 4)]
    mock_cursor.description = [("id",), ("values",)]

    mocker.patch.object(azure_sql, "connect", return_value=mock_conn)
    result = azure_sql.sync_execute_query(
        query_or_filename="SELECT id, values FROM table_name",
        query_params=(),
        fetch=True,
        fetch_mode="all",
        with_header=True,
    )
    assert result.columns.to_list() == ["id", "values"]
    mock_cursor.execute.assert_called_once_with("SELECT id, values FROM table_name", ())


def test_fetch_data_exception_value(mocker, azure_sql, mock_azure_sql_connection):
    mock_conn, mock_cursor = mock_azure_sql_connection
    mock_cursor.fetchall.return_value = [(1, 2), (3, 4)]
    mock_cursor.description = [("id",), ("values",)]

    mocker.patch.object(azure_sql, "connect", return_value=mock_conn)
    with pytest.raises(ValueError, match="Invalid fetch_mode:"):
        azure_sql.sync_execute_query(
            query_or_filename="SELECT id, values FROM table_name",
            query_params=(),
            fetch=True,
            fetch_mode="any",
            with_header=True,
        )


def test_fetch_data_exception_database(mocker, azure_sql, mock_azure_sql_connection):
    mock_conn, mock_cursor = mock_azure_sql_connection
    mock_cursor.fetchall.side_effect = pyodbc.DatabaseError("Operational error")

    mocker.patch.object(azure_sql, "connect", return_value=mock_conn)
    with pytest.raises(pyodbc.DatabaseError, match="Operational error"):
        azure_sql.sync_execute_query(
            query_or_filename="SELECT id, values FROM table_name",
            query_params=(),
            fetch=True,
            fetch_mode="all",
            with_header=True,
        )


def test_fetch_data_exception_general(mocker, azure_sql, mock_azure_sql_connection):
    mock_conn, mock_cursor = mock_azure_sql_connection
    mock_cursor.fetchall.side_effect = Exception("General Error!!")

    mocker.patch.object(azure_sql, "connect", return_value=mock_conn)
    with pytest.raises(Exception, match="General Error!"):
        azure_sql.sync_execute_query(
            query_or_filename="SELECT id, values FROM table_name",
            query_params=(),
            fetch=True,
            fetch_mode="all",
            with_header=True,
        )


def test_execute_query_success(mocker, azure_sql, mock_azure_sql_connection):
    mock_conn, mock_cursor = mock_azure_sql_connection

    mocker.patch.object(azure_sql, "connect", return_value=mock_conn)
    azure_sql.sync_execute_query("INSERT INTO table_name VALUES (?)", (1,))
    mock_cursor.execute.assert_called_once_with("INSERT INTO table_name VALUES (?)", (1,))


def test_execute_query_success_with_file(mocker, azure_sql, mock_azure_sql_connection):
    mock_conn, mock_cursor = mock_azure_sql_connection

    mocker.patch.object(azure_sql, "connect", return_value=mock_conn)
    mocker.patch.object(azure_sql.utilities, "read_file", return_value="SELECT id, value from test")
    azure_sql.sync_execute_query("query.sql", (), is_file=True)
    mock_cursor.execute.assert_called_once_with("SELECT id, value from test", ())


def test_execute_query_exception_database(mocker, azure_sql, mock_azure_sql_connection):
    mock_conn, mock_cursor = mock_azure_sql_connection
    mock_cursor.execute.side_effect = pyodbc.DatabaseError("Operational error")

    mocker.patch.object(azure_sql, "connect", return_value=mock_conn)
    with pytest.raises(pyodbc.DatabaseError, match="Operational error"):
        azure_sql.sync_execute_query("INSERT INTO table_name VALUES (?)", (1,))


def test_execute_query_exception_others(mocker, azure_sql, mock_azure_sql_connection):
    mock_conn, mock_cursor = mock_azure_sql_connection
    mock_cursor.execute.side_effect = Exception("General error")

    mocker.patch.object(azure_sql, "connect", return_value=mock_conn)
    with pytest.raises(Exception, match="General error"):
        azure_sql.sync_execute_query("INSERT INTO table_name VALUES (?)", (1,))
