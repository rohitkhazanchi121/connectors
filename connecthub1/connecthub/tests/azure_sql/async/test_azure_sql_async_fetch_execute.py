from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest

from connecthub.azure_sql_async import AsyncAzureSQLPool


@pytest.fixture
def async_azure_sql(monkeypatch):
    monkeypatch.setenv("AZURE_SQL_DATABASE", "test_db")
    monkeypatch.setenv("AZURE_SQL_USERNAME", "test_username")
    monkeypatch.setenv("AZURE_SQL_HOST", "test-server.database.windows.net")
    monkeypatch.setenv("AZURE_SQL_PORT", "1433")
    monkeypatch.setenv("AZURE_SQL_PASSWORD", "test_password")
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


def test_init(async_azure_sql):
    assert async_azure_sql.db_config.dbname == "test_db"
    assert async_azure_sql.db_config.user == "test_username"
    assert async_azure_sql.db_config.host == "test-server.database.windows.net"
    assert async_azure_sql.db_config.port == 1433


@pytest.mark.asyncio
async def test_async_execute_query_success(mocker, async_azure_sql, mock_async_pool):
    mock_pool, mock_conn, mock_cursor = mock_async_pool

    # No result set (INSERT/UPDATE)
    mock_cursor.description = None

    mocker.patch.object(async_azure_sql, "_get_pool", return_value=mock_pool)

    result = await async_azure_sql.async_execute_query("INSERT INTO table_name VALUES (?)", (1,))

    mock_cursor.execute.assert_called_once_with("INSERT INTO table_name VALUES (?)", (1,))
    assert result == ([], [])


@pytest.mark.asyncio
async def test_async_execute_query_fetch_success(mocker, async_azure_sql, mock_async_pool):
    mock_pool, mock_conn, mock_cursor = mock_async_pool

    # Simulate a SELECT that returns rows
    mock_cursor.description = [("id",), ("value",)]
    mock_cursor.fetchall.return_value = [(1, "one"), (2, "two")]

    mocker.patch.object(async_azure_sql, "_get_pool", return_value=mock_pool)

    rows, columns = await async_azure_sql.async_execute_query(
        "SELECT id, value FROM table_name", ()
    )

    assert columns == ["id", "value"]
    assert rows == [(1, "one"), (2, "two")]
    mock_cursor.execute.assert_called_once_with("SELECT id, value FROM table_name", ())


@pytest.mark.asyncio
async def test_async_execute_query_success_with_file(mocker, async_azure_sql, mock_async_pool):
    mock_pool, mock_conn, mock_cursor = mock_async_pool

    mock_cursor.description = None

    mocker.patch.object(async_azure_sql, "_get_pool", return_value=mock_pool)
    mocker.patch.object(
        async_azure_sql.utilities, "read_file", return_value="SELECT id, value from test"
    )

    await async_azure_sql.async_execute_query("query.sql", (), is_file=True)
    mock_cursor.execute.assert_called_once_with("SELECT id, value from test", ())


@pytest.mark.asyncio
async def test_async_execute_query_with_format_params(mocker, async_azure_sql, mock_async_pool):
    mock_pool, mock_conn, mock_cursor = mock_async_pool

    mock_cursor.description = None

    mocker.patch.object(async_azure_sql, "_get_pool", return_value=mock_pool)

    await async_azure_sql.async_execute_query(
        "SELECT {columns} FROM table_name", (), format_params={"columns": "id, value"}
    )

    mock_cursor.execute.assert_called_once_with("SELECT id, value FROM table_name", ())


@pytest.mark.asyncio
async def test_async_execute_query_with_executemany(mocker, async_azure_sql, mock_async_pool):
    mock_pool, mock_conn, mock_cursor = mock_async_pool

    mock_cursor.description = None

    mocker.patch.object(async_azure_sql, "_get_pool", return_value=mock_pool)

    params = [("val1",), ("val2",)]
    await async_azure_sql.async_execute_query(
        "INSERT INTO table_name VALUES (?)", params, use_executemany=True
    )

    mock_cursor.executemany.assert_called_once_with("INSERT INTO table_name VALUES (?)", params)


@pytest.mark.asyncio
async def test_async_execute_query_exception_general(mocker, async_azure_sql, mock_async_pool):
    mock_pool, mock_conn, mock_cursor = mock_async_pool

    mock_cursor.execute.side_effect = Exception("General error")

    mocker.patch.object(async_azure_sql, "_get_pool", return_value=mock_pool)

    with pytest.raises(Exception, match="General error"):
        await async_azure_sql.async_execute_query("INSERT INTO table_name VALUES (?)", (1,))

    assert mock_cursor.execute.call_count == 1


@pytest.mark.asyncio
async def test_async_execute_query_retries_on_error(mocker, async_azure_sql, mock_async_pool):
    mock_pool, mock_conn, mock_cursor = mock_async_pool

    mock_cursor.execute.side_effect = Exception("Transient error")

    mocker.patch.object(async_azure_sql, "_get_pool", return_value=mock_pool)
    mocker.patch("asyncio.sleep", new_callable=AsyncMock)

    with pytest.raises(Exception, match="Transient error"):
        await async_azure_sql.async_execute_query(
            query_or_filename="INSERT INTO table_name VALUES (?)",
            query_params=(1,),
            max_retries=3,
            delay_cap=1,
        )

    # Ensure retry happened 3 times
    assert mock_cursor.execute.call_count == 3


@pytest.mark.asyncio
async def test_close_pool(mocker, async_azure_sql):
    mock_pool = mocker.AsyncMock()
    async_azure_sql._pool = mock_pool

    await async_azure_sql.close_pool()

    mock_pool.close.assert_called_once()
    mock_pool.wait_closed.assert_called_once()
    assert async_azure_sql._pool is None


@pytest.mark.asyncio
async def test_close_pool_when_none(async_azure_sql):
    """close_pool() is a no-op when no pool exists."""
    assert async_azure_sql._pool is None
    await async_azure_sql.close_pool()
    assert async_azure_sql._pool is None
