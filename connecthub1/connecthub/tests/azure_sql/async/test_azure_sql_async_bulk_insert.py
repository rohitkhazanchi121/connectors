from contextlib import asynccontextmanager

import pytest

from connecthub.azure_sql_async import AsyncAzureSQLPool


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
    return AsyncAzureSQLPool()


@pytest.fixture
def mock_async_pool(mocker):
    """
    Mock the aioodbc pool → connection → cursor chain.

    aioodbc uses `pool.acquire()` as an async context manager,
    and `conn.cursor()` as an async context manager.
    """
    mock_pool = mocker.AsyncMock()
    mock_conn = mocker.AsyncMock()
    mock_cursor = mocker.AsyncMock()

    @asynccontextmanager
    async def mock_cursor_fn():
        yield mock_cursor

    mock_conn.cursor = mocker.MagicMock(side_effect=mock_cursor_fn)
    mock_cursor.__aenter__.return_value = mock_cursor
    mock_cursor.__aexit__.return_value = None

    @asynccontextmanager
    async def mock_acquire():
        yield mock_conn

    mock_pool.acquire = mocker.MagicMock(side_effect=mock_acquire)
    mock_conn.__aenter__.return_value = mock_conn
    mock_conn.__aexit__.return_value = None

    return mock_pool, mock_conn, mock_cursor


@pytest.mark.asyncio
async def test_async_bulk_insert_success(mocker, azure_sql_instance, mock_async_pool):
    mock_pool, mock_conn, mock_cursor = mock_async_pool

    table_name = "test_table"
    table_col_name = ["id", "value"]
    chunk = [(1, "one"), (2, "two")]

    mocker.patch.object(azure_sql_instance, "_get_pool", return_value=mock_pool)

    await azure_sql_instance.async_bulk_insert(table_name, table_col_name, chunk)

    # Verify the INSERT query was built correctly
    expected_query = "INSERT INTO test_table (id, value) VALUES (?, ?)"
    mock_cursor.executemany.assert_called_once_with(expected_query, chunk)
    mock_conn.commit.assert_called_once()


@pytest.mark.asyncio
async def test_async_bulk_insert_builds_correct_query(mocker, azure_sql_instance, mock_async_pool):
    mock_pool, mock_conn, mock_cursor = mock_async_pool

    table_name = "sensor_readings"
    table_col_name = ["sensor_id", "data_source", "timestamp", "fill_type", "reading"]
    chunk = [("temp_01", "historian", "2025-01-01T00:00:00", "latest", 87.3)]

    mocker.patch.object(azure_sql_instance, "_get_pool", return_value=mock_pool)

    await azure_sql_instance.async_bulk_insert(table_name, table_col_name, chunk)

    expected_query = (
        "INSERT INTO sensor_readings "
        "(sensor_id, data_source, timestamp, fill_type, reading) "
        "VALUES (?, ?, ?, ?, ?)"
    )
    mock_cursor.executemany.assert_called_once_with(expected_query, chunk)


@pytest.mark.asyncio
async def test_async_bulk_insert_operational_error(mocker, azure_sql_instance, mock_async_pool):
    mock_pool, mock_conn, mock_cursor = mock_async_pool

    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [(1, "data1"), (2, "data2")]

    mock_cursor.executemany.side_effect = Exception("Connection error")

    mocker.patch.object(azure_sql_instance, "_get_pool", return_value=mock_pool)

    with pytest.raises(Exception, match="Connection error"):
        await azure_sql_instance.async_bulk_insert(table_name, table_col_name, chunk)


@pytest.mark.asyncio
async def test_async_bulk_insert_database_error(mocker, azure_sql_instance, mock_async_pool):
    mock_pool, mock_conn, mock_cursor = mock_async_pool

    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [(1, "data1"), (2, "data2")]

    mock_cursor.executemany.side_effect = Exception("Error with Database")

    mocker.patch.object(azure_sql_instance, "_get_pool", return_value=mock_pool)

    with pytest.raises(Exception, match="Error with Database"):
        await azure_sql_instance.async_bulk_insert(table_name, table_col_name, chunk)


@pytest.mark.asyncio
async def test_async_bulk_insert_general_exception(mocker, azure_sql_instance, mock_async_pool):
    mock_pool, mock_conn, mock_cursor = mock_async_pool

    table_name = "test_table"
    table_col_name = ["col1", "col2"]
    chunk = [(1, "data1"), (2, "data2")]

    mock_cursor.executemany.side_effect = Exception("Unexpected error")

    mocker.patch.object(azure_sql_instance, "_get_pool", return_value=mock_pool)

    with pytest.raises(Exception, match="Unexpected error"):
        await azure_sql_instance.async_bulk_insert(table_name, table_col_name, chunk)
