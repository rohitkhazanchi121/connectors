import asyncio
import io

import psycopg
from psycopg_pool import PoolTimeout

from connecthub.helpers.custom_async_pool import CustomAsyncConnectionPool
from connecthub.helpers.dbconfig import DBConfig, DBDriver
from connecthub.logger import get_logger, tracer
from connecthub.utilities import Utilities

logger = get_logger()


class AsyncPostgres:
    _async_pool_singleton = None

    def __init__(self, sql_file_dir=None, **config_overrides):
        self.config_overrides = config_overrides
        self.sql_file_dir = sql_file_dir
        self.utilities = Utilities(sql_file_dir)
        self.reconnect_timeout = None
        self._db_config = None  # Lazy initialization

    @property
    def db_config(self):
        """Lazy initialization of DBConfig"""
        if self._db_config is None:
            self._db_config = DBConfig(driver=DBDriver.POSTGRES, **self.config_overrides)
        return self._db_config

    @staticmethod
    async def async_reconnect_failed(reconnect_timeout):
        """Function that executes on reconnect_timeout"""
        logger.critical(
            f"Couldnt get asynchronous connection to database despite retries and reached RECONNECT_TIMEOUT: {reconnect_timeout}s"
        )
        logger.critical("Hint: Check database status.")

    async def default_reconnect_failed(pool, self):
        """Handles reconnect failure with a default action"""
        # Call the static method to log the error
        await self.async_reconnect_failed(self.reconnect_timeout)

    async def _get_async_pool(self):
        if AsyncPostgres._async_pool_singleton:
            logger.debug("Using existing async pool singleton")
            return AsyncPostgres._async_pool_singleton
        else:
            logger.debug("No active connection, creating new connection")
            AsyncPostgres._async_pool_singleton = await self.initialize_async_pool()
            return AsyncPostgres._async_pool_singleton

    @tracer.start_as_current_span("initialize_asynchronous_pool", record_exception=False)
    async def initialize_async_pool(self, reconnect_failed_callback=None):
        """
        Initialize the synchronous connection pool based on self.db_cofig
        Args:
            reconnect_failed_callback (Optional[Callable]): Callback invoked when reconnection
                attempts fail. If not provided, a default logging callback is used.
        Returns:
            ConnectionPool: An instance of the ConnectionPool class initialized with the provided or default parameters.
        Raises:
            ValueError: If the provided timeout value is not an integer.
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
                    kwargs["reconnect_failed"] = lambda p: self.default_reconnect_failed(
                        p, self.db_config.reconnect_timeout
                    )

            async_pool = CustomAsyncConnectionPool(**kwargs)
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

    @classmethod
    async def close(cls):
        """Close the shared async connection pool if it exists."""
        if cls._async_pool_singleton is None:
            return

        await cls._async_pool_singleton.close()
        cls._async_pool_singleton = None
        logger.debug("Async connection pool closed.")

    @tracer.start_as_current_span("postgres_async_execute_query", record_exception=False)
    async def async_execute_query(
        self,
        query_or_filename: str,
        query_params: tuple,
        is_file: bool = False,
        format_params: dict = None,
        use_executemany: bool = False,
        max_retries: int = 3,
        delay_cap: int = 30,  # max sleep time in seconds
    ):
        """
        Executes a SQL query against a PostgreSQL database.
        Parameters:
            query_or_filename (str): The SQL query string or the filename containing the SQL query.
            query_params (tuple): The parameters to be used in the SQL query.
            is_file (bool): Flag indicating whether the query_or_filename is a file. Default is False.
            query_dir (str): The directory where the SQL file is located. Required if is_file is True.
            format_params (dict): A dictionary of parameters to format the SQL query string. Default is None.
            auto_commit (bool): Flag indicating whether to auto-commit the transaction. Default is False.
        Raises:
            ConnectionError: If there is an error in connecting to the database.
            Exception: If there is an error in executing the query.
            DatabaseError:  general exception for database-related errors.
        """

        query = self.utilities.read_file(query_or_filename) if is_file else query_or_filename

        async_pool = await self._get_async_pool()

        # Apply formatting if format_params is provided
        if format_params:
            query = query.format(**format_params)

        attempt = 0
        while attempt < max_retries:
            try:
                async with async_pool.connection() as conn:
                    async with conn.transaction():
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
                                return [], []

            except (psycopg.DatabaseError, psycopg.InterfaceError) as db_err:
                logger.warning(
                    f"Database error on attempt {attempt + 1} of {max_retries}: {db_err}"
                )

                attempt += 1  # Increment attempt after a failed try
                if attempt < max_retries:
                    delay = min((2**attempt) * 5, delay_cap)
                    logger.info(f"Retrying after {delay:.2f} seconds...")
                    await asyncio.sleep(delay)
                else:
                    logger.error("Max retries reached. Raising DatabaseError.")
                    raise db_err
            except Exception as e:
                logger.exception(f"Error in executing query!! {e}")
                raise e

    @tracer.start_as_current_span("postgres_async_bulk_insert", record_exception=False)
    async def async_bulk_insert(self, table_name: str, table_col_name: list, chunk: list):
        """
        Asynchronously performs a bulk insert into a PostgreSQL table using the COPY command.
        Args:
            table_name (str): The name of the table to insert data into.
            table_col_name (list): A list of column names corresponding to the table.
            chunk: The data chunk to be inserted, typically a list of tuples or lists.
        Raises:
            RuntimeError: If there is a database connection issue, a general database error,
                        a memory error, or any unexpected error during the COPY operation.
        Logs:
            Debug messages indicating the status of the connection pool and the success of the data write operation.
            Error messages for various exceptions that may occur during the operation.
        """
        async_pool = await self._get_async_pool()
        try:
            async with async_pool.connection() as conn:
                async with conn.cursor() as cur:
                    rows = io.StringIO(
                        "\n".join(
                            "\t".join(str(x) if x is not None else "" for x in row) for row in chunk
                        )
                        + "\n"
                    )
                    async with cur.copy(
                        f"""
                        COPY {table_name} {"(" + ", ".join(table_col_name) + ")"} FROM STDIN WITH (FORMAT csv, DELIMITER E'\t')
                        """
                    ) as copy:
                        while data := rows.read(1024):
                            await copy.write(data)
            logger.debug("Data written to the database successfully.")

        except psycopg.OperationalError as oe:
            logger.error(f"Database connection error: {oe}")
            raise oe

        except psycopg.DatabaseError as de:
            logger.error(f"General database error: {de}")
            raise de

        except MemoryError as me:
            logger.error("Memory error while processing COPY operation in async.")
            raise me

        except Exception as e:
            logger.error(f"Unexpected error during COPY operation in async: {e}")
            raise e
