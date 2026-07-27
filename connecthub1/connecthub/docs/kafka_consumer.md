# Kafka Consumer Connector

This module provides `KafkaConsumer` and `AsyncKafkaConsumer` for reading Kafka messages with explicit offset commits, shared consumer reuse, and optional schema validation.

---

### Features

- `KafkaConsumer` and `AsyncKafkaConsumer`
- `SAS` and `OAUTH` connection modes
- Manual offset commits
- Shared consumer reuse by configuration
- Optional Schema Registry validation
- Rebalance callbacks via `on_assign` and `on_revoke`

---

## Usage

```python
from connecthub.kafka_consumer import KafkaConsumer, KafkaConsumerConfig

config = KafkaConsumerConfig(
    group_id="your-group",
    connection_type="OAUTH",
    bootstrap_servers="localhost:9092",
    auto_offset_reset="earliest",
)

consumer = KafkaConsumer(
    topics=["your-topic"],
    config=config,
    extra_config={"security.protocol": "PLAINTEXT"},
)

msg = consumer.poll(timeout=1.0)
if msg is not None:
    consumer.commit(message=msg, asynchronous=False)

consumer.close()
```

---

## Initialization

Key parameters:

- `topics`: Required list of topics
- `config`: Optional `KafkaConsumerConfig`; when omitted, values are read from environment
- `extra_config`: Extra Kafka client configuration merged into final consumer config

`KafkaConsumerConfig` fields:

- `group_id` (required)
- `connection_type`: `SAS` or `OAUTH` (default `OAUTH`)
- `connection_string`: Required for `SAS`
- `bootstrap_servers`: Required for `OAUTH`
- `client_id`: Optional client ID
- `auto_offset_reset`: `latest` or `earliest` (default `latest`)
- `schema_registry_url`: Enables schema validation

Environment aliases supported by `KafkaConsumerConfig`:

- `KAFKA_GROUP_ID`
- `KAFKA_CONNECTION_TYPE`
- `EVENT_HUB_CONNECTION_STRING`
- `KAFKA_BOOTSTRAP_SERVERS`
- `KAFKA_CLIENT_ID`
- `KAFKA_AUTO_OFFSET_RESET`
- `SCHEMA_REGISTRY_URL`

---

## Methods

- `create_consumer()`: Create or reuse a subscribed consumer
- `poll(timeout=1.0)`: Read one message, or return `None`
- `commit(message=None, asynchronous=False)`: Commit message offset or current position
- `close()`: Commit pending offsets and close the consumer

---

## Authentication

- `SAS`: Uses Event Hub connection string authentication with `SASL_SSL` and `PLAIN`
- `OAUTH`: Uses `bootstrap_servers` with OAuth bearer by default; `extra_config` can override protocol, SASL, and SSL settings

To run Kafka consumers locally, install the Kafka extra dependencies (includes `confluent-kafka`).

---

## Schema Validation

When `schema_registry_url` is set:

- message value must be valid JSON
- payload must include `$id` or `$schema`
- numeric values are treated as schema IDs
- string values are treated as subject names

---

## Errors

- `ValueError` for invalid or missing configuration
- `KafkaException` for poll or commit failures
- `ModuleNotFoundError` when schema validation is enabled without `jsonschema`


