import pytest

from connecthub.helpers.dbconfig import AuthMode, DBConfig, DBDriver, SSLMode


@pytest.fixture(autouse=True)
def env_vars(monkeypatch):
    # Provide required PG_* env vars for both sync and async classes
    monkeypatch.setenv("PG_DATABASE", "testdb")
    monkeypatch.setenv("PG_USERNAME", "testuser")
    monkeypatch.setenv("PG_HOST", "localhost")
    monkeypatch.setenv("PG_PORT", "5432")
    yield


def test_env_vars(monkeypatch):
    monkeypatch.setenv("USE_AZURE_IDENTITY", False)
    monkeypatch.setenv("PG_PASSWORD", "testpass")
    db_config = DBConfig(driver=DBDriver.POSTGRES)
    assert db_config.dbname == "testdb"
    assert db_config.user == "testuser"
    assert db_config.host == "localhost"
    assert db_config.port == 5432


def test_default_auth(monkeypatch):
    monkeypatch.setenv("USE_AZURE_IDENTITY", False)
    monkeypatch.setenv("PG_PASSWORD", "testpass")
    db_config = DBConfig(driver=DBDriver.POSTGRES)
    assert db_config.authmode == AuthMode.PASSWORD


def test_auth_mode(monkeypatch):
    monkeypatch.setenv("USE_AZURE_IDENTITY", False)
    with pytest.raises(ValueError, match="Password required"):
        db_config = DBConfig(driver=DBDriver.POSTGRES)
        print(db_config.password)

    monkeypatch.setenv("USE_AZURE_IDENTITY", True)
    db_config = DBConfig(driver=DBDriver.POSTGRES)
    assert db_config.authmode == AuthMode.AZURE_IDENTITY
    assert db_config.sslmode == SSLMode.REQUIRE
