import pyodbc
import pytest

from connecthub.azure_sql_sync import SyncAzureSQLClient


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
    return SyncAzureSQLClient()


def test_connect_defaults(mocker, azure_sql):
    """connect() with default config establishes a connection."""
    mock_conn = mocker.MagicMock(spec=pyodbc.Connection)
    mocker.patch("pyodbc.connect", return_value=mock_conn)

    conn = azure_sql.connect()

    assert conn == mock_conn


def test_connect_custom_retries(mocker, azure_sql):
    """connect() respects custom max_retries and backoff_second."""
    mock_conn = mocker.MagicMock(spec=pyodbc.Connection)
    mocker.patch(
        "pyodbc.connect",
        side_effect=[pyodbc.OperationalError("fail"), mock_conn],
    )
    mocker.patch("time.sleep")

    conn = azure_sql.connect(max_retries=2, backoff_second=0.5)

    assert conn == mock_conn


def test_connect_retries_then_succeeds(mocker, azure_sql):
    """connect() retries on OperationalError and succeeds on later attempt."""
    mock_conn = mocker.MagicMock(spec=pyodbc.Connection)
    mocker.patch(
        "pyodbc.connect",
        side_effect=[
            pyodbc.OperationalError("fail 1"),
            pyodbc.OperationalError("fail 2"),
            mock_conn,
        ],
    )
    mocker.patch("time.sleep")

    conn = azure_sql.connect(max_retries=3)

    assert conn == mock_conn


def test_connect_all_retries_fail(mocker, azure_sql):
    """connect() raises after all retries are exhausted."""
    mocker.patch(
        "pyodbc.connect",
        side_effect=pyodbc.OperationalError("persistent failure"),
    )
    mocker.patch("time.sleep")

    with pytest.raises(pyodbc.OperationalError, match="persistent failure"):
        azure_sql.connect(max_retries=3)


def test_connect_backoff_delay_increases(mocker, azure_sql):
    """connect() uses exponential backoff between retries."""
    mocker.patch(
        "pyodbc.connect",
        side_effect=pyodbc.OperationalError("fail"),
    )
    mock_sleep = mocker.patch("time.sleep")

    with pytest.raises(pyodbc.OperationalError):
        azure_sql.connect(max_retries=3, backoff_second=1)

    # Delays should be 1 * 2^0 = 1, 1 * 2^1 = 2
    assert mock_sleep.call_count == 2
    calls = [call.args[0] for call in mock_sleep.call_args_list]
    assert calls[0] == 1  # 1 * 2^0
    assert calls[1] == 2  # 1 * 2^1


def test_db_config_lazy_initialization(azure_sql):
    """db_config is created lazily on first access."""
    assert azure_sql._db_config is None
    _ = azure_sql.db_config
    assert azure_sql._db_config is not None
    assert azure_sql.db_config.dbname == "testdb"


def test_connection_string_encrypt_always_yes(azure_sql):
    """Azure SQL always uses Encrypt=yes in connection string."""
    conn_str = azure_sql._build_connection_string()
    assert "Encrypt=yes" in conn_str


def test_connection_string_contains_server_and_database(azure_sql):
    """Connection string includes SERVER and DATABASE from config."""
    conn_str = azure_sql._build_connection_string()
    assert "SERVER=test-server.database.windows.net,1433" in conn_str
    assert "DATABASE=testdb" in conn_str


def test_connection_string_delegates_to_helper(azure_sql):
    """The _build_connection_string() delegates to the shared helper,
    so the driver name uses real space (no '+' encoding)"""
    from connecthub.helpers.azure_sql import build_odbc_connection_string

    conn_str = azure_sql._build_connection_string()
    assert conn_str == build_odbc_connection_string(azure_sql.db_config)
    assert "DRIVER={ODBC Driver 18 for SQL Server}" in conn_str
    assert "+" not in conn_str
