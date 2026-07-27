import pytest
from sqlalchemy.pool import NullPool

import connecthub.logger
import connecthub.sqlalchemy_sync as sqlalchemy_sync
from connecthub.helpers.dbconfig import DBConfig, DBDriver


class _NoopTracer:
    def start_as_current_span(self, name, record_exception=False):
        # Return a decorator that leaves the function unchanged
        def decorator(fn):
            return fn

        return decorator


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
def noop_tracer(monkeypatch):
    # Patch connecthub.logger.tracer to be a no-op tracer
    monkeypatch.setattr(connecthub.logger, "tracer", _NoopTracer(), raising=True)
    yield


@pytest.fixture
def reset_sync_singletons():
    # Ensure clean singleton state before each sync test
    sqlalchemy_sync.SyncSQLAlchemy._instance = None
    sqlalchemy_sync.SyncSQLAlchemy._sync_pool_singleton = None
    yield
    sqlalchemy_sync.SyncSQLAlchemy._instance = None
    sqlalchemy_sync.SyncSQLAlchemy._sync_pool_singleton = None


def test_singleton_behavior(reset_sync_singletons, noop_tracer):
    a = sqlalchemy_sync.SyncSQLAlchemy()
    b = sqlalchemy_sync.SyncSQLAlchemy()
    assert a is b, "SyncSQLAlchemy should be a singleton"
    # __init__ should be idempotent
    assert hasattr(a, "_initialized") and a._initialized is True


def test_constructor_accepts_driver_override(reset_sync_singletons, noop_tracer):
    s = sqlalchemy_sync.SyncSQLAlchemy(
        driver=DBDriver.AZURE_SQL,
        host="test-server.database.windows.net",
        dbname="testdb",
        user="testuser",
        password="testpass",
    )

    assert s.db_config.driver == DBDriver.AZURE_SQL


def test_get_sync_pool_creates_once(monkeypatch, reset_sync_singletons, noop_tracer):
    created = {}

    class FakePool:
        def __init__(self, **kwargs):
            created.update(kwargs)

        def close(self):
            pass

        def getconn(self):
            return object()

    # Patch CustomSyncConnectionPool constructor
    monkeypatch.setattr(
        sqlalchemy_sync,
        "CustomSyncConnectionPool",
        lambda **kwargs: FakePool(**kwargs),
        raising=True,
    )

    s = sqlalchemy_sync.SyncSQLAlchemy()
    pool1 = s._get_sync_pool()
    pool2 = s._get_sync_pool()

    assert pool1 is pool2, "Pool should be cached singleton"
    # Verify defaulted arguments propagated (MIN_SYNC, MAX_SYNC etc. are set in initialize_sync_pool)
    assert "conn_config" in created and isinstance(created["conn_config"], DBConfig)
    assert created.get("close_returns") is True


def test_postgres_pool_methods_reject_azure_sql(reset_sync_singletons, noop_tracer):
    s = sqlalchemy_sync.SyncSQLAlchemy(
        driver=DBDriver.AZURE_SQL,
        host="test-server.database.windows.net",
        dbname="testdb",
        user="testuser",
        password="testpass",
    )

    with pytest.raises(ValueError, match="psycopg pool methods only support Postgres"):
        s._get_sync_pool()

    with pytest.raises(ValueError, match="psycopg pool methods only support Postgres"):
        s.initialize_sync_pool()

    with pytest.raises(ValueError, match="psycopg pool methods only support Postgres"):
        s._get_sync_pool_conn()


def test_close_pool_calls_close(monkeypatch, reset_sync_singletons, noop_tracer):
    closed = {"count": 0}

    class FakePool:
        def close(self):
            closed["count"] += 1

    # Inject an already-created pool singleton
    sqlalchemy_sync.SyncSQLAlchemy._sync_pool_singleton = FakePool()

    s = sqlalchemy_sync.SyncSQLAlchemy()
    s.close_pool()
    assert closed["count"] == 1, "close() should be called on the pool"


def test_engine_creation_and_caching(monkeypatch, reset_sync_singletons, noop_tracer):
    created_args = {}
    fake_engine = object()

    def fake_create_engine(url, poolclass=None, creator=None):
        created_args.update({"url": url, "poolclass": poolclass, "creator": creator})
        return fake_engine

    monkeypatch.setattr(sqlalchemy_sync, "create_engine", fake_create_engine, raising=True)

    # Provide a FakePool for _get_sync_pool_conn
    class FakePool:
        def getconn(self):
            return object()

        def close(self):
            pass

    monkeypatch.setattr(
        sqlalchemy_sync,
        "CustomSyncConnectionPool",
        lambda **kwargs: FakePool(),
        raising=True,
    )

    s = sqlalchemy_sync.SyncSQLAlchemy()
    engine1 = s.get_sync_engine()
    engine2 = s.get_sync_engine()
    assert engine1 is fake_engine and engine2 is fake_engine, "Engine should be cached"
    # URL may be a sqlalchemy.engine.URL instance; assert drivername for compatibility
    assert (
        getattr(created_args["url"], "drivername", str(created_args["url"])) == "postgresql+psycopg"
    )
    assert created_args["poolclass"] is NullPool
    assert callable(created_args["creator"])


def test_azure_sql_engine_creation(monkeypatch, reset_sync_singletons, noop_tracer):
    created_args = {}
    fake_engine = object()

    def fake_create_engine(url, **kwargs):
        created_args.update({"url": url, **kwargs})
        return fake_engine

    monkeypatch.setattr(sqlalchemy_sync, "create_engine", fake_create_engine, raising=True)

    s = sqlalchemy_sync.SyncSQLAlchemy(
        driver=DBDriver.AZURE_SQL,
        host="test-server.database.windows.net",
        dbname="testdb",
        user="testuser",
        password="testpass",
    )

    engine = s.get_sync_engine()

    assert engine is fake_engine
    assert created_args["url"].drivername == "mssql+pyodbc"
    assert created_args["pool_pre_ping"] is True
    assert created_args["fast_executemany"] is True
    assert created_args["pool_recycle"] == 3000


