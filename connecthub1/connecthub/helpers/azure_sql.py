import struct

from connecthub.helpers.dbconfig import AuthMode, DBConfig

SQL_COPT_SS_ACCESS_TOKEN = 1256
DEFAULT_AZURE_SQL_TOKEN_URL = "https://database.windows.net/.default"


def is_token_auth(auth_mode: AuthMode | None) -> bool:
    return auth_mode in {AuthMode.AZURE_IDENTITY, AuthMode.AZURE_FEDERATED_IDENTITY}


def pack_azure_sql_token(token: str) -> bytes:
    token_bytes = token.encode("utf-16-le")
    return struct.pack(f"<I{len(token_bytes)}s", len(token_bytes), token_bytes)


def build_odbc_connection_string(cfg: DBConfig) -> str:
    encrypt = "yes" if cfg.encrypt else "no"
    trust = "yes" if cfg.trust_server_certificate else "no"
    base = (
        f"DRIVER={{{cfg.odbc_driver}}};"
        f"SERVER={cfg.host},{cfg.port};"
        f"DATABASE={cfg.dbname};"
        f"Encrypt={encrypt};"
        f"TrustServerCertificate={trust};"
    )
    if cfg.authmode == AuthMode.AZURE_IDENTITY:
        return base + "Authentication=ActiveDirectoryMsi;"
    if is_token_auth(cfg.authmode):
        return base
    return base + f"UID={cfg.user};PWD={cfg.password.get_secret_value()};"


def build_sqlalchemy_azure_sql_url(cfg: DBConfig, async_driver: bool = False):
    from sqlalchemy.engine import URL

    drivername = "mssql+aioodbc" if async_driver else "mssql+pyodbc"
    return URL.create(
        drivername,
        query={"odbc_connect": build_odbc_connection_string(cfg)},
    )
