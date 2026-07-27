from __future__ import annotations

import os
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from sqlalchemy.engine import URL


class DBDriver(StrEnum):
    POSTGRES = "postgresql"
    AZURE_SQL = "azure_sql"
    DATABRICKS = "databricks"


class SSLMode(StrEnum):
    DISABLE = "disable"
    PREFER = "prefer"
    REQUIRE = "require"


class AuthMode(StrEnum):
    PASSWORD = "password"
    AZURE_IDENTITY = "azure_identity"
    AZURE_FEDERATED_IDENTITY = "azure_federated_identity"


class DBConfig(BaseModel):
    driver: DBDriver = Field(default=DBDriver.POSTGRES)
    host: str | None = Field(default=None, description="Hostname or IP")
    port: int | None = Field(default=None, description="TCP port for DB")
    dbname: str | None = Field(default=None, description="Database name")
    user: str | None = Field(default=None)
    password: SecretStr | None = Field(default=None, description="Database password")

    # Optional extras
    db_schema: str | None = Field(
        default="public", description="Default schema (e.g., for Postgres)."
    )
    sslmode: SSLMode | None = Field(default=SSLMode.PREFER, description="SSL mode for Postgres.")
    authmode: AuthMode | None = Field(
        default=AuthMode.PASSWORD,
        description="Authentication mode (password, azure identity, or federated identity).",
    )
    token_url: str | None = Field(default="https://ossrdbms-aad.database.windows.net/.default")
    timeout: int | None = Field(default=None, ge=1, le=1200, description="Client to pool timeout")
    reconnect_timeout: int | None = Field(
        default=None, ge=1, le=1200, description="Pool to server timeout"
    )
    min_size: int | None = Field(
        default=None, ge=1, le=20, description="Minimum numebr of connections in pool"
    )
    max_size: int | None = Field(
        default=None, ge=1, le=20, description="Maximum numebr of connections in pool"
    )

    # Connection options that become query params
    options: dict[str, str] = Field(default_factory=dict)

    # SQLAlchemy create_engine/create_async_engine passthrough kwargs.
    sqlalchemy_engine_kwargs: dict[str, Any] = Field(default_factory=dict)

    # Azure SQL specific fields
    encrypt: bool | None = Field(
        default=None, description="Enable encryption for Azure SQL connections"
    )
    trust_server_certificate: bool | None = Field(
        default=None,
        description="Trust server certificate for Azure SQL (use for self-signed certs)",
    )
    odbc_driver: str | None = Field(
        default=None,
        description="ODBC driver name for Azure SQL (e.g., 'ODBC Driver 18 for SQL Server')",
    )
    # Databricks specific fields
    http_path: str | None = Field(default=None, description="Databricks SQL warehouse HTTP path")
    catalog: str | None = Field(default=None, description="Databricks Unity Catalog catalog")
    azure_tenant_id: str | None = Field(default=None, description="Azure tenant ID")
    azure_client_id: str | None = Field(default=None, description="Azure client ID")
    azure_client_secret: SecretStr | None = Field(default=None, description="Azure client secret")

    @field_validator("port")
    def validate_port(cls, v, info):
        driver = info.data.get("driver")
        if v is None:
            # Set sensible defaults by driver
            if driver == DBDriver.POSTGRES:
                return 5432
            if driver == DBDriver.AZURE_SQL:
                return 1433
            return None

        if v <= 0 or v > 65535:
            raise ValueError("Port must be between 1 and 65535.")
        return v

    @field_validator("authmode")
    def validate_authmode(cls, v, info):
        if v is None:
            if os.environ.get("USE_AZURE_FEDERATED_IDENTITY", "false").lower().strip() == "true":
                return AuthMode.AZURE_FEDERATED_IDENTITY
            if os.environ.get("USE_AZURE_IDENTITY", "false").lower().strip() == "true":
                return AuthMode.AZURE_IDENTITY
            return AuthMode.PASSWORD
        return v

    @model_validator(mode="before")
    @classmethod
    def populate_from_env(cls, data: Any) -> Any:
        """
        Fill missing fields using PG_* environment variables.
        This runs before field parsing/coercion, so strings from env can be converted later.
        """
        if not isinstance(data, dict):
            return data
        d = {**data}  # shallow copy

        driver = d.get("driver", DBDriver.POSTGRES)
        if driver == DBDriver.AZURE_SQL:
            d.setdefault("host", os.getenv("AZURE_SQL_HOST"))
            d.setdefault("port", os.getenv("AZURE_SQL_PORT"))
            d.setdefault("dbname", os.getenv("AZURE_SQL_DATABASE"))
            d.setdefault("user", os.getenv("AZURE_SQL_USERNAME"))
            d.setdefault(
                "trust_server_certificate",
                os.getenv("AZURE_SQL_TRUST_SERVER_CERTIFICATE"),
            )
            d.setdefault("odbc_driver", os.getenv("ODBC_DRIVER", "ODBC Driver 18 for SQL Server"))
            if "password" not in d:
                pwd = os.getenv("AZURE_SQL_PASSWORD")
                if pwd:
                    d["password"] = pwd
        elif driver == DBDriver.DATABRICKS:
            d.setdefault("host", os.getenv("DB_SERVER_HOSTNAME"))
            d.setdefault("http_path", os.getenv("DB_HTTP_PATH"))
            d.setdefault("catalog", os.getenv("DATABRICKS_CATALOG"))
            d.setdefault("db_schema", os.getenv("DATABRICKS_SCHEMA"))
            d.setdefault("azure_tenant_id", os.getenv("AZURE_TENANT_ID"))
            d.setdefault("azure_client_id", os.getenv("AZURE_CLIENT_ID"))
            if "azure_client_secret" not in d:
                secret = os.getenv("AZURE_CLIENT_SECRET")
                if secret:
                    d["azure_client_secret"] = secret
        else:
            d.setdefault("host", os.getenv("PG_HOST"))
            d.setdefault("port", os.getenv("PG_PORT"))
            d.setdefault("dbname", os.getenv("PG_DATABASE"))
            d.setdefault("user", os.getenv("PG_USERNAME"))
            if "password" not in d:
                pwd = os.getenv("PG_PASSWORD")
                if pwd:
                    d["password"] = pwd
        d.setdefault(
            "authmode",
            (
                AuthMode.AZURE_FEDERATED_IDENTITY
                if os.environ.get("USE_AZURE_FEDERATED_IDENTITY", "false").lower().strip() == "true"
                else (
                    AuthMode.AZURE_IDENTITY
                    if os.environ.get("USE_AZURE_IDENTITY", "false").lower().strip() == "true"
                    else AuthMode.PASSWORD
                )
            ),
        )
        d.setdefault(
            "sslmode",
            (
                SSLMode.REQUIRE
                if (
                    os.environ.get("USE_AZURE_FEDERATED_IDENTITY", "false").lower().strip()
                    == "true"
                    or os.environ.get("USE_AZURE_IDENTITY", "false").lower().strip() == "true"
                )
                else SSLMode.PREFER
            ),
        )
        # Optional Azure SQL password from env if not provided
        if driver == DBDriver.AZURE_SQL and "password" not in d:
            pwd = os.getenv("AZURE_SQL_PASSWORD")
            if pwd:
                d["password"] = pwd

        return d

    @model_validator(mode="after")
    def validate_requireds(self) -> DBConfig:
        missing = []
        if not self.host:
            missing.append("host")
        if self.driver == DBDriver.DATABRICKS:
            if not self.http_path:
                missing.append("http_path")
            if not self.azure_tenant_id:
                missing.append("azure_tenant_id")
            if not self.azure_client_id:
                missing.append("azure_client_id")
            if not self.azure_client_secret:
                missing.append("azure_client_secret")
        else:
            if not self.dbname:
                missing.append("dbname")
            if not self.user:
                missing.append("user")
        if missing:
            raise ValueError(f"Missing required fields for {self.driver}: {', '.join(missing)}")

        if (
            self.driver != DBDriver.DATABRICKS
            and self.authmode == AuthMode.PASSWORD
            and not self.password
        ):
            raise ValueError("Password required when auth mode is set to password!")
        if (
            self.driver != DBDriver.DATABRICKS
            and self.authmode in {AuthMode.AZURE_IDENTITY, AuthMode.AZURE_FEDERATED_IDENTITY}
            and not self.token_url
        ):
            raise ValueError(
                "Token URL required when auth mode is set to azure identity/federated identity!"
            )
        if self.driver == DBDriver.POSTGRES:
            if self.sslmode is None:
                self.sslmode = SSLMode.PREFER
            if self.authmode in {AuthMode.AZURE_IDENTITY, AuthMode.AZURE_FEDERATED_IDENTITY}:
                self.sslmode = SSLMode.REQUIRE

        if self.driver == DBDriver.AZURE_SQL:
            # Set defaults if not provided
            if self.encrypt is None:
                self.encrypt = True  # Azure SQL always requires encryption
            if self.trust_server_certificate is None:
                self.trust_server_certificate = True
            if self.odbc_driver is None:
                self.odbc_driver = "ODBC Driver 18 for SQL Server"

            if self.authmode in {AuthMode.AZURE_IDENTITY, AuthMode.AZURE_FEDERATED_IDENTITY}:
                self.token_url = "https://database.windows.net/.default"

        return self

    def get_sqlalchemy_postgres_url(self, include_credentials: bool = True) -> URL:
        """
        Build a SQLAlchemy URL for Postgres usable by both sync and async engines.

        Args:
            include_credentials: If True include username/password in the URL. For
                patterns that supply connections via a pool `creator`/`async_creator`
                (the repo's psycopg pool pattern) prefer False to avoid embedding
                secrets in the engine metadata.

        Returns:
            sqlalchemy.engine.URL: the constructed URL object.
        """
        username = self.user if include_credentials else None
        password = None
        if include_credentials and getattr(self, "password", None) is not None:
            try:
                password = self.password.get_secret_value()
            except Exception:
                password = str(self.password)

        return URL.create(
            "postgresql+psycopg",
            username=username,
            password=password,
            host=self.host,
            port=int(self.port) if self.port is not None else None,
            database=self.dbname,
        )
