import os
import time
from typing import Any

import databricks.sql as dbsql
from azure.identity import ClientSecretCredential, DefaultAzureCredential

from connecthub.logger import get_logger

logger = get_logger()


class Databricks:
    _connect_singleton = None

    def __init__(
        self,
        server_hostname: str | None = None,
        http_path: str | None = None,
        credential: Any | None = None,
    ):
        self._token = None
        self._token_expiry = None
        self._credential = credential
        self.conn_config = self._build_conn_config(server_hostname, http_path)

    def _credential_envs(self):
        return {
            "tenant_id": "AZURE_TENANT_ID",
            "client_id": "AZURE_CLIENT_ID",
            "client_secret": "AZURE_CLIENT_SECRET",
        }

    def _connection_envs(self):
        return {
            "server_hostname": "DB_SERVER_HOSTNAME",
            "http_path": "DB_HTTP_PATH",
        }

    def _get_required_env(self, env_name: str):
        try:
            return os.environ[env_name]
        except KeyError as e:
            logger.error(f"Missing required environment variable: {env_name}")
            raise RuntimeError(f"Environment variable '{env_name}' is not set.") from e

    def _build_conn_config(
        self,
        server_hostname: str | None = None,
        http_path: str | None = None,
    ):
        credential_envs = self._credential_envs()
        connection_envs = self._connection_envs()

        return {
            "tenant_id": self._get_required_env(credential_envs["tenant_id"]),
            "client_id": self._get_required_env(credential_envs["client_id"]),
            "client_secret": os.getenv(credential_envs["client_secret"]),
            "server_hostname": server_hostname
            or self._get_required_env(connection_envs["server_hostname"]),
            "http_path": http_path or self._get_required_env(connection_envs["http_path"]),
        }

    def _get_token_scope(self):
        return self._get_required_env("DATABRICKS_TOKEN_SCOPE")

    def _create_credential(self):
        if self._credential is not None:
            return self._credential

        if self.conn_config.get("client_secret"):
            return ClientSecretCredential(
                tenant_id=self.conn_config["tenant_id"],
                client_id=self.conn_config["client_id"],
                client_secret=self.conn_config["client_secret"],
            )

        return DefaultAzureCredential(
            managed_identity_client_id=self.conn_config["client_id"],
        )

    def _get_token(self):
        now = time.time()

        if (
            self._token is not None
            and self._token_expiry is not None
            and now < self._token_expiry - 300
        ):
            logger.info("Using cached Databricks token.")
            return self._token

        try:
            credential = self._create_credential()
            token_obj = credential.get_token(self._get_token_scope())

            self._token = token_obj.token
            self._token_expiry = token_obj.expires_on

            logger.info("Databricks token refreshed.")
            return self._token

        except Exception as e:
            logger.error(f"Databricks token generation failed: {str(e)}")
            raise

    def _connect(self):
        try:
            connection = dbsql.connect(
                server_hostname=self.conn_config["server_hostname"],
                http_path=self.conn_config["http_path"],
                access_token=self._get_token(),
            )

            logger.info("Connected to Databricks SQL successfully.")
            type(self)._connect_singleton = connection
            return connection

        except Exception as e:
            logger.error(f"Failed to connect to Databricks: {str(e)}")
            raise

    def _read_sql_file(self, query_path: str):
        try:
            with open(query_path) as file:
                file_content = file.read()

            logger.debug(f"file content, {file_content}")
            return file_content

        except FileNotFoundError as e:
            logger.error(f"SQL file not found: {query_path}, {e}")
            raise

        except Exception as e:
            logger.error(f"Error reading SQL file from {query_path}, {e}")
            raise

    def _get_connection(self):
        now = time.time()

        if (
            getattr(type(self), "_connect_singleton", None)
            and self._token_expiry
            and now < self._token_expiry - 300
        ):
            logger.info("Using existing Databricks connection")
            return type(self)._connect_singleton

        logger.info("Token expired or no connection, creating new connection")
        return self._connect()

    async def fetch_data(
        self,
        query_or_filename: str,
        query_params: tuple = (),
        query_dir: str | None = None,
        is_file: bool = True,
        headers: bool = False,
        fetch_mode: str = "all",
        chunk_size: int = 0,
        async_queue=None,
    ):
        try:
            if is_file:
                query_path = (
                    os.path.join(query_dir, query_or_filename) if query_dir else query_or_filename
                )

                query = (
                    self._read_sql_file(query_path)
                    if os.path.isfile(query_path)  # noqa: ASYNC240
                    else query_or_filename
                )
            else:
                query = query_or_filename

            logger.debug(f"Executing query: {query} with params: {query_params}")

            connection = self._get_connection()

            with connection.cursor() as cursor:
                cursor.execute(query, query_params)
                logger.debug("Query executed")

                column_names = [desc[0] for desc in cursor.description]

                fetch_methods = {
                    "all": cursor.fetchall,
                    "many": lambda: cursor.fetchmany(chunk_size),
                    "one": cursor.fetchone,
                }

                if fetch_mode in fetch_methods:
                    result = fetch_methods[fetch_mode]()

                    logger.debug(
                        f"Data fetched with mode '{fetch_mode}': "
                        f"{len(result) if fetch_mode != 'one' else result}"
                    )

                    if headers:
                        return result, column_names

                    return result

                if fetch_mode == "many_queue":
                    if async_queue is None:
                        raise ValueError("async_queue is required when fetch_mode='many_queue'")

                    while True:
                        rows = cursor.fetchmany(size=chunk_size)

                        if not rows:
                            break

                        await async_queue.put(rows)
                        logger.debug(f"queue size {async_queue.qsize()}")

                    await async_queue.put(None)
                    return None

                raise ValueError(f"Unsupported fetch_mode: {fetch_mode}")

        except Exception as e:
            logger.error(f"Failed to fetch data from Databricks: {str(e)}")
            raise
