import random
import struct
import time
from contextlib import contextmanager

import pandas as pd
import pyodbc

from connecthub.helpers.azure_sql import build_odbc_connection_string, is_token_auth
from connecthub.helpers.dbconfig import DBConfig, DBDriver
from connecthub.logger import get_logger, tracer
from connecthub.utilities import Utilities

logger = get_logger()


class SyncAzureSQLClient:
    """
    Manages a synchronous client connection to Azure SQL using pyodbc.

    Creates a single connection per instance. Provides built-in query and insert
    methods matching the SyncPostgres interface. For fine-grained transaction or
    rollback control, use the `get_connection()` context manager to access the
    underlying pyodbc connection directly.

    Authentication modes:
      - PASSWORD:                 uses AZURE_SQL_PASSWORD env var
      - AZURE_IDENTITY:           uses ActiveDirectoryMsi via ODBC driver
      - AZURE_FEDERATED_IDENTITY: fetches AAD token via DefaultAzureCredential,
                                  passed via attrs_before (workload identity)

    Environment variables (auto-populated when not passed explicitly):
      AZURE_SQL_HOST, AZURE_SQL_PORT, AZURE_SQL_DATABASE,
      AZURE_SQL_USERNAME, AZURE_SQL_PASSWORD
    """

    # Class-level singleton pattern (matches SyncPostgres pattern)
    _connection_singleton = None

    def __init__(self, sql_file_dir: str | None = None, **config_overrides):
        self.config_overrides = config_overrides
        self.sql_file_dir = sql_file_dir
        self.utilities = Utilities(sql_file_dir)
        self._db_config = None

    @property
    def db_config(self) -> DBConfig:
        if self._db_config is None:
            self._db_config = DBConfig(driver=DBDriver.AZURE_SQL, **self.config_overrides)
        return self._db_config

    def _build_connection_string(self) -> str:
        return build_odbc_connection_string(self.db_config)

    def _get_azure_token_bytes(self) -> bytes:
        """Convert Azure AD access token to the byte format pyodbc expects."""
        from azure.identity import DefaultAzureCredential

        cfg = self.db_config
        credential = DefaultAzureCredential()
        token = credential.get_token(cfg.token_url or "https://database.windows.net/.default")
        token_bytes = token.token.encode("utf-16-le")
        token_struct = struct.pack(f"<I{len(token_bytes)}s", len(token_bytes), token_bytes)
        return token_struct

    def connect(self, max_retries: int = 3, backoff_second: float = 1) -> pyodbc.Connection:
        conn_str = self._build_connection_string()
        for attempt in range(max_retries):
            try:
                if is_token_auth(self.db_config.authmode):
                    token_bytes = self._get_azure_token_bytes()
                    conn = pyodbc.connect(conn_str, attrs_before={1256: token_bytes})
                else:
                    conn = pyodbc.connect(conn_str)
                logger.debug("Azure SQL connection established successfully.")
                return conn
            except pyodbc.OperationalError as oe:
                logger.warning(f"Attempt {attempt + 1} failed: {oe}")
                if attempt < max_retries - 1:
                    delay = backoff_second * (2**attempt)
                    logger.debug(f"Retrying in {delay}s...")
                    time.sleep(delay)
                else:
                    logger.error(
                        f"Failed to connect to Azure SQL after {max_retries} attempts: {oe}"
                    )
                    raise

    @tracer.start_as_current_span("azure_sql_sync_execute_query", record_exception=False)
    def sync_execute_query(
        self,
        query_or_filename: str,
        query_params: tuple | list[tuple] = (),
        is_file: bool = False,
        fetch: bool = False,
        fetch_mode: str = "all",
        fetch_rows: int = 0,
        with_header: bool = False,
        column_str: str = None,
        format_params: dict = None,
        max_retries: int = 3,
        base_delay: float = 2.0,
        delay_cap: int = 30,
        bulk: bool = False,
        auto_commit: bool = False,
    ):
        """
        Execute a SQL query against Azure SQL.

        Matches the SyncPostgres.sync_execute_query() interface exactly so callers
        can swap connectors without changing their code.
        """
        query = self.utilities.read_file(query_or_filename) if is_file else query_or_filename

        if format_params or column_str:
            combined = format_params.copy() if format_params else {}
            if column_str:
                combined["columns"] = column_str
            query = query.format(**combined)

        if fetch_mode == "many" and fetch_rows <= 0:
            raise ValueError("fetch_rows must be > 0 when fetch_mode is 'many'")

        attempt = 0
        while attempt < max_retries:
            try:
                conn = self.connect()
                conn.autocommit = auto_commit
                try:
                    with conn.cursor() as cursor:
                        if bulk:
                            logger.debug("Executing bulk query with executemany.")
                            cursor.fast_executemany = True
                            cursor.executemany(query, query_params)
                        else:
                            logger.debug("Executing single query with execute.")
                            cursor.execute(query, query_params)

                        if not fetch:
                            if not auto_commit:
                                conn.commit()
                            logger.debug(f"Query executed successfully on attempt {attempt + 1}.")
                            return

                        fetch_methods = {
                            "all": cursor.fetchall,
                            "many": lambda: cursor.fetchmany(fetch_rows),
                            "one": cursor.fetchone,
                        }
                        if fetch_mode not in fetch_methods:
                            raise ValueError(
                                f"Invalid fetch_mode: {fetch_mode}. Use 'all', 'many', or 'one'."
                            )

                        rows = fetch_methods[fetch_mode]()

                        if with_header:
                            headers = [desc[0] for desc in cursor.description]
                            return pd.DataFrame(
                                [dict(zip(headers, row, strict=False)) for row in rows]
                            )

                        logger.debug(f"Fetched {len(rows) if rows else 0} rows.")
                        return rows
                finally:
                    conn.close()

            except (pyodbc.OperationalError, pyodbc.DatabaseError) as db_err:
                attempt += 1
                logger.warning(f"Attempt {attempt} failed: {db_err}")
                if attempt < max_retries:
                    sleep_time = min(
                        base_delay * (2 ** (attempt - 1)) + random.uniform(0, 1),
                        delay_cap,
                    )
                    logger.info(f"Retrying in {sleep_time:.2f}s...")
                    time.sleep(sleep_time)
                else:
                    logger.error("Max retries reached.")
                    raise

            except Exception as e:
                logger.exception(f"Unexpected error during query execution: {e}")
                raise

    @tracer.start_as_current_span("azure_sql_sync_bulk_insert", record_exception=False)
    def sync_bulk_insert(self, table_name: str, table_col_name: list, chunk: list):
        """
        Bulk insert into Azure SQL using fast_executemany (pyodbc).

        Matches the SyncPostgres.sync_bulk_insert() interface.
        Uses pyodbc's fast_executemany instead of Postgres COPY.
        """
        placeholders = ", ".join(["?"] * len(table_col_name))
        columns = ", ".join(table_col_name)
        query = f"INSERT INTO {table_name} ({columns}) VALUES ({placeholders})"

        try:
            conn = self.connect()
            try:
                with conn.cursor() as cursor:
                    cursor.fast_executemany = True
                    cursor.executemany(query, chunk)
                conn.commit()
                logger.debug(f"Bulk insert into {table_name} completed successfully.")
            finally:
                conn.close()

        except pyodbc.OperationalError as oe:
            logger.error(f"Database connection error during bulk insert: {oe}")
            raise

        except pyodbc.DatabaseError as de:
            logger.error(f"Database error during bulk insert: {de}")
            raise

        except Exception as e:
            logger.error(f"Unexpected error during bulk insert: {e}")
            raise

    def close_connection(self):
        """Close any cached connection (for consistency with singleton pattern)"""
        if SyncAzureSQLClient._connection_singleton:
            try:
                SyncAzureSQLClient._connection_singleton.close()
            except Exception:
                pass  # Connection might already be closed
            SyncAzureSQLClient._connection_singleton = None
            logger.debug("Sync Azure SQL connection closed.")

    @contextmanager
    def get_connection(self):
        """
        Yield the underlying pyodbc connection for direct access.
        Use this when you need manual transaction control, rollback logic,
        or multi-step operations on a single connection.

        Example usage:
            with client.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("INSERT INTO ...")
                cursor.execute("UPDATE ...")
                conn.commit()
        """
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()
