import time
from collections.abc import Callable
from typing import Any, Optional

import psycopg
from psycopg_pool import PoolTimeout
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from connecthub.helpers.azure_sql import (
    SQL_COPT_SS_ACCESS_TOKEN,
    build_sqlalchemy_azure_sql_url,
    pack_azure_sql_token,
)
from connecthub.helpers.custom_sync_pool import CustomSyncConnectionPool
from connecthub.helpers.custom_token_cache import CustomTokenCache
from connecthub.helpers.databricks import (
    build_sqlalchemy_databricks_url,
    create_databricks_token_cache,
)
from connecthub.helpers.dbconfig import AuthMode, DBConfig, DBDriver
from connecthub.logger import get_logger, tracer

logger = get_logger()


class SyncSQLAlchemy:
    """Singleton wrapper around synchronous SQLAlchemy resources and a psycopg connection pool.

    This class centralizes the creation and access of:
    - A **CustomSyncConnectionPool** (psycopg_pool-based),
    - A synchronous **SQLAlchemy Engine**,
    - A synchronous **SQLAlchemy Session** factory.

    It uses a singleton pattern for predictable, shared state across the process.
    Environment variables are used to populate database connection configuration:

    - PG_DATABASE: Database name
    - PG_USERNAME: Database user
    - PG_HOST: Database host
    - PG_PORT: Database port (defaults to "5432" if unset)

    Notes:
        - The underlying pool is created lazily and cached in a class-level singleton.
        - The SQLAlchemy engine uses `NullPool` and a `creator` callable to borrow
          connections from the psycopg pool. With `close_returns=True` configured on
          the pool, closing the DBAPI connection returns it to the pool instead of
          physically closing it.
    """

    _instance: Optional["SyncSQLAlchemy"] = None
    _sync_pool_singleton = None
    _initialized = False

    # Retry defaults used by _run_with_retry()
    _retry_count: int = 3
    _retry_backoff_secs: float = 1.0  # base backoff, grows exponentially

    def __new__(cls, *args, **kwargs) -> "SyncSQLAlchemy":
        """Create and return the singleton instance.

        If an instance does not already exist, this method creates one.
        Subsequent calls return the existing instance.

        Returns:
            SyncSQLAlchemy: The singleton instance.
        """
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        logger.debug(f"SQLAlchemy sync engine super created!{cls._instance}")
        return cls._instance

    @tracer.start_as_current_span("sqlalchemy_sync_init", record_exception=False)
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
        self._sync_engine: Engine | None = None
        self._sync_session_factory: sessionmaker | None = None
        self._azure_sql_token_cache: CustomTokenCache | None = None
        self._databricks_token_cache = None
        self._initialized = True

    def _run_with_retry(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Execute a callable with exponential backoff retry.

        Args:
            func: The function to execute.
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
                return func(*args, **kwargs)
            except Exception as e:
                last_exception = e
                logger.warning(f"Retry attempt {attempt + 1} failed for {func.__name__}: {e}")
                if attempt < self._retry_count - 1:
                    sleep_secs = self._retry_backoff_secs * (2**attempt)
                    logger.warning(f"Sleeping for {sleep_secs:.2f} secs before retry")
                    time.sleep(sleep_secs)

        logger.error(f"All retry attempts failed for {func.__name__}")
        raise last_exception or Exception(f"Retry attempts exhausted for {func.__name__}")

    @staticmethod
    def sync_reconnect_failed(pool, reconnect_timeout: int) -> None:
        """Callback used when pool reconnection repeatedly fails.

        Args:
            pool: The connection pool instance reporting failure.
            reconnect_timeout (int): Seconds waited before failing.

        Logs:
            - A critical error with guidance to check database status.
        """
        logger.critical(
            f"Couldn't get synchronous connection to database despite retries "
            f"and reached RECONNECT_TIMEOUT: {reconnect_timeout}s"
        )
        logger.critical("Hint: Check database status.")

    def _ensure_postgres_driver(self) -> None:
        if self.db_config.driver != DBDriver.POSTGRES:
            raise ValueError(
                f"{type(self).__name__} psycopg pool methods only support Postgres; "
                f"got {self.db_config.driver}."
            )

    def _get_sync_pool(self) -> CustomSyncConnectionPool:
        """Get or create the class-level synchronous psycopg connection pool.

        Returns:
            CustomSyncConnectionPool: The initialized connection pool instance.
        """
        self._ensure_postgres_driver()
        cls = type(self)
        if cls._sync_pool_singleton:
            logger.debug("Using existing sync pool singleton")
            return cls._sync_pool_singleton

        logger.debug("No active connection, creating new connection")
        cls._sync_pool_singleton = self.initialize_sync_pool()
        return cls._sync_pool_singleton

    def close_pool(self) -> None:
        """Close the synchronous connection pool, returning its connections."""
        cls = type(self)
        if cls._sync_pool_singleton:
            cls._sync_pool_singleton.close()
            logger.debug("Sync connection pool closed.")

    @tracer.start_as_current_span("initialize_synchronous_pool", record_exception=False)
    def initialize_sync_pool(
        self,
        reconnect_failed_callback=None,
    ) -> CustomSyncConnectionPool:
        """Initialize and return the synchronous psycopg connection pool based on self.db_config

        Args:
            reconnect_failed_callback (Optional[Callable]): Callback invoked when reconnection
                attempts fail. If not provided, a default logging callback is used.

        Returns:
            CustomSyncConnectionPool: A configured synchronous connection pool.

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
                    kwargs["reconnect_failed"] = lambda p: self.sync_reconnect_failed(
                        p, self.db_config.reconnect_timeout
                    )

            sync_pool = CustomSyncConnectionPool(**kwargs)

            logger.debug("Synchronous connection pool initialized successfully.")
            return sync_pool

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
            logger.error(f"Error initializing synchronous connection pool: {e}")
            raise e

    def _get_sync_pool_conn(self):
        """Return a DBAPI connection borrowed from the psycopg pool.

        This callable is used as the SQLAlchemy engine `creator` function so that
        SQLAlchemy can obtain connections from the external pool.

        Returns:
            psycopg.Connection: A connection object from the psycopg pool.

        Notes:
            - With `close_returns=True` set on the pool, calling `.close()` on this
              connection will return it to the pool instead of closing the socket.
        """
        self._ensure_postgres_driver()
        pool = self._get_sync_pool()
        return pool.getconn()

    def _create_sync_engine(self) -> Engine:
        """Create and cache the synchronous SQLAlchemy engine.

        Uses `NullPool` to avoid SQLAlchemy managing its own pool, delegating
        pooling entirely to `CustomSyncConnectionPool` via the `creator` callable.

        Returns:
            Engine: A configured synchronous SQLAlchemy engine instance.
        """
        if self._sync_engine:
            return self._sync_engine

        if self.db_config.driver == DBDriver.POSTGRES:
            # Build a URL without credentials since connections are supplied by the
            # repo's psycopg pool via the `creator` callable.
            url = self.db_config.get_sqlalchemy_postgres_url(include_credentials=False)
            self._sync_engine = create_engine(
                url,
                poolclass=NullPool,
                creator=self._get_sync_pool_conn,
            )
            return self._sync_engine

        if self.db_config.driver == DBDriver.AZURE_SQL:
            # Defaults applied by the library for Azure SQL engine creation
            base_kwargs = {
                "pool_pre_ping": True,
                "fast_executemany": True,
                "pool_recycle": 3000,
            }
            # Merge defaults with caller-supplied kwargs; caller values override defaults.
            merged_kwargs = {**base_kwargs, **self.db_config.sqlalchemy_engine_kwargs}

            self._sync_engine = create_engine(
                build_sqlalchemy_azure_sql_url(self.db_config),
                **merged_kwargs,
            )

            if self.db_config.authmode == AuthMode.AZURE_FEDERATED_IDENTITY:
                self._azure_sql_token_cache = CustomTokenCache(scope=self.db_config.token_url)

                @event.listens_for(self._sync_engine, "do_connect")
                def _provide_azure_sql_token(dialect, conn_rec, cargs, cparams):
                    cparams["attrs_before"] = {
                        SQL_COPT_SS_ACCESS_TOKEN: pack_azure_sql_token(
                            self._azure_sql_token_cache.get_raw_token()
                        )
                    }

            return self._sync_engine

        if self.db_config.driver == DBDriver.DATABRICKS:
            base_kwargs = {"pool_pre_ping": True}
            merged_kwargs = {**base_kwargs, **self.db_config.sqlalchemy_engine_kwargs}

            self._databricks_token_cache = create_databricks_token_cache(self.db_config)
            self._sync_engine = create_engine(
                build_sqlalchemy_databricks_url(
                    self.db_config,
                    self._databricks_token_cache.get_raw_token(),
                ),
                **merged_kwargs,
            )

            @event.listens_for(self._sync_engine, "do_connect")
            def _provide_databricks_token(dialect, conn_rec, cargs, cparams):
                cparams["access_token"] = self._databricks_token_cache.get_raw_token()

            return self._sync_engine

        raise ValueError(f"Unsupported database driver for SyncSQLAlchemy: {self.db_config.driver}")

    @tracer.start_as_current_span("sqlalchemy_get_sync_engine", record_exception=False)
    def get_sync_engine(self) -> Engine:
        """Get the synchronous SQLAlchemy engine with retry logic.

        Returns:
            Engine: A configured synchronous SQLAlchemy engine instance.
        """
        return self._run_with_retry(self._create_sync_engine)

    def _create_sync_session(self, **kwargs: Any) -> Session:
        """Create a synchronous SQLAlchemy session.

        Args:
            **kwargs: Keyword arguments forwarded to the sessionmaker (e.g., autoflush, autocommit).

        Returns:
            Session: A bound SQLAlchemy `Session` instance.
        """
        if not self._sync_session_factory:
            self._sync_session_factory = sessionmaker(bind=self.get_sync_engine())
        return self._sync_session_factory(**kwargs)

    @tracer.start_as_current_span("sqlalchemy_get_sync_session", record_exception=False)
    def get_sync_session(self, **kwargs: Any) -> Session:
        """Get a synchronous SQLAlchemy session with retry logic.

        Args:
            **kwargs: Keyword arguments forwarded to the sessionmaker.

        Returns:
            Session: A SQLAlchemy `Session` object.
        """
        return self._run_with_retry(self._create_sync_session, **kwargs)
