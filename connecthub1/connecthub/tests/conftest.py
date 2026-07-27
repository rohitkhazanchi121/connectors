import threading
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from connecthub.helpers.dbconfig import AuthMode, SSLMode


@pytest.fixture
def mock_sync_connection_pool(mocker):
    mock_sync_pool = mocker.MagicMock()
    mock_connection = mocker.MagicMock()
    mock_cursor = mocker.MagicMock()
    mock_copy = mocker.MagicMock()

    mock_sync_pool.connection.return_value = mock_connection
    mock_connection.__enter__.return_value = mock_connection
    mock_connection.__exit__.return_value = None

    mock_connection.cursor.return_value = mock_cursor
    mock_cursor.__enter__.return_value = mock_cursor
    mock_cursor.__exit__.return_value = None

    mock_cursor.copy.return_value = mock_copy
    mock_copy.__enter__.return_value = mock_copy
    mock_copy.__exit__.return_value = None

    yield mock_sync_pool, mock_connection, mock_cursor, mock_copy


class SecretStr:
    """Minimal stand-in for pydantic SecretStr with get_secret_value()."""

    def __init__(self, value: str):
        self._v = value

    def get_secret_value(self) -> str:
        return self._v


class FakeToken:
    """Mimic azure.identity AccessToken (token + expires_on)."""

    def __init__(self, token: str, expires_on: Any):
        self.token = token
        self.expires_on = expires_on


@pytest.fixture
def fake_credential_factory():
    """
    Factory for fake credentials with:
      - delay_secs: sleep to simulate network latency
      - returns_epoch: if True, expires_on is epoch int; else a datetime
      - token_str: the token string returned
      - default_expiry: custom expiry datetime (default: now+5min)
    """

    class FakeCredential:
        def __init__(
            self,
            delay_secs: float = 0.0,
            returns_epoch: bool = True,
            token_str: str = "abc.def==",
            default_expiry: datetime | None = None,
        ):
            self.calls = 0
            self.delay_secs = delay_secs
            self.returns_epoch = returns_epoch
            self.token_str = token_str
            self.default_expiry = default_expiry or (datetime.now(UTC) + timedelta(minutes=10))

        def get_token(self, scope: str) -> FakeToken:
            import time as _time

            self.calls += 1
            if self.delay_secs:
                _time.sleep(self.delay_secs)
            exp = (
                int(self.default_expiry.timestamp()) if self.returns_epoch else self.default_expiry
            )
            return FakeToken(self.token_str, exp)

    def _make(**kwargs) -> FakeCredential:
        return FakeCredential(**kwargs)

    return _make


@pytest.fixture
def fake_dbconfig_factory():
    """
    Factory for a lightweight DBConfig stand-in that matches attributes
    read by your pools (user, host, port, dbname, authmode, sslmode, etc.).
    """

    class FakeDBConfig:
        def __init__(
            self,
            user: str = "user",
            host: str = "localhost",
            port: str = "5432",
            dbname: str = "db",
            authmode: AuthMode = AuthMode.PASSWORD,  # or AuthMode.AAD
            sslmode: SSLMode = SSLMode.PREFER,  # .value 'prefer'/'require'
            password: SecretStr | None = None,
            credential: Any | None = None,
            token_url: str = "https://ossrdbms-aad.database.windows.net/.default",
        ):
            self.user = user
            self.host = host
            self.port = port
            self.dbname = dbname
            self.authmode = authmode
            self.sslmode = sslmode
            self.password = password
            self.credential = credential
            self.token_url = token_url

    def _make(**overrides) -> FakeDBConfig:
        return FakeDBConfig(**overrides)

    return _make


@pytest.fixture
def barrier_factory():
    """
    Create a threading.Barrier for N threads to synchronize start.
    Usage:
        barrier = barrier_factory(8)
    """

    def _make(parties: int) -> threading.Barrier:
        return threading.Barrier(parties)

    return _make
