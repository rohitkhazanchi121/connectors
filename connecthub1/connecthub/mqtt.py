import abc
import asyncio
import os
import random
import ssl
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial

import paho.mqtt.client as mqtt
import requests
from azure.core.exceptions import ClientAuthenticationError
from azure.identity import DefaultAzureCredential

from connecthub.helpers.custom_token_cache import CustomTokenCache
from connecthub.logger import get_logger
from connecthub.warnings_utils import deprecated

__all__ = [
    "BrokerSettings",
    "SSLSettings",
    "ClientSettings",
    "JWTSettings",
    "WorkloadIDSettings",
    "MQTTClient",
]

logger = get_logger()

_MAX_CLIENT_ID_BYTES = 23
_RAND_CLIENT_STR_LEN = 6
_REFRESH_INTERVAL = 30


@dataclass
class ABCAuthSettings:
    @abc.abstractmethod
    def is_auth_used(self) -> bool:
        """Return True if this method of authentication should be used."""
        raise NotImplementedError


@dataclass
class ABCTokenAuthSettings(ABCAuthSettings):
    @abc.abstractmethod
    def get_token(self) -> str:
        """Get the token used for authentication."""
        raise NotImplementedError


@dataclass
class BrokerSettings:
    """Settings used to connect to the MQTT broker."""

    hostname: str = field(default_factory=partial(os.environ.get, "HIVE_MQ_ENDPOINT", "localhost"))
    port: int = field(default_factory=partial(os.environ.get, "MQTT_PORT", 8883))
    keepalive: int = field(default_factory=partial(os.environ.get, "MQTT_KEEPALIVE", 60))
    publish_retries: int = field(default_factory=partial(os.environ.get, "MQTT_PUBLISH_RETRIES", 5))

    def __post_init__(self):
        self.port = int(self.port)
        self.keepalive = int(self.keepalive)
        self.publish_retries = int(self.publish_retries)


@dataclass
class SSLSettings:
    """Settings used to locate cert paths and additional details when setting up TLS connection."""

    # used to verify the server's certificate
    ca_cert_path: str | None = field(default_factory=partial(os.environ.get, "MQTT_CA_CRT_PATH"))
    # client and keyfile used for client certificate authentication
    client_cert_path: str | None = field(
        default_factory=partial(os.environ.get, "MQTT_CLIENT_CRT_PATH")
    )
    client_key_path: str | None = field(
        default_factory=partial(os.environ.get, "MQTT_CLIENT_KEY_PATH")
    )
    client_key_password: str | None = field(
        default_factory=partial(os.environ.get, "MQTT_CLIENT_KEY_PASSWORD")
    )
    # default is to require the server to send a cert. Change to 0 (CERT_NONE) for debugging.
    verify_mode: ssl.VerifyMode | str = field(
        default_factory=partial(os.environ.get, "SSL_VERIFY_MODE", 2)
    )

    def __post_init__(self):
        try:
            verify_mode = int(self.verify_mode)
        except (ValueError, TypeError):
            logger.exception(
                f"Invalid verify mode set as environment variable: {self.verify_mode}. Using default of CERT_REQUIRED."
            )
            verify_mode = ssl.VerifyMode.CERT_REQUIRED
        self.verify_mode = ssl.VerifyMode(verify_mode)


@dataclass
class ClientSettings(ABCAuthSettings):
    """Settings used for the connection to the MQTT broker."""

    username: str | None = field(default_factory=partial(os.environ.get, "MQTT_USERNAME"))
    password: str | None = field(default_factory=partial(os.environ.get, "MQTT_PASSWORD"))

    def is_auth_used(self) -> bool:
        return all(
            [
                self.username is not None,
                self.password is not None,
            ]
        )


