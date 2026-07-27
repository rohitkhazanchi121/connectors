"""
Custom asynchronous PostgreSQL connection pool with support for Azure AD authentication.

This module defines `CustomAsyncConnectionPool`, a subclass of `psycopg_pool.AsyncConnectionPool`
that can authenticate to Azure Database for PostgreSQL using either:
  - Traditional password-based connections, or
  - Azure Active Directory (AAD) tokens acquired via `DefaultAzureCredential`.

The pool builds base connection info (dbname, user, host, port) and dynamically supplies
keyword arguments (`sslmode` and `password/token`) at acquire-time. For AAD, tokens are URL-quoted
and cached until ~60 seconds before expiry to minimize authentication calls.

Environment variables supported (used as defaults if not provided via `conn_config`):
    PG_USERNAME, PG_HOST, PG_PORT, PG_DATABASE, PG_PASSWORD
"""

from collections.abc import Callable

from azure.identity import DefaultAzureCredential
from psycopg_pool import AsyncConnectionPool

from connecthub.helpers.custom_token_cache import CustomTokenCache
from connecthub.helpers.dbconfig import AuthMode, DBConfig
from connecthub.logger import get_logger

logger = get_logger()


class CustomAsyncConnectionPool(AsyncConnectionPool):
    """Asynchronous PostgreSQL connection pool with optional Azure AD token auth.

    This pool wraps `psycopg_pool.AsyncConnectionPool` and injects dynamic
    connection kwargs depending on the selected connection type:

    - `authmode='password'`: Uses `sslmode='prefer'` and a static password.
    - `authmode != 'password'` (e.g., `'aad'`): Acquires an Azure AD token,
      uses `sslmode='require'`, and supplies the token as the password
      (as required by Azure Database for PostgreSQL with AAD).

    Args:
        conn_config (Optional[DBConfig]): instance of configuration class that may include:
            - `credential`: An async Azure credential (default: `DefaultAzureCredential()`).
            - `user`: Database user (default: env `PG_USERNAME`).
            - `host`: Database host (default: env `PG_HOST`).
            - `port`: Port as int/str (default: env `PG_PORT` or `"5432"`).
            - `dbname`: Database name (default: env `PG_DATABASE`).
            - `authmode`: `"password"` or any other value to use AAD (default: `"password"`).
            - `password`: Static password (default: env `PG_PASSWORD`).
        min_size (int): Minimum number of connections maintained by the pool. Defaults to 4.
        max_size (Optional[int]): Maximum number of connections allowed in the pool. Defaults to 10.
        timeout (float): Seconds to wait for a connection from the pool before timing out. Defaults to 5.0.
        open (bool): Whether to open initial connections immediately on pool creation. Defaults to False.
        reconnect_timeout (float): Seconds to wait before retrying reconnection after a failure. Defaults to 5.0.
        reconnect_failed (Optional[Callable]): Callback invoked when reconnection attempts fail. Defaults to None.
        configure (Optional[Callable]): Callable to configure a connection right after it is created. Defaults to None.
        check (Optional[Callable]): Callable to validate a connection when it is acquired. Defaults to None.
        reset (Optional[Callable]): Callable to reset a connection when it is returned to the pool. Defaults to None.
        close_returns (bool): Whether `close()` returns connections or just closes them. Defaults to False. Set to true for SQLAlchemy.
        name (Optional[str]): A friendly name for the pool (used in logs/diagnostics). Defaults to None.
        num_workers (int): Number of worker tasks used internally by the pool. Defaults to 3.

    Notes:
        - For Azure AD auth, the retrieved token is URL-quoted and cached until
          ~60 seconds before expiry for efficiency.
        - `sslmode` differs between auth types:
          * Password auth: `'prefer'` (allows SSL if available)
          * AAD token: `'require'` (Azure PG requires SSL with AAD)
    """

    def __init__(
        self,
        conn_config: DBConfig | None = None,
        *,
        min_size: int | None = 5,
        max_size: int | None = 10,
        timeout: float | None = 240.0,
        open: bool | None = False,
        reconnect_timeout: float | None = 180.0,
        reconnect_failed: Callable | None = None,
        configure: Callable | None = None,
        check: Callable | None = None,
        reset: Callable | None = None,
        close_returns: bool | None = False,
        name: str | None = None,
        num_workers: int | None = 3,
    ):
        """Initialize the connection pool with base connection info and dynamic kwargs.

        The constructor sets up credential sources, environment fallbacks, and the
        base `conninfo` string (dbname, user, host, port). It defines an async
        `dynamic_kwargs` coroutine that supplies `sslmode` and either a static password
        or an Azure AD token at acquire-time, depending on `connection_type`.

        See the class docstring for detailed argument descriptions.
        """
        self.conn_config = conn_config
        self.credential = (
            self.conn_config.credential
            if hasattr(self.conn_config, "credential")
            else DefaultAzureCredential()
        )

        logger.debug(
            f"""
                Initializing asynchronous connection pool with:
                user:{self.conn_config.user},
                host:{self.conn_config.host},
                port:{self.conn_config.port},
                dbname:{self.conn_config.dbname},
                auth_mode:{self.conn_config.authmode},
                ssl_mode:{self.conn_config.sslmode},
                password:{self.conn_config.password},
                min_size:{min_size},
                max_size:{max_size},
                timeout:{timeout},
                reconnect_timeout:{reconnect_timeout}
            """
        )
        self._token_cache = CustomTokenCache(
            credential=self.credential, scope=self.conn_config.token_url
        )

        base_conninfo = (
            f"dbname={self.conn_config.dbname} "
            f"user={self.conn_config.user} "
            f"host={self.conn_config.host} "
            f"port={self.conn_config.port}"
        )

        def dynamic_kwargs() -> dict[str, str]:
            """Build dynamic connection kwargs based on `connection_type`.

            Returns:
                dict: For password auth:
                    `{'sslmode': 'prefer', 'password': <password>}`.
                    For Azure AD auth:
                    `{'sslmode': 'require', 'password': <aad_token>}`.
            """
            if self.conn_config.authmode == AuthMode.PASSWORD:
                pwd = self.conn_config.password.get_secret_value()
            else:
                pwd = self._token_cache.get_token()
            return {"sslmode": self.conn_config.sslmode.value, "password": pwd}

        super().__init__(
            conninfo=base_conninfo,
            kwargs=dynamic_kwargs,
            min_size=min_size,
            max_size=max_size,
            timeout=timeout,
            open=open,
            reconnect_timeout=reconnect_timeout,
            reconnect_failed=reconnect_failed,
            configure=configure,
            check=check,
            reset=reset,
            close_returns=close_returns,
            name=name,
            num_workers=num_workers,
        )
