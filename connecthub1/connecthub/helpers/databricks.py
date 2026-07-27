import os

from azure.identity import ClientSecretCredential

from connecthub.helpers.custom_token_cache import CustomTokenCache
from connecthub.helpers.dbconfig import DBConfig


def get_databricks_token_scope() -> str:
    try:
        return os.environ["DATABRICKS_TOKEN_SCOPE"]
    except KeyError as e:
        raise RuntimeError("Environment variable 'DATABRICKS_TOKEN_SCOPE' is not set.") from e


def create_databricks_token_cache(cfg: DBConfig) -> CustomTokenCache:
    if not cfg.azure_tenant_id or not cfg.azure_client_id or not cfg.azure_client_secret:
        raise ValueError("Databricks Azure service principal configuration is incomplete.")

    credential = ClientSecretCredential(
        tenant_id=cfg.azure_tenant_id,
        client_id=cfg.azure_client_id,
        client_secret=cfg.azure_client_secret.get_secret_value(),
    )

    return CustomTokenCache(
        credential=credential,
        scope=get_databricks_token_scope(),
    )


def build_sqlalchemy_databricks_url(cfg: DBConfig, access_token: str):
    from sqlalchemy.engine import URL

    query = {"http_path": cfg.http_path}
    if cfg.catalog:
        query["catalog"] = cfg.catalog
    if cfg.db_schema:
        query["schema"] = cfg.db_schema

    return URL.create(
        "databricks",
        username="token",
        password=access_token,
        host=cfg.host,
        query=query,
    )
