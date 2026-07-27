import asyncio
import inspect
from datetime import UTC, datetime, timedelta

import aiohttp
import pandas as pd
import requests
from azure.identity import ClientSecretCredential
from opentelemetry import trace
from opentelemetry.trace import SpanKind, Status, StatusCode

from connecthub.logger import get_logger

logger = get_logger()
tracer = trace.get_tracer(__name__)


class GraphQLConnector:
    def __init__(
        self,
        graphql_endpoint: str,
        tenant_id: str,
        client_id: str,
        client_secret: str,
        scope: str,
    ):
        self.graphql_endpoint = graphql_endpoint
        self.tenant_id = tenant_id
        self.client_id = client_id
        self.client_secret = client_secret
        self.scope = scope
        self._access_token = None
        self._token_expiration = None

    def get_access_token(self) -> str:
        with tracer.start_as_current_span("get_access_token", kind=SpanKind.CLIENT) as span:
            if self._access_token and self._token_expiration:
                logger.debug("Using cached access token.")
                return self._access_token

            try:
                logger.info("Fetching a new access token from EOT endpoint...")
                credential = ClientSecretCredential(
                    self.tenant_id, self.client_id, self.client_secret
                )
                token_response = credential.get_token(self.scope)
                self._access_token = token_response.token
                self._token_expiration = datetime.now(UTC) + timedelta(
                    seconds=token_response.expires_on - datetime.now(UTC).timestamp()
                )
                span.set_attribute("token.retrieved", True)
                logger.info("New access token retrieved successfully")
                return self._access_token
            except Exception as e:
                span.record_exception(e)
                span.set_status(Status(StatusCode.ERROR, str(e)))
                logger.error(f"Failed to get access token: {e}")
                return None

    # ---------- Shared helpers ----------
    def _validate_inputs(self, endpoint: str, query: str, token: str):
        if not isinstance(endpoint, str) or not endpoint.strip():
            raise ValueError("Invalid `graphql_endpoint`")
        if not isinstance(query, str):
            raise ValueError("Query must be a string")
        if not isinstance(token, str) or not token.strip():
            raise ValueError("Invalid `access_token`")

    def _build_headers(self, access_token: str) -> dict:
        return {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }

    def _parse_graphql_response(self, data: dict, status: int) -> tuple[pd.DataFrame, int]:
        if "data" not in data or not data["data"]:
            logger.warning("GraphQL API returned an empty response.")
            return pd.DataFrame(), status
        key = list(data["data"].keys())[0]
        return pd.DataFrame(data["data"][key]), status

    # ---------- Unified retry helper ----------
    @staticmethod
    def retry(func, *args, max_retries=3, backoff_seconds=1, **kwargs):
        async def _retry_loop(is_async):
            for attempt in range(max_retries):
                try:
                    if is_async:
                        return await func(*args, **kwargs)
                    else:
                        return func(*args, **kwargs)
                except Exception as e:
                    mode = "Async" if is_async else "Sync"
                    logger.warning(f"{mode} attempt {attempt + 1} failed: {e}")
                    if attempt < max_retries - 1:
                        delay = backoff_seconds * (2**attempt)
                        logger.debug(f"{mode} retrying in {delay} seconds...")
                        await asyncio.sleep(delay)
                    else:
                        logger.error(f"Max retries reached ({mode.lower()}). Failing permanently.")
                        return pd.DataFrame(), 0

        is_async = inspect.iscoroutinefunction(func)
        return _retry_loop(is_async)

    # ---------- Async fetch ----------
    async def fetch_graphql_data(
        self, graphql_endpoint: str, query: str, access_token: str
    ) -> tuple[pd.DataFrame, int]:
        try:
            self._validate_inputs(graphql_endpoint, query, access_token)
            headers = self._build_headers(access_token)

            async with aiohttp.ClientSession() as session:
                async with session.post(
                    graphql_endpoint, json={"query": query}, headers=headers
                ) as response:
                    status = response.status
                    logger.debug(f"GraphQL API Response Status: {status}")

                    if status != 200:
                        error_msg = await response.text()
                        logger.error(
                            f"GraphQL API request failed! Status: {status}, Error: {error_msg}"
                        )
                        raise aiohttp.ClientResponseError(
                            request_info=response.request_info,
                            history=response.history,
                            status=response.status,
                            message=error_msg,
                            headers=response.headers,
                        )

                    data = await response.json()
                    return self._parse_graphql_response(data, status)

        except Exception as e:
            logger.exception(f"Error in async fetch_graphql_data: {e}")
            raise

    # ---------- Sync fetch ----------
    def fetch_graphql_data_sync(
        self, graphql_endpoint: str, query: str, access_token: str
    ) -> tuple[pd.DataFrame, int]:
        try:
            self._validate_inputs(graphql_endpoint, query, access_token)
            headers = self._build_headers(access_token)

            response = requests.post(graphql_endpoint, json={"query": query}, headers=headers)
            status = response.status_code
            logger.debug(f"GraphQL API Response Status (sync): {status}")

            if status != 200:
                logger.error(
                    f"GraphQL API request failed (sync)! Status: {status}, Error: {response.text}"
                )
                response.raise_for_status()

            data = response.json()
            return self._parse_graphql_response(data, status)

        except Exception as e:
            logger.exception(f"Error in sync fetch_graphql_data: {e}")
            raise

    # ---------- Public: Async fetch with retry ----------
    async def fetch_data(
        self, query: str, max_retries: int = 3, backoff_seconds: int = 1
    ) -> tuple[pd.DataFrame, int]:
        access_token = self.get_access_token()
        if not access_token:
            return None, None

        return await self.retry(
            self.fetch_graphql_data,
            self.graphql_endpoint,
            query,
            access_token,
            max_retries=max_retries,
            backoff_seconds=backoff_seconds,
        )

    # ---------- Public: Sync fetch with retry ----------
    def fetch_data_sync(
        self, query: str, max_retries: int = 3, backoff_seconds: int = 1
    ) -> tuple[pd.DataFrame, int]:
        access_token = self.get_access_token()
        if not access_token:
            return None, None

        return self.retry(
            self.fetch_graphql_data_sync,
            self.graphql_endpoint,
            query,
            access_token,
            max_retries=max_retries,
            backoff_seconds=backoff_seconds,
        )