@deprecated("Switch over to using workload ID auth token flow.")
@dataclass
class JWTSettings(ABCTokenAuthSettings):
    """Settings used to grab a JWT access token for password authentication.

    Microsoft documentation:
        https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-client-creds-grant-flow
    """

    tenant_id: str | None = field(default_factory=partial(os.environ.get, "TDP_TENANT_ID"))
    client_id: str = field(default_factory=partial(os.environ.get, "TDP_CLIENT_ID"))
    client_secret: str = field(default_factory=partial(os.environ.get, "TDP_CLIENT_SECRET"))
    scope: str = field(default_factory=partial(os.environ.get, "HIVE_AAD_SCOPE"))
    grant_type: str = field(default_factory=partial(os.environ.get, "HIVE_AAD_GRANT_TYPE"))

    def get_token_url(self):
        """Return URL to get an access token using a shared secret."""
        return f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/v2.0/token"

    def get_token_request_payload(self):
        """Return payload required for getting an access token."""
        return {
            "grant_type": self.grant_type,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "scope": self.scope,
        }

    def is_auth_used(self) -> bool:
        return all(
            [
                self.tenant_id is not None,
                self.client_id is not None,
                self.client_secret is not None,
                self.scope is not None,
                self.grant_type is not None,
            ]
        )

    def get_token(self) -> str:
        """Attempt to get an access token to be used for the password."""
        try:
            token_url = self.get_token_url()
            token_payload = self.get_token_request_payload()
            response = requests.post(token_url, data=token_payload)
            response.raise_for_status()
            token = response.json().get("access_token")
            if not token:
                raise RuntimeError("No valid access token found.")
            return token
        except Exception as e:
            logger.exception(f"Unable to get a JWT access token: {e}")
            raise


@deprecated("Switch over to using custom token cache class.")
@dataclass
class WorkloadIDSettings(ABCTokenAuthSettings):
    """Settings used to grab a token for password authentication.

    Workload ID documentation:
        https://azure.github.io/azure-workload-identity/docs/quick-start.html#7-deploy-workload
    """

    authority_host: str | None = field(
        default_factory=partial(os.environ.get, "AZURE_AUTHORITY_HOST")
    )
    client_id: str | None = field(default_factory=partial(os.environ.get, "AZURE_CLIENT_ID"))
    tenant_id: str | None = field(default_factory=partial(os.environ.get, "AZURE_TENANT_ID"))
    federated_token_file: str | None = field(
        default_factory=partial(os.environ.get, "AZURE_FEDERATED_TOKEN_FILE")
    )
    scope: str = field(default_factory=partial(os.environ.get, "HIVE_AAD_SCOPE"))

    def is_auth_used(self) -> bool:
        return all(
            [
                self.authority_host is not None,
                self.client_id is not None,
                self.tenant_id is not None,
                self.federated_token_file is not None,
                self.scope is not None,
            ]
        )

    def get_token(self) -> str:
        credential = DefaultAzureCredential()
        try:
            _access_token = credential.get_token(self.scope)  # raises ClientAuthenticationError
            return _access_token.token
        except ClientAuthenticationError:
            logger.exception("Failed to get auth token.")
            raise


@dataclass
class LWTSettings:
    """Settings used to configure last will and testament for MQTT client."""

    message: str | None = field(default_factory=partial(os.environ.get, "MQTT_LWT_MESSAGE"))
    qos: int = field(default_factory=partial(os.environ.get, "MQTT_LWT_QOS", 1))
    topic: str = field(default_factory=partial(os.environ.get, "MQTT_LWT_TOPIC", "health/lwt"))

    def __post_init__(self):
        self.qos = int(self.qos)


