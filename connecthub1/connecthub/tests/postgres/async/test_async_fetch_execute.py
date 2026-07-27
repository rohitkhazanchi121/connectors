from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest
from psycopg.errors import DatabaseError

from connecthub.postgres_async import AsyncPostgres


@pytest.fixture
def async_postgres(monkeypatch):
    monkeypatch.setenv("PG_DATABASE", "test_db")
    monkeypatch.setenv("PG_USERNAME", "test_username")
    monkeypatch.setenv("PG_HOST", "test_host")
    monkeypatch.setenv("PG_PORT", "5432")
    monkeypatch.setenv("PG_PASSWORD", "test_password")
    return AsyncPostgres()


@pytest.fixture
def mock_async_connection_pool(mocker):
    mock_pool = mocker.AsyncMock()
    mock_conn = mocker.AsyncMock()
    mock_cursor = mocker.AsyncMock()
    mock_tans = mocker.AsyncMock()

    @asynccontextmanager
    async def mock_cursor_fn():
        yield mock_cursor

    mock_conn.cursor = mocker.MagicMock(side_effect=mock_cursor_fn)
    mock_cursor.__aenter__.return_value = mock_cursor
    mock_cursor.__aexit__.return_value = None

    @asynccontextmanager
    async def mock_trans_fn():
        yield mock_tans

    mock_conn.transaction = mocker.MagicMock(side_effect=mock_trans_fn)
    mock_tans.__aenter__.return_value = mock_tans
    mock_tans.__aexit__.return_value = None

    @asynccontextmanager
    async def mock_connection():
        yield mock_conn

    mock_pool.connection = mocker.MagicMock(side_effect=mock_connection)
    mock_conn.__aenter__.return_value = mock_conn
    mock_conn.__aexit__.return_value = None

    return mock_pool, mock_conn, mock_cursor, mock_tans


def test_init(async_postgres):
    assert async_postgres.db_config.dbname == "test_db"
    assert async_postgres.db_config.user == "test_username"
    assert async_postgres.db_config.host == "test_host"
    assert async_postgres.db_config.port == 5432


@pytest.mark.asyncio
async def test_async_reconnect_failed(caplog):
    await AsyncPostgres.async_reconnect_failed(60)

    assert any(
        "Couldnt get asynchronous connection to database despite retries and reached RECONNECT_TIMEOUT: 60s"
        in message
        for message in caplog.text.split("\n")
    ), "Expected Error not found in logs"


@pytest.mark.asyncio
async def test_async_execute_query_success_with_file(
    mocker, async_postgres, mock_async_connection_pool
):
    mock_async_pool, mock_async_conn, mock_async_cursor, mock_async_trans = (
        mock_async_connection_pool
    )

    mocker.patch.object(async_postgres, "initialize_async_pool", return_value=mock_async_pool)
    mocker.patch.object(
        async_postgres.utilities, "read_file", return_value="SELECT id, value from test"
    )
    await async_postgres.async_execute_query("query.sql", (), is_file=True)
    mock_async_cursor.execute.assert_called_once_with("SELECT id, value from test", ())


@pytest.mark.asyncio
async def test_async_execute_query_success(mocker, async_postgres, mock_async_connection_pool):
    mock_async_pool, mock_async_conn, mock_async_cursor, mock_async_trans = (
        mock_async_connection_pool
    )

    mocker.patch.object(async_postgres, "initialize_async_pool", return_value=mock_async_pool)

    # Clear singleton for test isolation
    AsyncPostgres._async_pool_singleton = None

    # Run the method
    await async_postgres.async_execute_query("INSERT INTO table VALUES (%s)", (1,))

    # Validate the execution
    mock_async_cursor.execute.assert_called_once_with("INSERT INTO table VALUES (%s)", (1,))


@pytest.mark.asyncio
async def test_async_execute_exception_others(mocker, async_postgres, mock_async_connection_pool):
    mock_async_pool, mock_async_conn, mock_async_cursor, mock_async_trans = (
        mock_async_connection_pool
    )
    mock_conn_ctx = AsyncMock()
    mock_cursor_ctx = AsyncMock()

    mock_async_pool.connection.return_value = mock_conn_ctx
    mock_conn_ctx.__aenter__.return_value = mock_async_conn

    mock_async_conn.cursor.return_value = mock_cursor_ctx
    mock_cursor_ctx.__aenter__.return_value = mock_async_cursor

    mock_async_cursor.execute.side_effect = Exception("General error")

    # Patch the pool method
    mocker.patch.object(async_postgres, "_get_async_pool", return_value=mock_async_pool)

    # Execute and check the raised exception
    with pytest.raises(Exception, match="General error"):
        await async_postgres.async_execute_query("INSERT INTO table VALUES (%s)", (1,))

    assert mock_async_cursor.execute.call_count == 1


@pytest.mark.asyncio
async def test_async_execute_database_exception(mocker, async_postgres, mock_async_connection_pool):
    mock_async_pool, mock_async_conn, mock_async_cursor, mock_async_trans = (
        mock_async_connection_pool
    )
    mock_conn_ctx = AsyncMock()
    mock_cursor_ctx = AsyncMock()

    mock_async_pool.connection.return_value = mock_conn_ctx
    mock_conn_ctx.__aenter__.return_value = mock_async_conn

    mock_async_conn.cursor.return_value = mock_cursor_ctx
    mock_cursor_ctx.__aenter__.return_value = mock_async_cursor

    mock_async_cursor.execute.side_effect = DatabaseError("Operational error")

    # Patch the pool method
    mocker.patch.object(async_postgres, "_get_async_pool", return_value=mock_async_pool)

    # Execute and check the raised exception
    with pytest.raises(Exception, match="Operational error"):
        await async_postgres.async_execute_query(
            query_or_filename="INSERT INTO table VALUES (%s)",
            query_params=(1,),
            max_retries=3,
            delay_cap=1,
        )

    # Ensure retry happened 3 times
    assert mock_async_cursor.execute.call_count == 3
