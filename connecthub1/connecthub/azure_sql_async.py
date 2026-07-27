import asyncio
import struct

import aioodbc

from connecthub.helpers.azure_sql import build_odbc_connection_string
from connecthub.helpers.dbconfig import AuthMode, DBConfig, DBDriver
from connecthub.logger import get_logger, tracer
from connecthub.utilities import Utilities

logger = get_logger()


class AsyncAzureSQLPool:
    """
    Manages an async connection pool to Azure SQL using aioodbc.

    Implements a class-level singleton pool shared across all instances.
    Provides built-in query and bulk insert methods matching the AsyncPostgres
    interface. For fine-grained transaction control, access the underlying pool
    directly via the `pool` property.

    Authentication modes:
      - PASSWORD:                 uses AZURE_SQL_PASSWORD env var
      - AZURE_IDENTITY:           uses ActiveDirectoryMsi via ODBC driver
      - AZURE_FEDERATED_IDENTITY: fetches AAD token via DefaultAzureCredential,
                                  passed via attrs_before (workload identity)

    Environment variables (auto-populated when not passed explicitly):
      AZURE_SQL_HOST, AZURE_SQL_PORT, AZURE_SQL_DATABASE,
      AZURE_SQL_USERNAME, AZURE_SQL_PASSWORD
    """

    # Class-level singleton pool (matches AsyncPostgres pattern)
    _pool_singleton = None

    def __init__(self, sql_file_dir: str | None = None, **config_overrides):
        self.config_overrides = config_overrides
        self.sql_file_dir = sql_file_dir
        self.utilities = Utilities(sql_file_dir)
        self._db_config = None
        self._pool = None

    @property
    def db_config(self) -> DBConfig:
        if self._db_config is None:
            self._db_config = DBConfig(driver=DBDriver.AZURE_SQL, **self.config_overrides)
        return self._db_config

    def _build_connection_string(self) -> str:
        return build_odbc_connection_string(self.db_config)

    def _get_azure_token_bytes(self) -> bytes:
        from azure.identity import DefaultAzureCredential

        cfg = self.db_config
        credential = DefaultAzureCredential()
        token = credential.get_token(cfg.token_url or "https://database.windows.net/.default")
        token_bytes = token.token.encode("utf-16-le")
        return struct.pack(f"<I{len(token_bytes)}s", len(token_bytes), token_bytes)

    async def _get_pool(self) -> aioodbc.Pool:
        if AsyncAzureSQLPool._pool_singleton is None:
            conn_str = self._build_connection_string()
            kwargs = {"dsn": conn_str, "autocommit": False}
            if self.db_config.authmode == AuthMode.AZURE_FEDERATED_IDENTITY:
                kwargs["attrs_before"] = {1256: self._get_azure_token_bytes()}
            min_size = self.db_config.min_size or 1
            max_size = self.db_config.max_size or 10
            AsyncAzureSQLPool._pool_singleton = await aioodbc.create_pool(
                minsize=min_size, maxsize=max_size, **kwargs
            )
            logger.debug("Async Azure SQL connection pool initialized.")
        return AsyncAzureSQLPool._pool_singleton

    async def close_pool(self):
        pool = self._pool or AsyncAzureSQLPool._pool_singleton
        if pool:
            await pool.close()
            await pool.wait_closed()
            AsyncAzureSQLPool._pool_singleton = None
            self._pool = None
            logger.debug("Async Azure SQL connection pool closed.")

    @property
    async def pool(self) -> aioodbc.Pool:
        """
        Expose the underlying aioodbc pool for direct access.
        Use this when you need fine-grained control over connections
        or transactions beyond the built-in query methods.
        """
        return await self._get_pool()

    @tracer.start_as_current_span("azure_sql_async_execute_query", record_exception=False)
    async def async_execute_query(
        self,
        query_or_filename: str,
        query_params: tuple = (),
        is_file: bool = False,
        format_params: dict = None,
        use_executemany: bool = False,
        max_retries: int = 3,
        delay_cap: int = 30,
    ):
        """
        Execute a SQL query asynchronously against Azure SQL.

        Matches the AsyncPostgres.async_execute_query() interface exactly.
        Returns (rows, columns) when SELECT, else ([], []).
        """
        query = self.utilities.read_file(query_or_filename) if is_file else query_or_filename

        if format_params:
            query = query.format(**format_params)

        pool = await self._get_pool()
        attempt = 0

        while attempt < max_retries:
            async with pool.acquire() as conn:
                try:
                    async with conn.cursor() as cursor:
                        if use_executemany:
                            logger.debug("Using executemany for bulk execution.")
                            await cursor.executemany(query, query_params)
                        else:
                            await cursor.execute(query, query_params)

                        if cursor.description:
                            rows = await cursor.fetchall()
                            columns = [desc[0] for desc in cursor.description]
                            return rows, columns
                        else:
                            await conn.commit()
                            return [], []

                except Exception as err:
                    await conn.rollback()
                    transient_keywords = [
                        "transient",
                        "connection",
                        "timeout",
                        "unavailable",
                        "reset",
                    ]
                    is_transient = any(kw in str(err).lower() for kw in transient_keywords)

                    if not is_transient:
                        logger.error(f"Non-transient error, raising immediately: {err}")
                        raise

                    attempt += 1
                    logger.warning(f"Attempt {attempt} of {max_retries} failed: {err}")
                    if attempt < max_retries:
                        delay = min((2**attempt) * 5, delay_cap)
                        logger.info(f"Retrying after {delay}s...")
                        await asyncio.sleep(delay)
                    else:
                        logger.error("Max retries reached.")
                        raise

    @tracer.start_as_current_span("azure_sql_async_bulk_insert", record_exception=False)
    async def async_bulk_insert(self, table_name: str, table_col_name: list, chunk: list):
        """
        Asynchronously bulk insert rows into Azure SQL.

        Matches the AsyncPostgres.async_bulk_insert() interface.
        Uses executemany instead of Postgres COPY.
        """
        placeholders = ", ".join(["?"] * len(table_col_name))
        columns = ", ".join(table_col_name)
        query = f"INSERT INTO {table_name} ({columns}) VALUES ({placeholders})"

        pool = await self._get_pool()
        async with pool.acquire() as conn:
            try:
                async with conn.cursor() as cursor:
                    await cursor.executemany(query, chunk)
                await conn.commit()
                logger.debug(f"Async bulk insert into {table_name} completed successfully.")
            except Exception as e:
                await conn.rollback()
                logger.error(f"Error during async bulk insert into {table_name}: {e}")
                raise
