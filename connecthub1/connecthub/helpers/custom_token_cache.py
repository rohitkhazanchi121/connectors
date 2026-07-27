import os
import threading
import urllib.parse
from datetime import UTC, datetime, timedelta

from azure.core.exceptions import ClientAuthenticationError
from azure.identity import DefaultAzureCredential

from connecthub.logger import get_logger

logger = get_logger()


class CustomTokenCache:
    """Single-flight, thread-safe token cache for Azure AD access tokens."""

    def __init__(self, credential=None, scope: str = None):
        self._credential = credential or DefaultAzureCredential()
        self._authority_host = os.environ.get("AZURE_AUTHORITY_HOST")
        self._client_id = os.environ.get("AZURE_CLIENT_ID")
        self._tenant_id = os.environ.get("AZURE_TENANT_ID")
        self._federated_token_file = os.environ.get("AZURE_FEDERATED_TOKEN_FILE")
        self._scope = scope or os.environ.get(
            "HIVE_AAD_SCOPE", "https://ossrdbms-aad.database.windows.net/.default"
        )

        self._lock = threading.Lock()
        self._token_str: str | None = None
        self._token_raw: str | None = None
        self._expires_on: datetime | None = None

        self._refresh_in_progress = False
        self._refresh_event = threading.Event()
        self._refresh_event.set()

    def is_auth_used(self) -> bool:
        """funtion cehcking env vars are available for workload identity
            added to match mqtt WorkloadIDSettings functionality

        Returns:
            bool: _description_
        """
        return all(
            [
                self._authority_host is not None,
                self._client_id is not None,
                self._tenant_id is not None,
                self._federated_token_file is not None,
                self._scope is not None,
            ]
        )

    def _is_valid(self) -> bool:
        if not self._token_str or not self._expires_on:
            return False
        return datetime.now(UTC) + timedelta(minutes=5) < self._expires_on

    def get_raw_token(self) -> str:
        """Return the cached raw Azure AD token.

        Azure SQL ODBC token authentication uses this raw token before it is
        encoded and packed into the SQL Server access-token attribute format.
        """
        if self._is_valid():
            return self._token_str

        if self._refresh_in_progress:
            self._refresh_event.wait(timeout=5.0)
            if self._is_valid():
                return self._token_str

        with self._lock:
            if self._is_valid():
                return self._token_str

            self._refresh_in_progress = True
            self._refresh_event.clear()

            try:
                token = self._credential.get_token(self._scope)
                expires_on = (
                    datetime.fromtimestamp(token.expires_on, tz=UTC)
                    if isinstance(token.expires_on, (int | float))
                    else token.expires_on
                )
                logger.debug(f"Obtained new token that expires on {expires_on}!")

                self._token_raw = token.token
                self._token_str = token.token
                self._expires_on = expires_on
            except ClientAuthenticationError as e:
                logger.exception(f"Failed to get auth token.:{e}")
                raise
            finally:
                self._refresh_in_progress = False
                self._refresh_event.set()

            return self._token_str

    def get_token(self) -> str:
        """Return the cached token URL-encoded for password-style auth.

        Azure Database for PostgreSQL uses this value as the psycopg password,
        so the raw Azure AD token is URL-quoted before being returned.
        """
        return urllib.parse.quote_plus(self.get_raw_token())

    def get_token_with_expiry(self) -> tuple[str, float]:
        """Returns the raw token and its expiration time."""
        self.get_token()  # Ensure we have a valid token
        return self._token_raw, float(self._expires_on.timestamp())

    def invalidate(self) -> None:
        with self._lock:
            self._token_str = None
            self._token_raw = None
            self._expires_on = None
