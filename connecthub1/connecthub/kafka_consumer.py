import inspect
import json
from collections.abc import Callable
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from confluent_kafka import Consumer, KafkaError, KafkaException, Message, TopicPartition
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from connecthub.logger import get_logger, tracer

logger = get_logger()

if TYPE_CHECKING:
    from confluent_kafka.schema_registry import SchemaRegistryClient

    from connecthub.helpers.custom_token_cache import CustomTokenCache


async def _await_if_needed(result: Any) -> Any:
    """This function awaits only when result is awaitable."""
    if inspect.isawaitable(result):
        return await result
    return result


class KafkaConnectionType(StrEnum):
    SAS = "SAS"
    OAUTH = "OAUTH"


class KafkaConsumerConfig(BaseSettings):
    """
    Required:   KAFKA_GROUP_ID
    SAS mode:   EVENT_HUB_CONNECTION_STRING
    SP mode:    KAFKA_BOOTSTRAP_SERVERS
    Optional:   KAFKA_CONNECTION_TYPE (default OAUTH),
                KAFKA_CLIENT_ID, KAFKA_AUTO_OFFSET_RESET (default latest),
                SCHEMA_REGISTRY_URL
    """

    group_id: str = Field(validation_alias="KAFKA_GROUP_ID")
    connection_type: KafkaConnectionType = Field(
        default=KafkaConnectionType.OAUTH, validation_alias="KAFKA_CONNECTION_TYPE"
    )
    connection_string: SecretStr | None = Field(
        default=None, validation_alias="EVENT_HUB_CONNECTION_STRING"
    )
    bootstrap_servers: str | None = Field(default=None, validation_alias="KAFKA_BOOTSTRAP_SERVERS")
    client_id: str | None = Field(default=None, validation_alias="KAFKA_CLIENT_ID")
    auto_offset_reset: str = Field(default="latest", validation_alias="KAFKA_AUTO_OFFSET_RESET")
    schema_registry_url: str | None = Field(default=None, validation_alias="SCHEMA_REGISTRY_URL")

    model_config = SettingsConfigDict(env_ignore_empty=True, populate_by_name=True)

    @field_validator("connection_type", mode="before")
    @classmethod
    def _uppercase_connection_type(cls, v: Any) -> Any:
        """Accept 'sp' or 'sas' in addition to the canonical uppercase form."""
        return v.upper() if isinstance(v, str) else v

    @model_validator(mode="after")
    def _validate_auth_fields(self) -> "KafkaConsumerConfig":
        """Validate that auth-mode-specific fields are present."""
        if self.connection_type == KafkaConnectionType.SAS and not self.connection_string:
            raise ValueError(
                "connection_string is required for SAS mode. "
                "Pass it directly or set EVENT_HUB_CONNECTION_STRING."
            )
        if self.connection_type == KafkaConnectionType.OAUTH and not self.bootstrap_servers:
            raise ValueError(
                "bootstrap_servers is required for OAUTH mode. "
                "Pass it directly or set KAFKA_BOOTSTRAP_SERVERS."
            )
        return self


