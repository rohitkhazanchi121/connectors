from contextlib import asynccontextmanager

import psycopg
import pytest

# from connecthub.postgres import Postgres
from connecthub.postgres_async import AsyncPostgres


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
    return AsyncPostgres()
    # return Postgres()


@pytest.fixture
def mock_async_connection_pool(mocker):
    mock_pool = mocker.AsyncMock()
    mock_conn = mocker.AsyncMock()
    mock_cursor = mocker.AsyncMock()
    mock_copy = mocker.AsyncMock()

    @asynccontextmanager
    async def mock_cursor_fn():
        yield mock_cursor

    mock_conn.cursor = mocker.MagicMock(side_effect=mock_cursor_fn)
    mock_cursor.__aenter__.return_value = mock_cursor
    mock_cursor.__aexit__.return_value = None

    @asynccontextmanager
    async def mock_copy_fn(*args, **kwargs):
        yield mock_copy

    mock_cursor.copy = mocker.MagicMock(side_effect=mock_copy_fn)
    mock_copy.__aenter__.return_value = mock_copy
    mock_copy.__aexit__.return_value = None

    @asynccontextmanager
    async def mock_connection():
        yield mock_conn

    mock_pool.connection = mocker.MagicMock(side_effect=mock_connection)
    mock_conn.__aenter__.return_value = mock_conn
    mock_conn.__aexit__.return_value = None

    return mock_pool, mock_conn, mock_cursor, mock_copy


@pytest.mark.asyncio
async def test_async_bulk_insert_success(mocker, postgres_instance, mock_async_connection_pool):
    mock_pool, mock_conn, mock_cursor, mock_copy = mock_async_connection_pool

    table_name = "test_table"
    table_col_name = ["id", "value"]
    chunk = [(1, "one"), (2, "two")]

    # Patch the internal _get_async_pool method
    mocker.patch.object(postgres_instance, "_get_async_pool", return_value=mock_pool)

    await postgres_instance.async_bulk_insert(table_name, table_col_name, chunk)
    # Assertions
    mock_pool.connection.assert_called_once()
    mock_cursor.copy.assert_called_once()
    assert mock_copy.write.call_count > 0


@pytest.mark.asyncio
async def test_async_bulk_insert_without_existing_pool(
    mocker, postgres_instance, mock_async_connection_pool
):
    # Mock database connection pool and connection
    mock_pool, mock_conn, mock_cursor, mock_copy = mock_async_connection_pool

    mocker.patch.object(postgres_instance, "_get_async_pool", return_value=mock_pool)

    # Test parameters
    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [(1, "data1"), (2, "data2")]

    # Call the method under test
    await postgres_instance.async_bulk_insert(table_name, table_col_name, chunk)

    # Assertions
    mock_pool.connection.assert_called_once()
    mock_conn.cursor.assert_called_once()
    expected_query = """
    COPY test_table (col1, col2) FROM STDIN WITH (FORMAT csv, DELIMITER E'\t')
    """.strip().replace("\n", " ")

    actual_query = mock_cursor.copy.call_args[0][0].strip().replace("\n", " ")

    assert actual_query == expected_query
    mock_copy.write.assert_called()


@pytest.mark.asyncio
async def test_async_bulk_insert_operational_error(
    mocker, postgres_instance, mock_async_connection_pool
):
    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [[1, "data1"], [2, "data2"]]
    mock_pool, mock_conn, mock_cursor, mock_copy = mock_async_connection_pool

    mock_cursor.copy.side_effect = psycopg.OperationalError("Connection error")

    mocker.patch.object(postgres_instance, "_get_async_pool", return_value=mock_pool)
    with pytest.raises(psycopg.OperationalError):
        await postgres_instance.async_bulk_insert(table_name, table_col_name, chunk)

    # mock_cursor.__aexit__.assert_called_once()
    # mock_conn.__aexit__.assert_called_once()


@pytest.mark.asyncio
async def test_async_bulk_insert_database_error(
    mocker, postgres_instance, mock_async_connection_pool
):
    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [[1, "data1"], [2, "data2"]]

    mock_pool, mock_conn, mock_cursor, mock_copy = mock_async_connection_pool

    mock_conn.cursor.side_effect = psycopg.DatabaseError("Error with Database")

    mocker.patch.object(postgres_instance, "_get_async_pool", return_value=mock_pool)
    with pytest.raises(psycopg.DatabaseError, match="Error with Database"):
        await postgres_instance.async_bulk_insert(table_name, table_col_name, chunk)

    # mock_conn.__aexit__.assert_called_once()


@pytest.mark.asyncio
async def test_async_bulk_insert_memory_error(
    mocker, postgres_instance, mock_async_connection_pool
):
    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [[1, "data1"], [2, "data2"]]

    mock_pool, mock_conn, mock_cursor, mock_copy = mock_async_connection_pool

    mock_cursor.copy.side_effect = MemoryError("Memory error")

    mocker.patch.object(postgres_instance, "_get_async_pool", return_value=mock_pool)
    with pytest.raises(MemoryError, match="Memory error"):
        await postgres_instance.async_bulk_insert(table_name, table_col_name, chunk)


@pytest.mark.asyncio
async def test_async_bulk_insert_exception(mocker, postgres_instance, mock_async_connection_pool):
    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [[1, "data1"], [2, "data2"]]
    mock_pool, mock_conn, mock_cursor, mock_copy = mock_async_connection_pool

    mock_cursor.copy.side_effect = Exception("Unexpected error ")

    mocker.patch.object(postgres_instance, "_get_async_pool", return_value=mock_pool)
    with pytest.raises(Exception, match="Unexpected error "):
        await postgres_instance.async_bulk_insert(table_name, table_col_name, chunk)
