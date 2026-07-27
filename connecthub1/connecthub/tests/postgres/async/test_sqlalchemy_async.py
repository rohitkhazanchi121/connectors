import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.pool import NullPool

import connecthub.logger
import connecthub.sqlalchemy_async as sqlalchemy_async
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
def reset_async_singletons():
    # Ensure clean singleton state before each async test
    sqlalchemy_async.ASyncSQLAlchemy._instance = None
    sqlalchemy_async.ASyncSQLAlchemy._async_pool_singleton = None
    yield
    sqlalchemy_async.ASyncSQLAlchemy._instance = None


@pytest.mark.asyncio
async def test_async_singleton_behavior(reset_async_singletons, noop_tracer):
    a = sqlalchemy_async.ASyncSQLAlchemy()
    b = sqlalchemy_async.ASyncSQLAlchemy()
    assert a is b, "ASyncSQLAlchemy should be a singleton"
    assert hasattr(a, "_initialized") and a._initialized is True


@pytest.mark.asyncio
async def test_async_constructor_accepts_driver_override(reset_async_singletons, noop_tracer):
    s = sqlalchemy_async.ASyncSQLAlchemy(
        driver=DBDriver.AZURE_SQL,
        host="test-server.database.windows.net",
        dbname="testdb",
        user="testuser",
        password="testpass",
    )

    assert s.db_config.driver == DBDriver.AZURE_SQL


@pytest.mark.asyncio
async def test_get_async_pool_creates_once(monkeypatch, reset_async_singletons, noop_tracer):
    created = {}

    class FakeAsyncPool:
        async def open(self):
            pass

        def __init__(self, **kwargs):
            created.update(kwargs)

        async def getconn(self):
            return object()

        def close(self):
            pass

    # Patch CustomAsyncConnectionPool to return our fake
    monkeypatch.setattr(
        sqlalchemy_async,
        "CustomAsyncConnectionPool",
        lambda **kwargs: FakeAsyncPool(**kwargs),
        raising=True,
    )

    s = sqlalchemy_async.ASyncSQLAlchemy()
    pool1 = await s._get_async_pool()
    pool2 = await s._get_async_pool()
    assert pool1 is pool2, "Async pool should be cached singleton"
    assert "conn_config" in created and isinstance(created["conn_config"], DBConfig)
    assert created.get("close_returns") is True


@pytest.mark.asyncio
async def test_async_postgres_pool_methods_reject_azure_sql(reset_async_singletons, noop_tracer):
    s = sqlalchemy_async.ASyncSQLAlchemy(
        driver=DBDriver.AZURE_SQL,
        host="test-server.database.windows.net",
        dbname="testdb",
        user="testuser",
        password="testpass",
    )

    with pytest.raises(ValueError, match="psycopg pool methods only support Postgres"):
        await s._get_async_pool()

    with pytest.raises(ValueError, match="psycopg pool methods only support Postgres"):
        await s.initialize_async_pool()

    with pytest.raises(ValueError, match="psycopg pool methods only support Postgres"):
        await s._get_async_pool_conn()


@pytest.mark.asyncio
async def test_async_engine_creation_and_caching(monkeypatch, reset_async_singletons, noop_tracer):
    created_args = {}
    fake_engine = object()

    async def fake_async_creator():
        return object()

    def fake_create_async_engine(url, poolclass=None, async_creator=None):
        created_args.update({"url": url, "poolclass": poolclass, "async_creator": async_creator})
        return fake_engine

    monkeypatch.setattr(
        sqlalchemy_async, "create_async_engine", fake_create_async_engine, raising=True
    )

    class FakeAsyncPool:
        async def open(self):
            pass

        async def getconn(self):
            return object()

    monkeypatch.setattr(
        sqlalchemy_async,
        "CustomAsyncConnectionPool",
        lambda **kwargs: FakeAsyncPool(),
        raising=True,
    )

    s = sqlalchemy_async.ASyncSQLAlchemy()
    engine1 = await s.get_async_engine()
    engine2 = await s.get_async_engine()
    assert engine1 is fake_engine and engine2 is fake_engine, "Async engine should be cached"
    # URL may be a sqlalchemy.engine.URL instance; assert drivername for compatibility
    assert (
        getattr(created_args["url"], "drivername", str(created_args["url"])) == "postgresql+psycopg"
    )
    assert created_args["poolclass"] is NullPool
    assert callable(created_args["async_creator"])


