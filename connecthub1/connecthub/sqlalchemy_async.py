import asyncio
from collections.abc import Callable
from typing import Any, Optional

import psycopg
from psycopg_pool import PoolTimeout
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from connecthub.helpers.azure_sql import (
    SQL_COPT_SS_ACCESS_TOKEN,
    build_sqlalchemy_azure_sql_url,
    pack_azure_sql_token,
)
from connecthub.helpers.custom_async_pool import CustomAsyncConnectionPool
from connecthub.helpers.custom_token_cache import CustomTokenCache
from connecthub.helpers.dbconfig import AuthMode, DBConfig, DBDriver
from connecthub.logger import get_logger, tracer

logger = get_logger()


class ASyncSQLAlchemy:
    """Singleton wrapper around async SQLAlchemy resources and a psycopg async pool.

    This class centralizes the creation and access of:
      - A **CustomAsyncConnectionPool** (psycopg_pool.AsyncConnectionPool-based),
      - An **AsyncEngine**,
      - An **async_sessionmaker** for producing **AsyncSession** objects.

    Environment variables are used to populate database connection configuration:
      - PG_DATABASE: Database name
      - PG_USERNAME: Database user
      - PG_HOST: Database host
      - PG_PORT: Database port (defaults to "5432" if unset)

    Notes:
        - The underlying async pool is created lazily and cached as a class-level singleton.
        - SQLAlchemy uses `NullPool` and an `async_creator` callable to borrow connections
          from the external psycopg pool so SQLAlchemy doesn’t manage its own pool.
    """

    _instance: Optional["ASyncSQLAlchemy"] = None
    _async_pool_singleton = None
    _initialized = False

    # Async retry defaults used by _arun_with_retry()
    _retry_count: int = 3
    _retry_backoff_secs: float = 1.0  # base backoff, grows exponentially

    def __new__(cls, *args, **kwargs) -> "ASyncSQLAlchemy":
        """Create and return the singleton instance.

        If an instance does not already exist, this method creates one.
        Subsequent calls return the existing instance.

        Returns:
            ASyncSQLAlchemy: The singleton instance.
        """
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        logger.debug(f"SQLAlchemy sync engine super created!{cls._instance}")
        return cls._instance

    @tracer.start_as_current_span("sqlalchemy_async_init", record_exception=False)
    def __init__(self, **config_overrides) -> None:
        """Initialize the singleton with environment-based connection config.

        This method is idempotent and guarded to only run once.
        **config_overrides can be used to set db config parameters that do not match default env var names
        """
        if getattr(self, "_initialized", False):
            logger.debug("SQLAlchemy sync engine already initialized!")
            return

        driver = config_overrides.pop("driver", DBDriver.POSTGRES)
        self.db_config = DBConfig(driver=driver, **config_overrides)
        self._async_engine: AsyncEngine | None = None
        self._async_session_factory: async_sessionmaker[AsyncSession] | None = None
        self._azure_sql_token_cache: CustomTokenCache | None = None
        self._initialized = True

    @staticmethod
    async def async_reconnect_failed(reconnect_timeout: int) -> None:
        """Callback used when async pool reconnection repeatedly fails.

        Args:
            reconnect_timeout (int): Seconds waited before failing.

        Logs:
            - A critical error with guidance to check database status.
        """
        logger.critical(
            f"Couldn't get asynchronous connection to database despite retries "
            f"and reached RECONNECT_TIMEOUT: {reconnect_timeout}s"
        )
        logger.critical("Hint: Check database status.")

    async def default_reconnect_failed(self) -> None:
        """Default reconnect failure handler.

        Logs a critical message using the configured reconnect timeout.
        """
        await self.async_reconnect_failed(
            getattr(self, "reconnect_timeout", self.db_config.reconnect_timeout)
        )

    def _ensure_postgres_driver(self) -> None:
        if self.db_config.driver != DBDriver.POSTGRES:
            raise ValueError(
                f"{type(self).__name__} psycopg pool methods only support Postgres; "
                f"got {self.db_config.driver}."
            )

    async def _get_async_pool(self) -> CustomAsyncConnectionPool:
        """Get or create the class-level asynchronous psycopg connection pool.

        Returns:
            CustomAsyncConnectionPool: The initialized async connection pool instance.
        """
        self._ensure_postgres_driver()
        cls = type(self)
        if cls._async_pool_singleton:
            logger.debug("Using existing async pool singleton")
            return cls._async_pool_singleton

        logger.debug("No active connection, creating new async connection pool")
        cls._async_pool_singleton = await self.initialize_async_pool()
        return cls._async_pool_singleton

    @tracer.start_as_current_span("initialize_asynchronous_pool", record_exception=False)
    async def initialize_async_pool(
        self,
        reconnect_failed_callback: Callable | None = None,
    ) -> CustomAsyncConnectionPool:
        """Initialize and return the asynchronous psycopg connection pool based on self.db_config

        Args:
            reconnect_failed_callback (Optional[Callable]): Async callback invoked when reconnection
                attempts fail. If not provided, a default logging callback is used.

        Returns:
            CustomAsyncConnectionPool: A configured asynchronous connection pool.

        Raises:
            ValueError: If `timeout` or `reconnect_timeout` cannot be coerced to int.
            PoolTimeout: If the pool times out acquiring connections.
            psycopg.OperationalError: If there is an operational error connecting to DB.
            Exception: For other unexpected initialization errors.
        """
        self._ensure_postgres_driver()
        try:
            kwargs = {
                "conn_config": self.db_config,
                "open": True,
                "close_returns": True,
            }

            # Only pass these if they are not None (they're explicitly provided)
            for field in ("min_size", "max_size", "timeout", "reconnect_timeout"):
                val = getattr(self.db_config, field, None)
                if val is not None:
                    kwargs[field] = val

            # Handle reconnect_failed only if caller provided, else derive a sensible default
            if reconnect_failed_callback is not None:
                kwargs["reconnect_failed"] = reconnect_failed_callback
            else:
                # set a default callback only when reconnect_timeout exists:
                if getattr(self.db_config, "reconnect_timeout", None) is not None:
                    kwargs["reconnect_failed"] = lambda p: self.default_reconnect_failed(
                        p, self.db_config.reconnect_timeout
                    )

            async_pool = CustomAsyncConnectionPool(**kwargs)
            # Ensure pool workers have started
            await async_pool.open()

            logger.debug("Async connection pool initialized successfully.")
            return async_pool

        except ValueError as ve:
            logger.error(
                f"Invalid timeout or reconnect_timeout value. Must be an integer. Error: {ve}"
            )
            raise ve
        except PoolTimeout as pt:
            logger.error(f"Database connection pool timeout: {pt}")
            raise pt
        except psycopg.OperationalError as oe:
            logger.error(f"Failed to connect to the database: {oe}")
            raise oe
        except Exception as e:
            logger.error(f"Error initializing asynchronous connection pool: {e}")
            raise e

    async def _get_async_pool_conn(self):
        """Return an async DBAPI connection borrowed from the psycopg async pool.

        This callable is used as the SQLAlchemy engine `async_creator` function so
        SQLAlchemy can obtain async connections from the external pool.

        Returns:
            Any: A psycopg async connection object from the async pool.

        Notes:
            - With `close_returns=True` set on the pool, calling `.close()` on this
              connection will return it to the pool instead of closing the socket.
        """
        self._ensure_postgres_driver()
        pool = await self._get_async_pool()
        return await pool.getconn()

    async def _create_async_engine(self) -> AsyncEngine:
        """Create and cache the asynchronous SQLAlchemy engine.

        Uses `NullPool` to avoid SQLAlchemy managing its own pool, delegating
        pooling entirely to `CustomAsyncConnectionPool` via the `async_creator` callable.

        Returns:
            AsyncEngine: A configured asynchronous SQLAlchemy engine instance.
        """
        if self._async_engine:
            return self._async_engine

        if self.db_config.driver == DBDriver.POSTGRES:
            # Build a URL without credentials since connections are supplied by the
            # repo's psycopg pool via the `async_creator` callable.
            url = self.db_config.get_sqlalchemy_postgres_url(include_credentials=False)
            self._async_engine = create_async_engine(
                url,
                poolclass=NullPool,
                async_creator=self._get_async_pool_conn,
            )
            return self._async_engine

        if self.db_config.driver == DBDriver.AZURE_SQL:
            base_kwargs = {
                "pool_pre_ping": True,
                "fast_executemany": True,
                "pool_recycle": 3000,
            }
            # Allow callers to supply extra engine kwargs; user kwargs override defaults.
            merged_kwargs = {**base_kwargs, **self.db_config.sqlalchemy_engine_kwargs}

            self._async_engine = create_async_engine(
                build_sqlalchemy_azure_sql_url(self.db_config, async_driver=True),
                **merged_kwargs,
            )

            if self.db_config.authmode == AuthMode.AZURE_FEDERATED_IDENTITY:
                self._azure_sql_token_cache = CustomTokenCache(scope=self.db_config.token_url)

                # For SQLAlchemy async engine, we require to use sync_engine for event listening/connections
                # Ref: https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html#examples-of-event-listeners-with-async-engines-sessions-sessionmakers
                @event.listens_for(self._async_engine.sync_engine, "do_connect")
                def _provide_azure_sql_token(dialect, conn_rec, cargs, cparams):
                    cparams["attrs_before"] = {
                        SQL_COPT_SS_ACCESS_TOKEN: pack_azure_sql_token(
                            self._azure_sql_token_cache.get_raw_token()
                        )
                    }

            return self._async_engine

        raise ValueError(
            f"Unsupported database driver for ASyncSQLAlchemy: {self.db_config.driver}"
        )

    async def _arun_with_retry(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Execute an awaitable callable with exponential backoff retry.

        Args:
            func: The async function to execute.
            *args: Positional arguments forwarded to the function.
            **kwargs: Keyword arguments forwarded to the function.

        Returns:
            Any: The result from the callable if successful.

        Raises:
            Exception: The last exception encountered if all retry attempts fail.

        Notes:
            - Retries: `_retry_count` (default: 3).
            - Backoff: Exponential with base `_retry_backoff_secs` (default: 1.0s).
        """
        last_exception: Exception | None = None

        for attempt in range(self._retry_count):
            try:
                return await func(*args, **kwargs)
            except Exception as e:
                last_exception = e
                logger.warning(
                    f"[async] Retry attempt {attempt + 1} failed for {getattr(func, '__name__', str(func))}: {e}"
                )
                if attempt < self._retry_count - 1:
                    sleep_secs = self._retry_backoff_secs * (2**attempt)
                    logger.warning(f"[async] Sleeping for {sleep_secs:.2f} secs before retry")
                    await asyncio.sleep(sleep_secs)

        logger.error(
            f"[async] All retry attempts failed for {getattr(func, '__name__', str(func))}"
        )
        raise last_exception or Exception(
            f"[async] Retry attempts exhausted for {getattr(func, '__name__', str(func))}"
        )

    @tracer.start_as_current_span("sqlalchemy_get_async_engine", record_exception=False)
    async def get_async_engine(self) -> AsyncEngine:
        """Get the asynchronous SQLAlchemy engine with retry logic.

        Returns:
            AsyncEngine: A configured asynchronous SQLAlchemy engine instance.
        """
        return await self._arun_with_retry(self._create_async_engine)

    @tracer.start_as_current_span("sqlalchemy_get_async_session_factory", record_exception=False)
    async def get_async_session_factory(self, **kwargs: Any) -> async_sessionmaker[AsyncSession]:
        """Get (or create) an `async_sessionmaker` bound to the `AsyncEngine`.

        Args:
            **kwargs: Keyword arguments forwarded when producing sessions from the factory
                (e.g., `autoflush=False`, `expire_on_commit=False`). These are *stored*
                with the factory so all sessions share the same defaults.

        Returns:
            async_sessionmaker[AsyncSession]: A factory for producing `AsyncSession` instances.
        """
        if self._async_session_factory is None:
            engine = await self.get_async_engine()
            # Establish baseline defaults; can be overridden by **kwargs
            factory_kwargs = dict(expire_on_commit=False, autoflush=False, class_=AsyncSession)
            factory_kwargs.update(kwargs)
            self._async_session_factory = async_sessionmaker(bind=engine, **factory_kwargs)
        return self._async_session_factory

    async def get_async_connection(self) -> AsyncConnection:
        """Create and return an asynchronous SQLAlchemy connection with retry logic.

        Returns:
            AsyncConnection: An asynchronous SQLAlchemy `Connection` object.
        """
        engine = await self.get_async_engine()
        return await self._arun_with_retry(engine.connect)

    async def get_async_session(self, **kwargs: Any) -> AsyncSession:
        """Create and return an asynchronous SQLAlchemy session.

        Args:
            **kwargs: Keyword arguments forwarded to the session factory when creating
                the `AsyncSession` (e.g., `autoflush=False`, `expire_on_commit=False`).

        Returns:
            AsyncSession: An asynchronous SQLAlchemy `Session` object.
        """
        factory = await self.get_async_session_factory()
        return factory(**kwargs)
