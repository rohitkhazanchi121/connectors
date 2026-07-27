import os
import time
import urllib

import psycopg
from azure.core.exceptions import ClientAuthenticationError
from azure.identity import DefaultAzureCredential

from connecthub.logger import get_logger, tracer
from connecthub.utilities import Utilities

logger = get_logger()


class Postgres:
    def __init__(self, sql_file_dir=None):
        self.conn_config = {
            "dbname": os.environ.get("PG_DATABASE"),
            "user": os.environ.get("PG_USERNAME"),
            "host": os.environ.get("PG_HOST"),
            "port": os.environ.get("PG_PORT", "5432"),
        }
        self.sql_file_dir = sql_file_dir
        self.utilities = Utilities(sql_file_dir)

    def _get_token(self):
        try:
            credential = self.conn_config.get("credential", DefaultAzureCredential())
            token = credential.get_token("https://ossrdbms-aad.database.windows.net/.default")
            self._cached_token = urllib.parse.quote_plus(token.token)
            self._token_expiry = token.expires_on
            return self._cached_token
        except ClientAuthenticationError as e:
            logger.error(f"Failed to get Azure AD token: {e}")
            raise

    @tracer.start_as_current_span("connect_to_PG", record_exception=False)
    def connect(self, max_retries=3, backoff_second=1):
        conn_config = self.conn_config.copy()
        conn_config["password"] = os.environ.get("PG_PASSWORD") or self._get_token()
        for attempt in range(max_retries):
            try:
                conn = psycopg.connect(**conn_config)
                logger.debug(f"Database connected successfully, connection string :{conn}")
                return conn
            except psycopg.OperationalError as oe:
                logger.info(f"Attempt {attempt + 1} failed: {oe}")
                if attempt < max_retries - 1:
                    delay = backoff_second * (2**attempt)
                    logger.debug(f"retrying in {delay} seconds...")
                    time.sleep(delay)
                else:
                    logger.error(
                        f"Operational error occurred while connecting to PostgreSQL, Hint: Check database status {oe}"
                    )
                    raise oe
            except Exception as e:
                print("Here in other exceptiop")
                logger.error(
                    f"An unexpected error occurred while creating connection, Hint: Check database status': {e}"
                )
                raise e
