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
def azure_sql():
    AsyncAzureSQLPool._pool_singleton = None  # reset before test
    instance = AsyncAzureSQLPool()
    yield instance
    AsyncAzureSQLPool._pool_singleton = None  # reset after test


@pytest.mark.asyncio
async def test_get_pool_creates_pool_on_first_call(mocker, azure_sql):
    """_get_pool() calls aioodbc.create_pool on first invocation."""
    mock_pool = mocker.MagicMock()
    mock_create_pool = mocker.patch(
        "connecthub.azure_sql_async.aioodbc.create_pool",
        new_callable=mocker.AsyncMock,
        return_value=mock_pool,
    )

    pool = await azure_sql._get_pool()

    assert pool == mock_pool
    mock_create_pool.assert_called_once()
    call_kwargs = mock_create_pool.call_args
    assert call_kwargs.kwargs.get("minsize") == 1
    assert call_kwargs.kwargs.get("maxsize") == 10


@pytest.mark.asyncio
async def test_get_pool_returns_cached_pool(mocker, azure_sql):
    """_get_pool() returns the same pool on subsequent calls."""
    mock_pool = mocker.MagicMock()
    mocker.patch(
        "connecthub.azure_sql_async.aioodbc.create_pool",
        new_callable=mocker.AsyncMock,
        return_value=mock_pool,
    )

    pool1 = await azure_sql._get_pool()
    pool2 = await azure_sql._get_pool()

    assert pool1 is pool2


@pytest.mark.asyncio
async def test_get_pool_custom_sizes(mocker, monkeypatch):
    """_get_pool() passes custom min_size/max_size from db_config."""
    monkeypatch.setenv("AZURE_SQL_DATABASE", "testdb")
    monkeypatch.setenv("AZURE_SQL_USERNAME", "testuser")
    monkeypatch.setenv("AZURE_SQL_HOST", "test-server.database.windows.net")
    monkeypatch.setenv("AZURE_SQL_PORT", "1433")
    monkeypatch.setenv("AZURE_SQL_PASSWORD", "testpassword")

    AsyncAzureSQLPool._pool_singleton = None
    azure_sql = AsyncAzureSQLPool(min_size=3, max_size=15)

    mock_pool = mocker.MagicMock()
    mock_create_pool = mocker.patch(
        "connecthub.azure_sql_async.aioodbc.create_pool",
        new_callable=mocker.AsyncMock,
        return_value=mock_pool,
    )

    await azure_sql._get_pool()

    call_kwargs = mock_create_pool.call_args
    assert call_kwargs.kwargs.get("minsize") == 3
    assert call_kwargs.kwargs.get("maxsize") == 15


@pytest.mark.asyncio
async def test_get_pool_dsn_contains_server(mocker, azure_sql):
    """_get_pool() passes a DSN containing the server host."""
    mock_pool = mocker.MagicMock()
    mock_create_pool = mocker.patch(
        "connecthub.azure_sql_async.aioodbc.create_pool",
        new_callable=mocker.AsyncMock,
        return_value=mock_pool,
    )

    await azure_sql._get_pool()

    call_kwargs = mock_create_pool.call_args
    dsn = call_kwargs.kwargs.get("dsn")
    assert "SERVER=test-server.database.windows.net,1433" in dsn
    assert "DATABASE=testdb" in dsn


def test_connection_string_delegates_to_helper(azure_sql):
    """The async pool's _build_connection_string() delegates to the shared helper,
    so the driver name uses real space (no '+' encoding)"""
    from connecthub.helpers.azure_sql import build_odbc_connection_string

    conn_str = azure_sql._build_connection_string()
    assert conn_str == build_odbc_connection_string(azure_sql.db_config)
    assert "DRIVER={ODBC Driver 18 for SQL Server}" in conn_str
    assert "+" not in conn_str


@pytest.mark.asyncio
async def test_close_pool_closes_and_waits(mocker, azure_sql):
    """close_pool() calls close() and wait_closed() on the pool."""
    mock_pool = mocker.AsyncMock()
    azure_sql._pool = mock_pool

    await azure_sql.close_pool()

    mock_pool.close.assert_called_once()
    mock_pool.wait_closed.assert_called_once()
    assert azure_sql._pool is None


@pytest.mark.asyncio
async def test_close_pool_noop_when_no_pool(azure_sql):
    """close_pool() does nothing if no pool was created."""
    assert azure_sql._pool is None
    await azure_sql.close_pool()
    assert azure_sql._pool is None


@pytest.mark.asyncio
async def test_get_pool_creation_error(mocker, azure_sql):
    """_get_pool() propagates errors from aioodbc.create_pool."""
    mocker.patch(
        "connecthub.azure_sql_async.aioodbc.create_pool",
        new_callable=mocker.AsyncMock,
        side_effect=Exception("Connection failed"),
    )

    with pytest.raises(Exception, match="Connection failed"):
        await azure_sql._get_pool()


def test_db_config_lazy_initialization(azure_sql):
    """db_config is created lazily on first access."""
    assert azure_sql._db_config is None
    _ = azure_sql.db_config
    assert azure_sql._db_config is not None
    assert azure_sql.db_config.dbname == "testdb"
    assert azure_sql.db_config.host == "test-server.database.windows.net"
    assert azure_sql.db_config.port == 1433