@pytest.mark.asyncio
async def test_async_azure_sql_engine_creation(monkeypatch, reset_async_singletons, noop_tracer):
    created_args = {}
    fake_engine = object()

    def fake_create_async_engine(url, **kwargs):
        created_args.update({"url": url, **kwargs})
        return fake_engine

    monkeypatch.setattr(
        sqlalchemy_async, "create_async_engine", fake_create_async_engine, raising=True
    )

    s = sqlalchemy_async.ASyncSQLAlchemy(
        driver=DBDriver.AZURE_SQL,
        host="test-server.database.windows.net",
        dbname="testdb",
        user="testuser",
        password="testpass",
    )

    engine = await s.get_async_engine()

    assert engine is fake_engine
    assert created_args["url"].drivername == "mssql+aioodbc"
    assert created_args["pool_pre_ping"] is True
    assert created_args["pool_recycle"] == 3000


@pytest.mark.asyncio
async def test_async_databricks_engine_is_unsupported(reset_async_singletons, noop_tracer):
    s = sqlalchemy_async.ASyncSQLAlchemy(
        driver=DBDriver.DATABRICKS,
        host="test-host",
        http_path="test-path",
        azure_tenant_id="test-tenant",
        azure_client_id="test-client",
        azure_client_secret="test-secret",
    )
    s._retry_count = 1

    with pytest.raises(ValueError, match="Unsupported database driver"):
        await s.get_async_engine()


@pytest.mark.asyncio
async def test_async_session_factory_and_session(monkeypatch, reset_async_singletons, noop_tracer):
    class FakeAsyncSession(AsyncSession):
        pass

    calls = {"factory_created": 0, "sessions_created": 0}

    def fake_async_sessionmaker(*, bind=None, **kwargs):
        calls["factory_created"] += 1

        def factory(**kw):
            calls["sessions_created"] += 1
            return FakeAsyncSession()

        return factory

    # Patch engine getter to return sentinel engine
    monkeypatch.setattr(
        sqlalchemy_async.ASyncSQLAlchemy,
        "get_async_engine",
        lambda self: fake_awaitable(object()),
        raising=True,
    )
    # Replace async_sessionmaker
    monkeypatch.setattr(
        sqlalchemy_async, "async_sessionmaker", fake_async_sessionmaker, raising=True
    )

    # helper to return immediate awaitable for lambda
    async def fake_awaitable(value):
        return value

    s = sqlalchemy_async.ASyncSQLAlchemy()
    factory = await s.get_async_session_factory(expire_on_commit=False)
    assert callable(factory)
    session1 = await s.get_async_session()
    session2 = await s.get_async_session()
    assert isinstance(session1, AsyncSession) and isinstance(session2, AsyncSession)
    assert calls["factory_created"] == 1, "Factory should be built once"
    assert calls["sessions_created"] == 2, "Each call should create a new session"


@pytest.mark.asyncio
async def test_arun_with_retry_success(monkeypatch, reset_async_singletons, noop_tracer):
    s = sqlalchemy_async.ASyncSQLAlchemy()
    s._retry_count = 4
    s._retry_backoff_secs = 0.001

    attempts = {"n": 0}

    async def flaky():
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise RuntimeError("boom")
        return "ok"

    # Avoid real sleeps
    monkeypatch.setattr("asyncio.sleep", lambda t: fake_awaitable(None), raising=False)

    async def fake_awaitable(value):
        return value

    res = await s._arun_with_retry(flaky)
    assert res == "ok"
    assert attempts["n"] == 3


@pytest.mark.asyncio
async def test_initialize_async_pool_value_errors(monkeypatch, reset_async_singletons, noop_tracer):
    with pytest.raises(ValueError):
        s = sqlalchemy_async.ASyncSQLAlchemy(timeout="not-int")
        await s.initialize_async_pool()
    with pytest.raises(ValueError):
        s = sqlalchemy_async.ASyncSQLAlchemy(reconnect_timeout="not-int")
        await s.initialize_async_pool()
