import inspect
import threading
import urllib.parse
from datetime import UTC, datetime, timedelta

import psycopg_pool
import pytest

from connecthub.helpers.custom_async_pool import CustomAsyncConnectionPool
from connecthub.helpers.dbconfig import AuthMode, SSLMode


class SecretStr:
    """Minimal stand-in for pydantic SecretStr with get_secret_value()."""

    def __init__(self, value: str):
        self._v = value

    def get_secret_value(self) -> str:
        return self._v


class CapturedInit:
    """Container populated by our patched AsyncConnectionPool.__init__."""

    conninfo = None
    kwargs_callable = None
    pool_args = None


def _capture_async_pool_init(self, conninfo=None, kwargs=None, **others):
    """Replacement for psycopg_pool.AsyncConnectionPool.__init__ to capture parameters."""
    CapturedInit.conninfo = conninfo
    CapturedInit.kwargs_callable = kwargs
    CapturedInit.pool_args = others
    return None


@pytest.fixture(autouse=True)
def patch_async_pool_init(monkeypatch):
    """Auto-patch AsyncConnectionPool.__init__ for all tests in this module."""
    monkeypatch.setattr(psycopg_pool.AsyncConnectionPool, "__init__", _capture_async_pool_init)
    yield


def test_password_mode_builds_correct_kwargs_and_conninfo(fake_dbconfig_factory, monkeypatch):
    cfg = fake_dbconfig_factory(
        authmode=AuthMode.PASSWORD,
        sslmode=SSLMode.PREFER,
        password=SecretStr("secret123"),
    )

    # Instantiate pool (this triggers our patched __init__)
    CustomAsyncConnectionPool(conn_config=cfg, min_size=5, max_size=10, open=False)

    # Validate base conninfo
    assert "dbname=db" in CapturedInit.conninfo
    assert "user=user" in CapturedInit.conninfo
    assert "host=localhost" in CapturedInit.conninfo
    assert "port=5432" in CapturedInit.conninfo

    # Dynamic kwargs callable should be present and synchronous
    assert callable(CapturedInit.kwargs_callable)
    assert not inspect.iscoroutinefunction(CapturedInit.kwargs_callable)

    # Evaluate kwargs (simulating per-connection open)
    kw = CapturedInit.kwargs_callable()
    assert kw["sslmode"] == cfg.sslmode.value  # 'prefer'
    assert kw["password"] == "secret123"


def test_aad_mode_uses_token_cache_url_quoted_and_ssl_require(
    fake_dbconfig_factory, fake_credential_factory, monkeypatch
):
    cred = fake_credential_factory(returns_epoch=True)
    cfg = fake_dbconfig_factory(
        authmode=AuthMode.AZURE_IDENTITY,
        sslmode=SSLMode.REQUIRE,
        password=SecretStr("ignored-in-aad"),
        credential=cred,
    )

    CustomAsyncConnectionPool(conn_config=cfg, min_size=5, max_size=10, open=False)
    kw = CapturedInit.kwargs_callable()

    # Token must be URL-quoted when used as "password"
    assert kw["sslmode"] == cfg.sslmode.value  # 'require'
    assert kw["password"] == urllib.parse.quote_plus("abc.def==")
    assert cred.calls == 1  # single fetch on first call

    # Second call while still valid must reuse cache without another credential call
    kw2 = CapturedInit.kwargs_callable()
    assert kw2["password"] == kw["password"]
    assert cred.calls == 1


def test_refresh_when_near_expiry_triggers_second_fetch(
    fake_dbconfig_factory, fake_credential_factory, monkeypatch
):
    cred = fake_credential_factory(returns_epoch=False)
    cfg = fake_dbconfig_factory(
        authmode=AuthMode.AZURE_IDENTITY,
        sslmode=SSLMode.REQUIRE,
        credential=cred,
    )

    pool = CustomAsyncConnectionPool(conn_config=cfg, open=False)

    # First call fetches once
    CapturedInit.kwargs_callable()
    assert cred.calls == 1

    cache = pool._token_cache
    cache._expires_on = datetime.now(UTC) + timedelta(seconds=30)

    # Next call should detect invalid (now + 1 min > expires_on) and refresh
    kw2 = CapturedInit.kwargs_callable()
    assert cred.calls == 2
    assert kw2["password"] == urllib.parse.quote_plus("abc.def==")


def test_single_flight_under_concurrency_only_one_credential_call(
    fake_dbconfig_factory, fake_credential_factory, monkeypatch
):
    cred = fake_credential_factory(delay_secs=0.20, returns_epoch=True)
    cfg = fake_dbconfig_factory(
        authmode=AuthMode.AZURE_IDENTITY,
        sslmode=SSLMode.REQUIRE,
        credential=cred,
    )

    _ = CustomAsyncConnectionPool(conn_config=cfg, open=False)

    results = []
    errors = []

    # Create multiple threads that will call the kwargs provider "at once"
    start_barrier = threading.Barrier(8)

    def worker():
        try:
            start_barrier.wait()
            kw = CapturedInit.kwargs_callable()
            results.append(kw["password"])
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert len(results) == 8
    # All tokens identical (same cached value)
    assert len(set(results)) == 1
    # Only one credential call thanks to single-flight cache
    assert cred.calls == 1


def test_epoch_and_datetime_expires_on_both_supported(
    fake_dbconfig_factory, fake_credential_factory, monkeypatch
):
    # Epoch case
    cred_epoch = fake_credential_factory(returns_epoch=True)
    cfg_epoch = fake_dbconfig_factory(
        authmode=AuthMode.AZURE_IDENTITY, sslmode=SSLMode.REQUIRE, credential=cred_epoch
    )
    _ = CustomAsyncConnectionPool(conn_config=cfg_epoch, open=False)
    kw_epoch = CapturedInit.kwargs_callable()
    assert kw_epoch["password"] == urllib.parse.quote_plus("abc.def==")
    assert cred_epoch.calls == 1

    # Datetime case
    cred_dt = fake_credential_factory(returns_epoch=False)
    cfg_dt = fake_dbconfig_factory(
        authmode=AuthMode.AZURE_IDENTITY, sslmode=SSLMode.REQUIRE, credential=cred_dt
    )
    _ = CustomAsyncConnectionPool(conn_config=cfg_dt, open=False)
    kw_dt = CapturedInit.kwargs_callable()
    assert kw_dt["password"] == urllib.parse.quote_plus("abc.def==")
    assert cred_dt.calls == 1
