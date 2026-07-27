import pytest

from connecthub.helpers.dbconfig import AuthMode, DBConfig, DBDriver


@pytest.fixture(autouse=True)
def env_vars(monkeypatch):
    # Provide required AZURE_SQL_* env vars
    monkeypatch.setenv("AZURE_SQL_DATABASE", "testdb")
    monkeypatch.setenv("AZURE_SQL_USERNAME", "testuser")
    monkeypatch.setenv("AZURE_SQL_HOST", "test-server.database.windows.net")
    monkeypatch.setenv("AZURE_SQL_PORT", "1433")
    yield


def test_env_vars(monkeypatch):
    monkeypatch.setenv("USE_AZURE_IDENTITY", "false")
    monkeypatch.setenv("AZURE_SQL_PASSWORD", "testpass")
    db_config = DBConfig(driver=DBDriver.AZURE_SQL)
    assert db_config.dbname == "testdb"
    assert db_config.user == "testuser"
    assert db_config.host == "test-server.database.windows.net"
    assert db_config.port == 1433


def test_default_auth(monkeypatch):
    monkeypatch.setenv("USE_AZURE_IDENTITY", "false")
    monkeypatch.setenv("AZURE_SQL_PASSWORD", "testpass")
    db_config = DBConfig(driver=DBDriver.AZURE_SQL)
    assert db_config.authmode == AuthMode.PASSWORD


def test_auth_mode(monkeypatch):
    monkeypatch.setenv("USE_AZURE_IDENTITY", "false")
    monkeypatch.setenv("USE_AZURE_FEDERATED_IDENTITY", "false")
    with pytest.raises(ValueError, match="Password required"):
        db_config = DBConfig(driver=DBDriver.AZURE_SQL)
        print(db_config.password)

    monkeypatch.setenv("USE_AZURE_IDENTITY", "true")
    monkeypatch.setenv("USE_AZURE_FEDERATED_IDENTITY", "false")
    db_config = DBConfig(driver=DBDriver.AZURE_SQL)
    assert db_config.authmode == AuthMode.AZURE_IDENTITY
    assert db_config.encrypt is True

    monkeypatch.setenv("USE_AZURE_IDENTITY", "false")
    monkeypatch.setenv("USE_AZURE_FEDERATED_IDENTITY", "true")
    db_config = DBConfig(driver=DBDriver.AZURE_SQL)
    assert db_config.authmode == AuthMode.AZURE_FEDERATED_IDENTITY
    assert db_config.encrypt is True


def test_encrypt_always_true(monkeypatch):
    monkeypatch.setenv("USE_AZURE_IDENTITY", "false")
    monkeypatch.setenv("AZURE_SQL_PASSWORD", "testpass")
    db_config = DBConfig(driver=DBDriver.AZURE_SQL)
    assert db_config.encrypt is True
