import psycopg
import pytest
from psycopg_pool import PoolTimeout

from connecthub.postgres_sync import SyncPostgres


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
def postgres():
    return SyncPostgres()


@pytest.fixture(autouse=True)
def reset_sync_singleton():
    SyncPostgres._sync_pool_singleton = None
    yield
    SyncPostgres._sync_pool_singleton = None


@pytest.fixture
def mock_sync_pool(mocker):
    mock_pool = mocker.patch("connecthub.postgres_sync.CustomSyncConnectionPool")
    yield mock_pool


def test_initialize_sync_pool_defaults(mocker, postgres, mock_sync_pool):
    mock_sync_pool.return_value = mocker.MagicMock()

    pool = postgres.initialize_sync_pool()

    mock_sync_pool.assert_called_once_with(conn_config=postgres.db_config, open=True)
    assert pool == mock_sync_pool.return_value


def test_initialize_sync_pool_custom_values(mocker, postgres, mock_sync_pool):
    mock_sync_pool.return_value = mocker.MagicMock()

    postgres.db_config.min_size = 1
    postgres.db_config.max_size = 3
    postgres.db_config.timeout = 30
    postgres.db_config.reconnect_timeout = 70

    pool = postgres.initialize_sync_pool()

    assert pool == mock_sync_pool.return_value

    mock_sync_pool.assert_called_once_with(
        conn_config=postgres.db_config,
        min_size=1,
        max_size=3,
        timeout=30,
        open=True,
        reconnect_timeout=70,
        reconnect_failed=mocker.ANY,
    )

    mock_sync_pool.assert_called_once()


def test_initialize_sync_pool_value_error(postgres, mock_sync_pool, caplog):
    mock_sync_pool.side_effect = ValueError("Invalid Timeout value")

    with pytest.raises(ValueError, match="Invalid Timeout value"):
        postgres.initialize_sync_pool()

    assert any(
        "Invalid timeout or reconnect_timeout value. Must be an integer. Error:" in message
        for message in caplog.text.split("\n")
    ), "Expected Error not found in logs"


def test_initialize_sync_pool_operational_error(postgres, mock_sync_pool):
    mock_sync_pool.side_effect = psycopg.OperationalError("Operational error")

    postgres = SyncPostgres()

    with pytest.raises(psycopg.OperationalError, match="Operational error"):
        postgres.initialize_sync_pool()


def test_initialize_sync_pool_timeout(postgres, mock_sync_pool):
    mock_sync_pool.side_effect = PoolTimeout("Pool timeout")

    with pytest.raises(PoolTimeout, match="Pool timeout"):
        postgres.initialize_sync_pool()


def test_initialize_sync_pool_general_exception(postgres, mock_sync_pool):
    mock_sync_pool.side_effect = Exception("General error")
    with pytest.raises(Exception, match="General error"):
        postgres.initialize_sync_pool()


# --- Reconnect Failed Test ---
def test_sync_reconnect_failed(caplog):
    timeout_sec = 60
    SyncPostgres.sync_reconnect_failed(None, timeout_sec)

    assert any(
        f"Couldnt get synchronous connection to database despite retries and reached RECONNECT_TIMEOUT: {timeout_sec}s"
        in message
        for message in caplog.text.split("\n")
    ), "Expected Error not found in logs"


def test_sync_postgres_close_closes_singleton(mocker):
    mock_pool = mocker.MagicMock()
    SyncPostgres._sync_pool_singleton = mock_pool

    SyncPostgres.close()

    mock_pool.close.assert_called_once()
    assert SyncPostgres._sync_pool_singleton is None


def test_sync_postgres_close_is_idempotent():
    SyncPostgres._sync_pool_singleton = None

    SyncPostgres.close()

    assert SyncPostgres._sync_pool_singleton is None


def test_sync_postgres_close_pool_is_deprecated(mocker):
    mock_pool = mocker.MagicMock()
    SyncPostgres._sync_pool_singleton = mock_pool

    postgres = SyncPostgres()

    with pytest.warns(DeprecationWarning):
        postgres.close_pool()

    mock_pool.close.assert_called_once()
    assert SyncPostgres._sync_pool_singleton is None


def test_sync_postgres_close_allows_singleton_reinitialize(mocker):
    postgres = SyncPostgres()

    old_pool = mocker.MagicMock()
    new_pool = mocker.MagicMock()

    SyncPostgres._sync_pool_singleton = old_pool
    SyncPostgres.close()

    mocker.patch.object(postgres, "initialize_sync_pool", return_value=new_pool)

    pool = postgres._get_sync_pool()

    assert pool == new_pool
    assert SyncPostgres._sync_pool_singleton == new_pool
