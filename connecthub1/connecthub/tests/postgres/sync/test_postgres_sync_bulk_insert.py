import psycopg
import pytest

from connecthub.postgres_sync import SyncPostgres


class BulkInsertTestError(Exception):
    pass


@pytest.fixture(autouse=True)
def env_vars(monkeypatch):
    # Provide required PG_* env vars for both sync and async classes
    monkeypatch.setenv("PG_DATABASE", "testdb")
    monkeypatch.setenv("PG_USERNAME", "testuser")
    monkeypatch.setenv("PG_HOST", "localhost")
    monkeypatch.setenv("PG_PORT", "5432")
    monkeypatch.setenv("PG_PASSWORD", "testpassword")
    yield


@pytest.fixture
def postgres_instance():
    return SyncPostgres()


def test_sync_bulk_insert_success(mocker, postgres_instance, mock_sync_connection_pool):
    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [[1, "data1"], [2, "data2"]]

    mock_sync_pool, mock_connection, mock_cursor, mock_copy = mock_sync_connection_pool

    mocker.patch.object(postgres_instance, "_get_sync_pool", return_value=mock_sync_pool)
    postgres_instance.sync_bulk_insert(table_name, table_col_name, chunk)

    mock_sync_pool.connection.assert_called_once()
    mock_connection.cursor.assert_called_once()
    mock_cursor.copy.assert_called_once()
    mock_connection.__exit__.assert_called_once()  # Ensure connection is properly closed
    mock_cursor.__exit__.assert_called_once()


def test_sync_bulk_insert_success_with_existing_pool(
    mocker, postgres_instance, mock_sync_connection_pool
):
    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [[1, "data1"], [2, "data2"]]

    mock_sync_pool, mock_connection, mock_cursor, mock_copy = mock_sync_connection_pool

    mocker.patch.object(postgres_instance, "_get_sync_pool", return_value=mock_sync_pool)
    postgres_instance.sync_bulk_insert(table_name, table_col_name, chunk)

    mock_sync_pool.connection.assert_called_once()
    mock_connection.cursor.assert_called_once()
    mock_cursor.copy.assert_called_once()


def test_sync_bulk_insert_operational_error(mocker, postgres_instance, mock_sync_connection_pool):
    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [[1, "data1"], [2, "data2"]]

    mock_sync_pool, mock_connection, mock_cursor, mock_copy = mock_sync_connection_pool

    mock_cursor.copy.side_effect = psycopg.OperationalError("Connection error")

    mocker.patch.object(postgres_instance, "_get_sync_pool", return_value=mock_sync_pool)
    with pytest.raises(psycopg.OperationalError):
        postgres_instance.sync_bulk_insert(table_name, table_col_name, chunk)


def test_sync_bulk_insert_general_error(mocker, postgres_instance, mock_sync_connection_pool):
    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [[1, "data1"], [2, "data2"]]

    mock_sync_pool, mock_connection, mock_cursor, mock_copy = mock_sync_connection_pool
    mock_cursor.copy.side_effect = BulkInsertTestError("Unexpected error")
    mocker.patch.object(postgres_instance, "_get_sync_pool", return_value=mock_sync_pool)
    with pytest.raises(BulkInsertTestError):
        postgres_instance.sync_bulk_insert(table_name, table_col_name, chunk)


def test_sync_bulk_insert_database_error(mocker, postgres_instance, mock_sync_connection_pool):
    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [[1, "data1"], [2, "data2"]]

    mock_sync_pool, mock_connection, mock_cursor, mock_copy = mock_sync_connection_pool

    mock_cursor.copy.side_effect = psycopg.DatabaseError("Error with Database")

    mocker.patch.object(postgres_instance, "_get_sync_pool", return_value=mock_sync_pool)
    with pytest.raises(psycopg.DatabaseError, match="Error with Database"):
        postgres_instance.sync_bulk_insert(table_name, table_col_name, chunk)


def test_sync_bulk_insert_memory_error(mocker, postgres_instance, mock_sync_connection_pool):
    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [[1, "data1"], [2, "data2"]]

    mock_sync_pool, mock_connection, mock_cursor, mock_copy = mock_sync_connection_pool

    mock_cursor.copy.side_effect = MemoryError("Memory error")

    mocker.patch.object(postgres_instance, "_get_sync_pool", return_value=mock_sync_pool)
    with pytest.raises(MemoryError, match="Memory error"):
        postgres_instance.sync_bulk_insert(table_name, table_col_name, chunk)
