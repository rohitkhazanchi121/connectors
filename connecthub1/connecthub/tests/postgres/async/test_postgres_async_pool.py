import psycopg
import pytest
from psycopg_pool import PoolTimeout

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


@pytest.fixture(autouse=True)
def reset_async_singleton():
    AsyncPostgres._async_pool_singleton = None
    yield
    AsyncPostgres._async_pool_singleton = None


@pytest.fixture
def mock_async_connection_pool(mocker):
    mock_pool = mocker.patch("connecthub.postgres_async.CustomAsyncConnectionPool")
    yield mock_pool


@pytest.mark.asyncio
async def test_initialize_async_pool_defaults(
    mocker, postgres_instance, mock_async_connection_pool
):
    mock_async_connection_pool.return_value = mocker.AsyncMock()

    pool = await postgres_instance.initialize_async_pool()

    mock_async_connection_pool.assert_called_once_with(
        conn_config=postgres_instance.db_config, open=True
    )
    assert pool == mock_async_connection_pool.return_value


@pytest.mark.asyncio
async def test_initialize_async_pool_custom_values(
    mocker, postgres_instance, mock_async_connection_pool
):
    mock_async_connection_pool.return_value = mocker.AsyncMock()

    postgres_instance.db_config.min_size = 2
    postgres_instance.db_config.max_size = 10
    postgres_instance.db_config.timeout = 20
    postgres_instance.db_config.reconnect_timeout = 40

    pool = await postgres_instance.initialize_async_pool()

    mock_async_connection_pool.assert_called_once_with(
        conn_config=postgres_instance.db_config,
        min_size=2,
        max_size=10,
        timeout=20,
        open=True,
        reconnect_timeout=40,
        reconnect_failed=mocker.ANY,
    )
    assert pool == mock_async_connection_pool.return_value


@pytest.mark.asyncio
async def test_initialize_async_pool_value_error(postgres_instance, mock_async_connection_pool):
    mock_async_connection_pool.side_effect = ValueError("Invalid timeout value")

    with pytest.raises(ValueError, match="Invalid timeout value"):
        await postgres_instance.initialize_async_pool()


@pytest.mark.asyncio
async def test_initialize_async_pool_pool_timeout(postgres_instance, mock_async_connection_pool):
    mock_async_connection_pool.side_effect = PoolTimeout("Pool timeout")

    with pytest.raises(PoolTimeout, match="Pool timeout"):
        await postgres_instance.initialize_async_pool()


@pytest.mark.asyncio
async def test_initialize_async_pool_operational_error(
    postgres_instance, mock_async_connection_pool
):
    mock_async_connection_pool.side_effect = psycopg.OperationalError("Operational error")

    with pytest.raises(psycopg.OperationalError, match="Operational error"):
        await postgres_instance.initialize_async_pool()


@pytest.mark.asyncio
async def test_initialize_async_pool_general_exception(
    postgres_instance, mock_async_connection_pool
):
    mock_async_connection_pool.side_effect = Exception("General error")

    with pytest.raises(Exception, match="General error"):
        await postgres_instance.initialize_async_pool()


@pytest.mark.asyncio
async def test_async_postgres_close_closes_singleton(mocker):
    mock_pool = mocker.AsyncMock()
    AsyncPostgres._async_pool_singleton = mock_pool

    await AsyncPostgres.close()

    mock_pool.close.assert_awaited_once()
    assert AsyncPostgres._async_pool_singleton is None


@pytest.mark.asyncio
async def test_async_postgres_close_is_idempotent():
    AsyncPostgres._async_pool_singleton = None

    await AsyncPostgres.close()

    assert AsyncPostgres._async_pool_singleton is None


@pytest.mark.asyncio
async def test_async_postgres_close_allows_singleton_reinitialize(mocker):
    postgres = AsyncPostgres()

    old_pool = mocker.AsyncMock()
    new_pool = mocker.AsyncMock()

    AsyncPostgres._async_pool_singleton = old_pool
    await AsyncPostgres.close()

    mocker.patch.object(postgres, "initialize_async_pool", return_value=new_pool)

    pool = await postgres._get_async_pool()

    assert pool == new_pool
    assert AsyncPostgres._async_pool_singleton == new_pool
