import struct

from connecthub.helpers.azure_sql import (
    build_odbc_connection_string,
    build_sqlalchemy_azure_sql_url,
    is_token_auth,
    pack_azure_sql_token,
)
from connecthub.helpers.dbconfig import AuthMode, DBConfig, DBDriver


def azure_sql_config(**overrides):
    values = {
        "driver": DBDriver.AZURE_SQL,
        "host": "test-server.database.windows.net",
        "port": 1433,
        "dbname": "testdb",
        "user": "testuser",
        "password": "testpass",
    }
    values.update(overrides)
    return DBConfig(**values)


def test_is_token_auth():
    assert is_token_auth(AuthMode.AZURE_IDENTITY)
    assert is_token_auth(AuthMode.AZURE_FEDERATED_IDENTITY)
    assert not is_token_auth(AuthMode.PASSWORD)
    assert not is_token_auth(None)


def test_build_odbc_connection_string_for_password_auth():
    cfg = azure_sql_config()

    conn_str = build_odbc_connection_string(cfg)

    assert conn_str == (
        "DRIVER={ODBC Driver 18 for SQL Server};"
        "SERVER=test-server.database.windows.net,1433;"
        "DATABASE=testdb;"
        "Encrypt=yes;"
        "TrustServerCertificate=yes;"
        "UID=testuser;"
        "PWD=testpass;"
    )


def test_build_odbc_connection_string_for_azure_identity():
    cfg = azure_sql_config(authmode=AuthMode.AZURE_IDENTITY, password=None)

    conn_str = build_odbc_connection_string(cfg)

    assert conn_str.endswith("Authentication=ActiveDirectoryMsi;")
    assert "UID=" not in conn_str
    assert "PWD=" not in conn_str


def test_build_odbc_connection_string_for_federated_identity():
    cfg = azure_sql_config(authmode=AuthMode.AZURE_FEDERATED_IDENTITY, password=None)

    conn_str = build_odbc_connection_string(cfg)

    assert conn_str == (
        "DRIVER={ODBC Driver 18 for SQL Server};"
        "SERVER=test-server.database.windows.net,1433;"
        "DATABASE=testdb;"
        "Encrypt=yes;"
        "TrustServerCertificate=yes;"
    )


def test_build_odbc_connection_string_can_validate_server_certificate():
    cfg = azure_sql_config(trust_server_certificate=False)

    conn_str = build_odbc_connection_string(cfg)

    assert "TrustServerCertificate=no;" in conn_str


def test_build_odbc_connection_string_driver_name_is_not_plus_encoded():
    """Regression test to ensure the ODBC driver name is not URL-encoded with plus signs
    which some versions of ConnectHub were doing in the connection string."""
    cfg = azure_sql_config()

    conn_str = build_odbc_connection_string(cfg)

    assert "DRIVER={ODBC Driver 18 for SQL Server};" in conn_str
    assert "+" not in conn_str


def test_pack_azure_sql_token_packs_raw_token():
    encoded_token = "raw.token==".encode("utf-16-le")

    assert pack_azure_sql_token("raw.token==") == struct.pack(
        f"<I{len(encoded_token)}s", len(encoded_token), encoded_token
    )


def test_build_sqlalchemy_azure_sql_url_drivers():
    cfg = azure_sql_config()

    sync_url = build_sqlalchemy_azure_sql_url(cfg)
    async_url = build_sqlalchemy_azure_sql_url(cfg, async_driver=True)

    assert sync_url.drivername == "mssql+pyodbc"
    assert async_url.drivername == "mssql+aioodbc"
    assert sync_url.query["odbc_connect"] == build_odbc_connection_string(cfg)
    assert async_url.query["odbc_connect"] == build_odbc_connection_string(cfg)
