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
def azure_sql_instance():
    return SyncAzureSQLClient()


def test_connect_success(mocker, azure_sql_instance):
    mock_conn = mocker.MagicMock(spec=pyodbc.Connection)
    mocker.patch("pyodbc.connect", return_value=mock_conn)

    conn = azure_sql_instance.connect()
    assert conn == mock_conn


def test_connect_retry_success(mocker, azure_sql_instance):
    mock_conn = mocker.MagicMock(spec=pyodbc.Connection)
    mocker.patch(
        "pyodbc.connect",
        side_effect=[pyodbc.OperationalError("fail"), mock_conn],
    )
    mocker.patch("time.sleep")

    conn = azure_sql_instance.connect(max_retries=2)
    assert conn == mock_conn


def test_connect_all_retries_fail(mocker, azure_sql_instance):
    mocker.patch(
        "pyodbc.connect",
        side_effect=pyodbc.OperationalError("persistent failure"),
    )
    mocker.patch("time.sleep")

    with pytest.raises(pyodbc.OperationalError, match="persistent failure"):
        azure_sql_instance.connect(max_retries=3)


def test_connection_string_password_auth(azure_sql_instance):
    conn_str = azure_sql_instance._build_connection_string()
    assert "SERVER=test-server.database.windows.net,1433" in conn_str
    assert "DATABASE=testdb" in conn_str
    assert "UID=testuser" in conn_str
    assert "PWD=testpassword" in conn_str
    assert "Encrypt=yes" in conn_str


def test_connection_string_azure_identity(monkeypatch):
    monkeypatch.setenv("USE_AZURE_IDENTITY", "true")
    monkeypatch.setenv("AZURE_SQL_DATABASE", "testdb")
    monkeypatch.setenv("AZURE_SQL_USERNAME", "testuser")
    monkeypatch.setenv("AZURE_SQL_HOST", "test-server.database.windows.net")
    monkeypatch.setenv("AZURE_SQL_PORT", "1433")

    azure_sql = SyncAzureSQLClient()
    conn_str = azure_sql._build_connection_string()
    assert "Authentication=ActiveDirectoryMsi" in conn_str
    assert "UID=" not in conn_str