class MQTTClient:
    """
    A wrapper around paho.mqtt.client.Client to connect to an MQTT server.

    Note:

    Example publish usage in fastapi:
        from typing import AsyncIterator, TypedDict
        from contextlib import asynccontextmanager
        from fastapi import FastAPI, Request
        from connecthub.mqtt import MQTTClient

        class State(TypedDict):
            mqtt_client: MQTTClient

        @asynccontextmanager
        async def lifespan(app: FastAPI) -> AsyncIterator[State]:
            mqtt_client = MQTTClient()
            await mqtt_client.connect_and_loop_start()
            yield {"mqtt_client": mqtt_client}
            mqtt_client.disconnect()

        app = FastAPI(lifespan=lifespan)

        @app.post("/publish/")
        async def publish(topic: str, message: str, request: Request):
            client = request.state.mqtt_client
            is_success = await client.publish(topic, message, 0)
            return {"success": is_success"}

    Example publish usage as a standalone:
        import asyncio
        from connecthub.mqtt import MQTTClient

        client = MQTTClient()
        asyncio.run(client.connect_and_loop_start())
        await client.publish("topic", "message", 0)
        client.disconnect()


    Example subscribe usage:
        import asyncio
        from connecthub.mqtt import MQTTClient

        client = MQTTClient()
        asyncio.run(client.connect())

        def on_connect(client, userdata, flags, reason_code, properties):
            # subscribe on on_connect so that reconnect will re-subscribe
            client.subscribe("topic", 0)

        def on_message(client, userdata, msg):
            print(f"{msg.topic}: {msg.payload}")

        def on_second_topic_message(client, userdata, msg):
            print(f"{msg.topic}: {msg.payload} from other topic callback")

        client.on_connect = on_connect
        client.on_message = on_message
        client.register_additional_message_callback("second_topic", on_second_topic_message)
        client.loop_forever()
    """

    def __init__(
        self,
        broker_settings: BrokerSettings = None,
        ssl_settings: SSLSettings = None,
        client_settings: ClientSettings = None,
        workload_id_settings: WorkloadIDSettings | CustomTokenCache = None,
        jwt_settings: JWTSettings = None,
        lwt_settings: LWTSettings = None,
    ):
        """Wrap around the paho-mqtt Client to connect to an MQTT server.

        Handles common setup to authenticate and communicate via TLS.

        Note: jwt_settings is marked as deprecated and will be removed. Switch over
            to using workload ID auth token flow instead.

        Args:
            broker_settings: Settings for connecting to the broker.
            ssl_settings: Settings for setting up TLS.
            client_settings: Settings for basic username and password authentication.
            workload_id_settings: Settings for workload ID password authentication.
            jwt_settings: Settings for JWT password authentication.
            lwt_settings: Settings for LWT for the MQTT client.
        """
        self._active_auth_settings = None  # <— store whichever auth settings is used

        self._refresh_timer_handle = None
        self._last_token = None
        self._refresher_stopped = True

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.client.enable_logger(logger)

        # connection settings
        self.broker_settings = broker_settings or BrokerSettings()
        self.ssl_settings = ssl_settings or SSLSettings()

        # auth settings
        self.client_settings = client_settings or ClientSettings()
        self.workload_id_settings = workload_id_settings or CustomTokenCache()
        self.jwt_settings = jwt_settings or JWTSettings()

        self.lwt_settings = lwt_settings or LWTSettings()
        if self.lwt_settings.message:
            self.client.will_set(
                topic=self.lwt_settings.topic,
                payload=self.lwt_settings.message,
                qos=self.lwt_settings.qos,
            )

        self._authenticate()
        self._setup_tls()

    @property
    def paho_client(self):
        """Property to access the inner paho client.

        Use cases would be to set up callbacks.
        """
        return self.client

    @property
    def on_connect(self):
        """Paho client's on_connect callback."""
        return self.client.on_connect

    @on_connect.setter
    def on_connect(self, callback):
        """Setter for paho client's on_connect callback."""
        self.client.on_connect = callback

    @property
    def on_message(self):
        """Paho client's on_message callback."""
        return self.client.on_message

    @on_message.setter
    def on_message(self, callback):
        """Setter for paho client's on_message callback."""
        self.client.on_message = callback

    def authenticate(self):
        """Public method to authenticate.

        This can be used to re-authenticate when the token expires, or it can
        be used to re-authenticate periodically.
        """
        self._authenticate()

    async def reconnect(self):
        """This will attempt to reconnect the client.

        Under the hood, this will, in order:
            1. disconnect
            2. loop_stop
            3. connect
            4. loop_start

        Since this is using loop start and stop, it meant to be used when client
        is used as a publisher.
        """
        self.disconnect()
        await self.connect_and_loop_start()

    def _authenticate(self):
        """Attempts different modes of authentication.

        Methods of authentication is attempted in order of most preferred:
            1. Simple username and password
            2. Workload ID token
            3. JWT access token
        """
        if self.client_settings.is_auth_used():
            logger.info("Authenticating using access credentials.")
            self._active_auth_settings = self.client_settings
            self.client.username_pw_set(
                username=self.client_settings.username,
                password=self.client_settings.password,
            )
        elif self.workload_id_settings.is_auth_used():
            logger.info("Authenticating using workload ID.")
            self._active_auth_settings = self.workload_id_settings
            token = self.workload_id_settings.get_token()
            self.client.username_pw_set(username="unused", password=token)
        elif self.jwt_settings.is_auth_used():
            logger.info("Authenticating using JWT access token password.")
            self._active_auth_settings = self.jwt_settings
            token = self.jwt_settings.get_token()
            self.client.username_pw_set(username="unused", password=token)
        else:
            raise RuntimeError("No valid authentication found.")

    def _setup_tls(self):
        """Setup TLS and client certificate auth if provided."""
        if self.ssl_settings.ca_cert_path:
            self.client.tls_set(
                ca_certs=self.ssl_settings.ca_cert_path,  # verify server cert
                cert_reqs=self.ssl_settings.verify_mode,  # require cert from server
                tls_version=ssl.PROTOCOL_TLSv1_2,
                # client certificate auth below
                certfile=self.ssl_settings.client_cert_path,
                keyfile=self.ssl_settings.client_key_path,
                keyfile_password=self.ssl_settings.client_key_password,
            )
        else:
            logger.warning("No CA certificate provided, not using TLS.")

    def _auth_supports_refresh(self, auth) -> bool:
        if isinstance(auth, ABCTokenAuthSettings):
            return True
        if hasattr(auth, "get_token") and callable(auth.get_token):
            return True
        return False

    def _schedule_refresh(self):
        """Schedule exactly one refresh tick using the event loop timer."""

        auth = self._active_auth_settings

        # should never reach here but being defensive
        if not self._auth_supports_refresh(auth):
            return

        if self._refresher_stopped:
            return

        # Cancel previous timer being defensive
        if self._refresh_timer_handle:
            try:
                self._refresh_timer_handle.cancel()
            except Exception:
                pass
            self._refresh_timer_handle = None

        loop = asyncio.get_running_loop()

        next_call_seconds = _REFRESH_INTERVAL

        if isinstance(auth, CustomTokenCache) and auth._expires_on:
            # if using CustomTokenCache check 3 min before expiry, token refreshes 5 min before expiry
            now = datetime.now(UTC)
            time_to_expiry = (auth._expires_on - now).total_seconds()
            next_call_seconds = time_to_expiry - 180

        next_call_seconds = max(1, next_call_seconds)
        next_call_seconds = min(next_call_seconds, 3600)

        def _arm():
            asyncio.create_task(self._refresh_once_and_reschedule())

        self._refresh_timer_handle = loop.call_later(next_call_seconds, _arm)

    async def _refresh_once_and_reschedule(self):
        """One-shot refresh: check token and re-arm the timer."""
        try:
            new_token = self._active_auth_settings.get_token()

            if new_token != self._last_token:
                logger.debug("Token rotated — reauthenticating MQTT client.")
                self.client.username_pw_set(username="unused", password=new_token)
                await self.reconnect()
                self._last_token = new_token
        except Exception:
            logger.exception("Token refresh tick failed; will re-arm anyway.")
        finally:
            # Re-arm the next tick (unless we are stopping)
            self._schedule_refresh()

    async def connect(self) -> bool:
        """Call to start connection to broker and retry if failing to connect.

        Returns:
            bool: True if initial connect succeeded. False if retry attempts failed.
        """

        def sync_connect():  # noqa
            res = self.client.connect(
                host=self.broker_settings.hostname,
                port=self.broker_settings.port,
                keepalive=self.broker_settings.keepalive,
            )
            if res != mqtt.MQTTErrorCode.MQTT_ERR_SUCCESS:
                raise RuntimeError("Failed to connect to broker.")

        return await self.retry_sync_func(sync_connect)

    async def connect_and_loop_start(self):
        """Connect and runs a thread to process network traffic.

        Primarily used when using the client as a publisher. Need to call disconnect()
        when done.
        """
        is_success = await self.connect()
        if not is_success:
            raise RuntimeError(f"Failed to connect after {self.broker_settings.publish_retries}.")
        self.client.loop_start()

        auth = self._active_auth_settings
        if self._auth_supports_refresh(auth):
            try:
                self._last_token = auth.get_token()
            except Exception:
                logger.exception("Initial token fetch failed; will retry on first tick.")
                self._last_token = None

            self._refresher_stopped = False
            self._schedule_refresh()

    def disconnect(self):
        """Call to stop connection to broker."""
        self._refresher_stopped = True
        if self._refresh_timer_handle:
            try:
                self._refresh_timer_handle.cancel()
            except Exception:
                pass
            self._refresh_timer_handle = None

        self.client.disconnect()
        self.client.loop_stop()

    def loop_forever(self, timeout: float = 1.0, retry_first_connection: bool = False):
        """Runs a blocking network loop that will handle data transfer between client and server.

        Primarily used when using the client as a subscriber.
        """
        self.client.loop_forever(timeout, retry_first_connection)

    async def publish(
        self,
        topic: str,
        payload: mqtt.PayloadType = None,
        qos: int = 0,
        wait_publish_timeout: float | None = None,
    ) -> bool:
        """Send a message to the broker and attempt to retry a couple of times.

        Returns:
            bool: True if publish to broker was successful.
        """

        def sync_publish():  # noqa
            msg_info = self.client.publish(topic, payload, qos)
            msg_info.wait_for_publish(wait_publish_timeout)
            if msg_info.rc != mqtt.MQTT_ERR_SUCCESS:
                raise RuntimeError("Failed to send message to broker.")

        return await self.retry_sync_func(sync_publish)

    def register_additional_message_callback(self, topic: str, callback: mqtt.CallbackOnMessage):
        """Adds additional on_message callback to a topic.

        These are called first before the original on_message callback.
        If a topic is registered through here and through the subscribe() method, the
        callback that was added through here will be used over the on_message callback.

        The additional topic must be within the hierarchy of the initial topic.
        For example:
            client.paho_client.subscribe("topic/#")
            client.on_message = callback
            client.register_additional_message_callback("topic/specific", additional_callback)

            This will call callback when any events go to "topic/#" (e.g. "topic/test"), except
            when the topic is "topic/specific", which will call additional_callback instead.

        Another example:
            client.paho_client.subscribe("topic/#")
            client.on_message = callback
            client.register_additional_message_callback("unrelated/specific", additional_callback)

            additional_callback will not be called because it is not under the topic "topic/#".

        Args:
            topic: Topic to subscribe to.
            callback: Callback for topic subscribed.
        """
        self.client.message_callback_add(topic, callback)

    async def retry_sync_func(self, sync_func):
        """Attempt to run a synchronous function with async retries.

        Args:
            sync_func: Function that is called synchronously.

        Returns:
            bool: True if successful retry attempt, False otherwise.
        """
        is_success = False
        for attempt in range(self.broker_settings.publish_retries):
            try:
                await asyncio.to_thread(sync_func)
                is_success = True
                break
            except ValueError:  # thrown from validation errors, shouldn't be retried
                raise
            except Exception:  # noqa
                cooldown_seconds = (2**attempt) + random.randint(5, 10)
                func_name = getattr(sync_func, "__qualname__", "function")
                logger.exception(
                    f"Retry attempt {attempt + 1}/{self.broker_settings.publish_retries} to {func_name} with a cooldown of {cooldown_seconds}",
                )
                await asyncio.sleep(cooldown_seconds)
        return is_success