def test_azure_sql_engine_kwargs_propagated(monkeypatch, reset_sync_singletons, noop_tracer):
    """Verifying sqlalchemy_engine_kwargs from DBConfig are forwarded into create_engine()"""
    created_args = {}
    fake_engine = object()

    def fake_create_engine(url, **kwargs):
        # capture all kwargs passed to create_engine
        created_args.update({"url": url, **kwargs})
        return fake_engine

    monkeypatch.setattr(sqlalchemy_sync, "create_engine", fake_create_engine, raising=True)

    # Pass custom sqlalchemy engine kwargs that should be forwarded
    custom_engine_kwargs = {
        "connect_args": {"timeout": 30},
        "custom_flag": True,
    }

    s = sqlalchemy_sync.SyncSQLAlchemy(
        driver=DBDriver.AZURE_SQL,
        host="test-server.database.windows.net",
        dbname="testdb",
        user="testuser",
        password="testpass",
        sqlalchemy_engine_kwargs=custom_engine_kwargs,
    )

    engine = s.get_sync_engine()

    assert engine is fake_engine, "Engine factory should return the fake engine"
    # Ensure kwargs from DBConfig.sqlalchemy_engine_kwargs were forwarded
    assert "connect_args" in created_args and created_args["connect_args"] == {"timeout": 30}
    assert "custom_flag" in created_args and created_args["custom_flag"] is True


def test_databricks_engine_creation(mocker, monkeypatch, reset_sync_singletons, noop_tracer):
    created_args = {}
    fake_engine = object()
    token_cache = mocker.Mock()
    token_cache.get_raw_token.return_value = "test-token"

    def fake_create_engine(url, **kwargs):
        created_args.update({"url": url, **kwargs})
        return fake_engine

    monkeypatch.setattr(sqlalchemy_sync, "create_engine", fake_create_engine, raising=True)
    monkeypatch.setattr(sqlalchemy_sync.event, "listens_for", lambda *args: lambda fn: fn)
    monkeypatch.setattr(
        sqlalchemy_sync,
        "create_databricks_token_cache",
        lambda cfg: token_cache,
        raising=True,
    )

    s = sqlalchemy_sync.SyncSQLAlchemy(
        driver=DBDriver.DATABRICKS,
        host="test-host",
        http_path="test-path",
        catalog="main",
        db_schema="test_schema",
        azure_tenant_id="test-tenant",
        azure_client_id="test-client",
        azure_client_secret="test-secret",
        sqlalchemy_engine_kwargs={
            "connect_args": {"timeout": 30},
            "echo": True,
            "pool_pre_ping": False,
        },
    )

    engine = s.get_sync_engine()

    assert engine is fake_engine
    assert created_args["url"].drivername == "databricks"
    assert created_args["url"].username == "token"
    assert created_args["url"].password == "test-token"
    assert created_args["url"].host == "test-host"
    assert created_args["url"].query["http_path"] == "test-path"
    assert created_args["url"].query["catalog"] == "main"
    assert created_args["url"].query["schema"] == "test_schema"
    assert created_args["pool_pre_ping"] is False
    assert created_args["connect_args"] == {"timeout": 30}
    assert created_args["echo"] is True


def test_session_creation_and_caching(monkeypatch, reset_sync_singletons, noop_tracer):
    class FakeSession:
        pass

    calls = {"factory_calls": 0, "session_calls": 0}

    def fake_sessionmaker(*, bind=None):
        calls["factory_calls"] += 1

        def factory(**kwargs):
            calls["session_calls"] += 1
            return FakeSession()

        return factory

    # Patch engine getter to return a sentinel engine
    monkeypatch.setattr(
        sqlalchemy_sync.SyncSQLAlchemy,
        "get_sync_engine",
        lambda self: object(),
        raising=True,
    )
    monkeypatch.setattr(sqlalchemy_sync, "sessionmaker", fake_sessionmaker, raising=True)

    s = sqlalchemy_sync.SyncSQLAlchemy()
    sess1 = s.get_sync_session()
    sess2 = s.get_sync_session()

    assert isinstance(sess1, FakeSession) and isinstance(sess2, FakeSession)
    assert calls["factory_calls"] == 1, "sessionmaker should be created once"
    assert calls["session_calls"] == 2, "each call returns a new Session instance"


def test_run_with_retry_success_after_failures(monkeypatch, reset_sync_singletons, noop_tracer):
    s = sqlalchemy_sync.SyncSQLAlchemy()

    attempts = {"n": 0}

    def flaky():
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise RuntimeError("boom")
        return "ok"

    # Avoid sleeping during unit tests
    monkeypatch.setattr("time.sleep", lambda s: None, raising=False)
    s._retry_count = 5
    s._retry_backoff_secs = 0.001

    result = s._run_with_retry(flaky)
    assert result == "ok"
    assert attempts["n"] == 3, "Should succeed on the 3rd attempt"


def test_initialize_sync_pool_value_errors(monkeypatch, reset_sync_singletons, noop_tracer):
    # Passing bad timeout -> int() ValueError
    with pytest.raises(ValueError):
        s = sqlalchemy_sync.SyncSQLAlchemy(timeout="not-int")
        s.initialize_sync_pool()

    # Passing bad reconnect_timeout -> int() ValueError
    with pytest.raises(ValueError):
        s = sqlalchemy_sync.SyncSQLAlchemy(reconnect_timeout="not-int")
        s.initialize_sync_pool()