class SchemaValidationMixin:
    """Optional JSON Schema validation via Confluent Schema Registry.

    Set schema_registry_url to enable. When set, every message returned by
    poll() is validated before being handed back. Schemas are cached so the
    registry is only hit once per unique schema ID.
    """

    def __init__(self, *, schema_registry_url: str | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._schema_registry_url: str | None = schema_registry_url
        self._schema_registry_client: SchemaRegistryClient | None = None
        self._schema_cache: dict[str, dict] = {}

    def _get_schema_registry_client(self) -> "SchemaRegistryClient":
        """Return the schema registry client, creating it on first call."""
        # Lazy import so the schema-registry dependency stays optional.
        from confluent_kafka.schema_registry import SchemaRegistryClient

        if self._schema_registry_client is None:
            self._schema_registry_client = SchemaRegistryClient({"url": self._schema_registry_url})
        return self._schema_registry_client

    def _validate_message(self, msg: Message) -> None:
        """Validate message payload against its schema from the registry."""
        try:
            import jsonschema
        except ModuleNotFoundError as exc:
            raise ModuleNotFoundError(
                "Schema validation requires 'jsonschema'. Install it or disable "
                "schema_registry_url for this consumer."
            ) from exc

        try:
            payload = json.loads(msg.value())
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError(
                f"Message on topic={msg.topic()} partition={msg.partition()} "
                f"offset={msg.offset()} is not valid JSON: {exc}"
            ) from exc

        raw_schema_id = payload.get("$id") or payload.get("$schema")
        if raw_schema_id is None:
            raise ValueError(
                f"Message on topic={msg.topic()} partition={msg.partition()} "
                f"offset={msg.offset()} must contain a '$id' or '$schema' field "
                f"(integer registry ID or string subject name) for schema lookup."
            )

        # Use one cache key format for int and string schema IDs.
        cache_key = str(raw_schema_id)

        if cache_key not in self._schema_cache:
            client = self._get_schema_registry_client()

            # Numeric value means schema-id lookup; string means subject-name lookup.
            try:
                int_id = int(raw_schema_id)
                registered = client.get_schema(int_id)
                schema_str = registered.schema_str
            except (TypeError, ValueError):
                registered = client.get_latest_version(str(raw_schema_id))
                schema_str = registered.schema.schema_str

            schema_dict = json.loads(schema_str)
            validator_cls = jsonschema.validators.validator_for(schema_dict)
            validator_cls.check_schema(schema_dict)
            self._schema_cache[cache_key] = schema_dict
            logger.debug(f"Schema cached from registry schema={cache_key}")

        schema = self._schema_cache[cache_key]
        validator_cls = jsonschema.validators.validator_for(schema)
        validator_cls(schema).validate(payload)
        logger.debug(
            f"Message validated topic={msg.topic()} partition={msg.partition()} "
            f"offset={msg.offset()} schema={cache_key}"
        )


class KafkaConsumer(SchemaValidationMixin):
    """Kafka consumer for the Azure Event Hub Kafka endpoint."""

    def __init__(
        self,
        topics: list[str],
        config: KafkaConsumerConfig | None = None,
        credential: Any = None,
        on_assign: Callable | None = None,
        on_revoke: Callable | None = None,
        extra_config: dict | None = None,
    ) -> None:
        if not topics:
            raise ValueError("topics must be a non-empty list.")

        self.topics = topics
        self.config = config or KafkaConsumerConfig()

        self.group_id: str = self.config.group_id
        self.connection_type: str = self.config.connection_type.value
        self.connection_string: str | None = (
            self.config.connection_string.get_secret_value()
            if self.config.connection_string
            else None
        )
        self.bootstrap_servers: str | None = self.config.bootstrap_servers
        self.client_id: str | None = self.config.client_id
        self.auto_offset_reset: str = self.config.auto_offset_reset
        self.extra_config: dict = extra_config or {}

        super().__init__(schema_registry_url=self.config.schema_registry_url)

        # Stored as-is so tests can inject a fake credential.
        # DefaultAzureCredential is created lazily in _oauth_callback.
        self._credential = credential
        self._tokencache: CustomTokenCache | None = None

        self._on_assign_user = on_assign
        self._on_revoke_user = on_revoke
        self._consumer: Consumer | None = None

    # Config

    @staticmethod
    def _parse_namespace(connection_string: str) -> str:
        """This function extracts Event Hub namespace from connection string."""
        for part in connection_string.split(";"):
            if part.startswith("Endpoint=sb://"):
                return part.removeprefix("Endpoint=sb://").rstrip("/")
        raise ValueError(
            "Could not parse namespace from connection string. "
            "Expected format: Endpoint=sb://<namespace>.servicebus.windows.net/;..."
        )

    def _build_config(self) -> dict:
        """Build the confluent-kafka config dict for this consumer."""
        base: dict = {
            "group.id": self.group_id,
            "enable.auto.commit": False,
            "auto.offset.reset": self.auto_offset_reset,
        }

        if self.client_id:
            base["client.id"] = self.client_id

        explicit_protocol = self.extra_config.get("security.protocol")
        if isinstance(explicit_protocol, str) and explicit_protocol.upper() == "PLAINTEXT":
            # Local/dev path (plaintext).
            base["bootstrap.servers"] = self.bootstrap_servers
            base.update(self.extra_config)
            return base

        if self.connection_type == "SAS":
            namespace = self._parse_namespace(self.connection_string)
            base.update(
                {
                    "bootstrap.servers": f"{namespace}:9093",
                    "security.protocol": "SASL_SSL",
                    "sasl.mechanism": "PLAIN",
                    "sasl.username": "$ConnectionString",
                    "sasl.password": self.connection_string,
                }
            )
        else:  # OAUTH
            base.update(
                {
                    "bootstrap.servers": self.bootstrap_servers,
                    "security.protocol": "SASL_SSL",
                    "sasl.mechanism": "OAUTHBEARER",
                    "oauth_cb": self._oauth_callback,
                }
            )

        # Keep caller overrides last so provided values are respected.
        base.update(self.extra_config)
        return base

    # OAuth callback (SP mode)

    def _oauth_callback(self, config: dict) -> tuple[str, float]:
        """Fetch an OAuth token from Azure AD for SASL/OAUTHBEARER authentication."""
        if self._tokencache is None:
            from connecthub.helpers.custom_token_cache import CustomTokenCache

            namespace = self.bootstrap_servers.split(":")[0]
            scope = f"https://{namespace}/.default"
            self._tokencache = CustomTokenCache(credential=self._credential, scope=scope)
            logger.debug(f"Created token cache for OAuth scope={scope} client_id={self.client_id}")
        return self._tokencache.get_token_with_expiry()

    # Rebalance handlers

    def _default_on_assign(self, consumer: Consumer, partitions: list[TopicPartition]) -> None:
        """This function logs assigned partitions and calls user assign callback."""
        for p in partitions:
            logger.info(
                f"Partition assigned topic={p.topic} partition={p.partition} "
                f"offset={p.offset} group={self.group_id} client_id={self.client_id}"
            )
        if self._on_assign_user:
            self._on_assign_user(consumer, partitions)

    def _default_on_revoke(self, consumer: Consumer, partitions: list[TopicPartition]) -> None:
        """This function logs revoked partitions, commits offsets and calls callback."""
        for p in partitions:
            logger.info(
                f"Partition revoked topic={p.topic} partition={p.partition} "
                f"group={self.group_id} client_id={self.client_id}"
            )
        try:
            consumer.commit(asynchronous=False)
            logger.debug(
                "In-flight offsets committed during revoke "
                f"(group={self.group_id} client_id={self.client_id})"
            )
        except KafkaException as exc:
            logger.warning(f"Exception in revoke offset commit: {exc}")

        if self._on_revoke_user:
            self._on_revoke_user(consumer, partitions)

    # Public API

    def create_consumer(self) -> Consumer:
        """This function creates and subscribes shared consumer or reuses existing."""
        if self._consumer is not None:
            logger.debug(
                f"Reusing Kafka consumer group={self.group_id} "
                f"topics={self.topics} client_id={self.client_id}"
            )
            return self._consumer

        config = self._build_config()
        logger.info(
            f"Creating Kafka consumer group={self.group_id} "
            f"topics={self.topics} mode={self.connection_type} client_id={self.client_id}"
        )
        consumer = Consumer(config)
        consumer.subscribe(
            self.topics,
            on_assign=self._default_on_assign,
            on_revoke=self._default_on_revoke,
        )
        logger.info(
            f"Subscription ready topics={self.topics} "
            f"group={self.group_id} client_id={self.client_id}"
        )
        self._consumer = consumer
        return self._consumer

    def poll(self, timeout: float = 1.0) -> Message | None:
        """This function polls one message and validates schema when enabled."""
        consumer = self.create_consumer()
        msg: Message | None = consumer.poll(timeout=timeout)

        if msg is None:
            logger.debug(
                f"Poll timeout no message group={self.group_id} client_id={self.client_id}"
            )
            return None

        error = msg.error()
        if error:
            if error.code() == KafkaError._PARTITION_EOF:
                logger.debug(
                    f"Partition EOF topic={msg.topic()} partition={msg.partition()} "
                    f"offset={msg.offset()} group={self.group_id} client_id={self.client_id}"
                )
                return None
            logger.error(
                f"Kafka error topic={msg.topic()} partition={msg.partition()} "
                f"code={error.code()} group={self.group_id} "
                f"client_id={self.client_id}: {error}"
            )
            raise KafkaException(error)

        logger.debug(
            f"Message received topic={msg.topic()} partition={msg.partition()} "
            f"offset={msg.offset()} group={self.group_id} client_id={self.client_id}"
        )

        if self._schema_registry_url:
            self._validate_message(msg)

        return msg

    @tracer.start_as_current_span("kafka_commit", record_exception=False)
    def commit(
        self,
        message: Message | None = None,
        asynchronous: bool = False,
    ) -> None:
        """This function commits provided message offset or current position."""
        consumer = self.create_consumer()
        try:
            if message is not None:
                consumer.commit(message=message, asynchronous=asynchronous)
                logger.info(
                    f"Offset committed topic={message.topic()} "
                    f"partition={message.partition()} offset={message.offset()} "
                    f"async={asynchronous} group={self.group_id} client_id={self.client_id}"
                )
            else:
                consumer.commit(asynchronous=asynchronous)
                logger.info(
                    f"Consumer position committed group={self.group_id} "
                    f"async={asynchronous} client_id={self.client_id}"
                )
        except KafkaException as exc:
            logger.error(
                f"Exception in commit group={self.group_id} async={asynchronous} "
                f"client_id={self.client_id}: {exc}"
            )
            raise

    def close(self) -> None:
        """Close the consumer without committing offsets."""
        if self._consumer is None:
            logger.debug(
                f"Close called with no active consumer group={self.group_id} "
                f"client_id={self.client_id}"
            )
            return

        try:
            self._consumer.close()
            self._consumer = None
            logger.info(f"Kafka consumer closed group={self.group_id} client_id={self.client_id}")
        except Exception as exc:
            logger.warning(f"Exception closing Kafka consumer: {exc}")
            self._consumer = None
            raise

    # Context manager

    def __enter__(self):
        self.create_consumer()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()


class AsyncKafkaConsumer(KafkaConsumer):
    """This class is async Kafka consumer wrapper for experimental AIOConsumer."""

    @staticmethod
    def _get_aio_consumer_class() -> Any:
        """This function imports async consumer class lazily."""
        try:
            from confluent_kafka.experimental.aio import AIOConsumer
        except ImportError as exc:
            raise ImportError(
                "AsyncKafkaConsumer requires confluent_kafka.experimental.aio.AIOConsumer. "
                "Use the sync KafkaConsumer for production-safe default behavior."
            ) from exc
        return AIOConsumer

    async def create_consumer(self) -> Any:
        """This function creates/subscribes shared async consumer or reuses existing."""
        if self._consumer is not None:
            logger.debug(
                f"Reusing async Kafka consumer group={self.group_id} "
                f"topics={self.topics} client_id={self.client_id}"
            )
            return self._consumer

        config = self._build_config()
        logger.info(
            f"Creating async Kafka consumer group={self.group_id} "
            f"topics={self.topics} mode={self.connection_type} client_id={self.client_id}"
        )
        aio_consumer_cls = self._get_aio_consumer_class()
        consumer = aio_consumer_cls(config)

        if hasattr(consumer, "start"):
            await _await_if_needed(consumer.start())

        await _await_if_needed(
            consumer.subscribe(
                self.topics,
                on_assign=self._default_on_assign,
                on_revoke=self._default_on_revoke,
            )
        )
        logger.info(
            f"Async subscription ready topics={self.topics} "
            f"group={self.group_id} client_id={self.client_id}"
        )
        self._consumer = consumer
        return self._consumer

    async def poll(self, timeout: float = 1.0) -> Message | None:  # noqa: ASYNC109
        """This function polls one message async and validates schema when enabled."""
        consumer = await self.create_consumer()
        msg: Message | None = await _await_if_needed(consumer.poll(timeout=timeout))

        if msg is None:
            logger.debug(
                f"Poll timeout no message group={self.group_id} client_id={self.client_id}"
            )
            return None

        error = msg.error()
        if error:
            if error.code() == KafkaError._PARTITION_EOF:
                logger.debug(
                    f"Partition EOF topic={msg.topic()} partition={msg.partition()} "
                    f"offset={msg.offset()} group={self.group_id} client_id={self.client_id}"
                )
                return None
            logger.error(
                f"Kafka error topic={msg.topic()} partition={msg.partition()} "
                f"code={error.code()} group={self.group_id} "
                f"client_id={self.client_id}: {error}"
            )
            raise KafkaException(error)

        logger.debug(
            f"Message received topic={msg.topic()} partition={msg.partition()} "
            f"offset={msg.offset()} group={self.group_id} client_id={self.client_id}"
        )

        if self._schema_registry_url:
            self._validate_message(msg)

        return msg

    @tracer.start_as_current_span("kafka_async_commit", record_exception=False)
    async def commit(
        self,
        message: Message | None = None,
        asynchronous: bool = False,
    ) -> None:
        """This function commits provided message offset or current async position."""
        consumer = await self.create_consumer()
        try:
            if message is not None:
                await _await_if_needed(consumer.commit(message=message, asynchronous=asynchronous))
                logger.info(
                    f"Offset committed topic={message.topic()} "
                    f"partition={message.partition()} offset={message.offset()} "
                    f"async={asynchronous} group={self.group_id} client_id={self.client_id}"
                )
            else:
                await _await_if_needed(consumer.commit(asynchronous=asynchronous))
                logger.info(
                    f"Consumer position committed group={self.group_id} "
                    f"async={asynchronous} client_id={self.client_id}"
                )
        except KafkaException as exc:
            logger.error(
                f"Exception in async commit group={self.group_id} async={asynchronous} "
                f"client_id={self.client_id}: {exc}"
            )
            raise

    async def close(self) -> None:
        """Close the async consumer without committing offsets."""
        if self._consumer is None:
            logger.debug(
                f"Close called with no active consumer group={self.group_id} "
                f"client_id={self.client_id}"
            )
            return

        try:
            if hasattr(self._consumer, "stop"):
                await _await_if_needed(self._consumer.stop())
            else:
                await _await_if_needed(self._consumer.close())
            self._consumer = None
            logger.info(
                f"Async Kafka consumer closed group={self.group_id} client_id={self.client_id}"
            )
        except Exception as exc:
            logger.warning(f"Exception closing async  Kafka consumer: {exc}")
            self._consumer = None
            raise

    async def __aenter__(self) -> "AsyncKafkaConsumer":
        await self.create_consumer()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()
