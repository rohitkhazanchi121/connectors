import io
import random
import time

import pandas as pd
import psycopg
from psycopg_pool import PoolTimeout

from connecthub.helpers.custom_sync_pool import CustomSyncConnectionPool
from connecthub.helpers.dbconfig import DBConfig, DBDriver
from connecthub.logger import get_logger, tracer
from connecthub.utilities import Utilities
from connecthub.warnings_utils import deprecated

logger = get_logger()


class SyncPostgres:
    _sync_pool_singleton = None

    def __init__(self, sql_file_dir=None, **config_overrides):
        self.config_overrides = config_overrides
        self.sql_file_dir = sql_file_dir
        self.utilities = Utilities(sql_file_dir)
        self._db_config = None  # Lazy initialization

    @property
    def db_config(self):
        """Lazy initialization of DBConfig"""
        if self._db_config is None:
            self._db_config = DBConfig(driver=DBDriver.POSTGRES, **self.config_overrides)
        return self._db_config

    @staticmethod
    def sync_reconnect_failed(pool, reconnect_timeout):
        """Function that executes on reconnect_timeout"""
        logger.critical(
            f"Couldnt get synchronous connection to database despite retries and reached RECONNECT_TIMEOUT: {reconnect_timeout}s"
        )
        logger.critical("Hint: Check database status.")

    def _get_sync_pool(self):
        if SyncPostgres._sync_pool_singleton:
            logger.debug("Using existing sync pool singleton")
            return SyncPostgres._sync_pool_singleton
        else:
            logger.debug("No active connection, creating new connection")
            SyncPostgres._sync_pool_singleton = self.initialize_sync_pool()
            return SyncPostgres._sync_pool_singleton

    @classmethod
    def close(cls):
        """Close the shared sync connection pool if it exists."""
        if cls._sync_pool_singleton is None:
            return

        cls._sync_pool_singleton.close()
        cls._sync_pool_singleton = None
        logger.debug("Sync connection pool closed.")

    @deprecated(
        "SyncPostgres.close_pool() is deprecated and will be removed in a future release. "
        "Use SyncPostgres.close() instead."
    )
    def close_pool(self):
        self.close()

    @tracer.start_as_current_span("initialize_synchronous_pool", record_exception=False)
    def initialize_sync_pool(self, reconnect_failed_callback=None):
        """
        Initialize the synchronous connection pool based on self.db_config
        Args:
            reconnect_failed_callback (Optional[Callable]): Callback invoked when reconnection
                attempts fail. If not provided, a default logging callback is used.
        Returns:
            ConnectionPool: An instance of the ConnectionPool class initialized with the provided or default parameters.
        Raises:
            ValueError: If the provided timeout or reconnect_timeout value is not an integer.
            RuntimeError: If there is a timeout while trying to acquire connections from the pool.
            RuntimeError: If there is an operational error while connecting to the database.
            RuntimeError: For any other exceptions that occur during the initialization of the connection pool.
        """
        try:
            kwargs = {
                "conn_config": self.db_config,
                "open": True,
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

    @tracer.start_as_current_span("postgres_sync_execute_query", record_exception=False)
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
        Executes a query with optional fetch, formatting, bulk insert, and retry support.

        Args:
            query_or_filename (str): SQL string or file path.
            query_params (tuple | list[tuple]): Single or multiple sets of query parameters.
            is_file (bool): If True, query_or_filename is treated as a file path.
            fetch (bool): If True, results will be fetched.
            fetch_mode (str): 'all', 'many', or 'one' for fetch operations.
            fetch_rows (int): Row count to fetch if fetch_mode is 'many'.
            with_header (bool): If True, returns DataFrame with column headers.
            column_str (str): Optional string to inject into the query for column selection.
            format_params (dict): Optional dict for string formatting into the query.
            max_retries (int): Retry attempts on failure.
            base_delay (float): Initial delay in seconds between retries.
            delay_cap (int): Maximum delay between retries.
            bulk (bool): If True, executes query with `executemany`.
            auto_commit (bool): If True, sets autocommit on connection.

        Returns:
            Query result (list or DataFrame) if fetch=True, else None.
        """
        query = self.utilities.read_file(query_or_filename) if is_file else query_or_filename

        if format_params or column_str:
            combined_format = format_params.copy() if format_params else {}
            if column_str:
                combined_format["columns"] = column_str
            query = query.format(**combined_format)

        if fetch_mode == "many" and fetch_rows <= 0:
            raise ValueError("fetch_rows must be > 0 when fetch_mode is 'many'")

        sync_pool = self._get_sync_pool()

        attempt = 0
        while attempt < max_retries:
            conn = None
            try:
                with sync_pool.connection() as conn:
                    if auto_commit:
                        conn.autocommit = True
                        with conn.cursor() as cursor:
                            logger.debug("Executing single query with execute and autocommit")
                            cursor.execute(query, query_params)
                            logger.debug(
                                f"Query with autocommit executed successfully on attempt {attempt + 1}"
                            )
                            return
                    else:
                        with conn.transaction():
                            with conn.cursor() as cursor:
                                if bulk:
                                    logger.debug("Executing bulk query with executemany.")
                                    cursor.executemany(query, query_params)
                                else:
                                    logger.debug("Executing single query with execute.")
                                    cursor.execute(query, query_params)

                                if not fetch:
                                    logger.debug(
                                        f"Query executed successfully on attempt {attempt + 1}"
                                    )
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

                                logger.debug(
                                    f"Fetched data, Total rows: {len(rows) if rows is not None else 'None'}"
                                )
                                return rows

            except (psycopg.OperationalError, psycopg.DatabaseError) as db_err:
                attempt += 1
                logger.warning(f"Attempt {attempt} failed due to database error: {db_err}")
                if attempt < max_retries:
                    sleep_time = min(
                        base_delay * (2 ** (attempt - 1)) + random.uniform(0, 1),
                        delay_cap,
                    )
                    logger.info(f"Retrying in {sleep_time:.2f} seconds...")
                    time.sleep(sleep_time)
                else:
                    logger.error("Max retries reached. Raising database error.")
                    raise db_err

            except Exception as e:
                logger.exception(f"Unexpected error during query execution: {e}")
                raise e

    @tracer.start_as_current_span("postgres_sync_bulk_insert", record_exception=False)
    def sync_bulk_insert(self, table_name: str, table_col_name: list, chunk: list):
        """
        Perform a bulk insert operation into a PostgreSQL table using the COPY command.
        Args:
            table_name (str): The name of the table to insert data into.
            table_col_name (list): A list of column names corresponding to the table.
            chunk (list): A list of rows, where each row is a list of values to be inserted.
        Raises:
            RuntimeError: If there is a database connection issue, a general database error, a memory error, or any unexpected error during the COPY operation.
        """

        sync_pool = self._get_sync_pool()

        try:
            with sync_pool.connection() as conn:
                with conn.cursor() as cur:
                    rows = io.StringIO(
                        "\n".join(
                            "\t".join(str(x) if x is not None else "" for x in row) for row in chunk
                        )
                        + "\n"
                    )
                    with cur.copy(
                        f"""
                        COPY {table_name} {"(" + ", ".join(table_col_name) + ")"}
                        FROM STDIN WITH (FORMAT csv, DELIMITER E'\t')
                        """
                    ) as copy:
                        while data := rows.read(1024):
                            copy.write(data)

            logger.debug("Data written to the database successfully.")

        except psycopg.OperationalError as oe:
            logger.error(f"Database connection error: {oe}")
            raise oe

        except psycopg.DatabaseError as de:
            logger.error(f"General database error: {de}")
            raise de

        except MemoryError as me:
            logger.error("Memory error while processing COPY operation.")
            raise me

        except Exception as e:
            logger.error(f"Unexpected error during COPY operation: {e}")
            raise e
