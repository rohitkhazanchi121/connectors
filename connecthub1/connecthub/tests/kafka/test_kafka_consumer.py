from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from connecthub.helpers.custom_token_cache import CustomTokenCache
from connecthub.kafka_consumer import AsyncKafkaConsumer, KafkaConsumer, KafkaConsumerConfig


class DummyKafkaException(Exception):
    pass


# This class is used to fake kafka error object.
class FakeError:
    def __init__(self, code: int):
        self._code = code

    def code(self) -> int:
        return self._code

    def __str__(self) -> str:
        return f"error-{self._code}"


# This class is used to fake kafka message object.
class FakeMessage:
    def __init__(self, *, value: bytes = b"{}", error=None):
        self._value = value
        self._error = error

    def error(self):
        return self._error

    def value(self) -> bytes:
        return self._value

    def topic(self) -> str:
        return "test-topic"

    def partition(self) -> int:
        return 0

    def offset(self) -> int:
        return 42

    def key(self):
        return None


# This class is used to fake sync consumer behavior.
class FakeConsumer:
    instances = []

    def __init__(self, config: dict):
        self.config = config
        self.poll_results = []
        self.commit_calls = []
        self.raise_on_commit = None
        self.closed = False
        self.subscriptions = []
        FakeConsumer.instances.append(self)

    def subscribe(self, topics, on_assign=None, on_revoke=None):
        self.subscriptions.append((topics, on_assign, on_revoke))

    def poll(self, timeout: float):
        if not self.poll_results:
            return None
        return self.poll_results.pop(0)

    def commit(self, message=None, asynchronous=False):
        if self.raise_on_commit is not None:
            raise self.raise_on_commit
        self.commit_calls.append({"message": message, "asynchronous": asynchronous})

    def close(self):
        self.closed = True


# This class is used to fake async consumer behavior.
class FakeAIOConsumer(FakeConsumer):
    def __init__(self, config: dict):
        super().__init__(config)
        self.started = False
        self.stopped = False

    async def start(self):
        self.started = True

    async def poll(self, timeout: float):  # noqa: ASYNC109
        return super().poll(timeout)

    async def commit(self, message=None, asynchronous=False):
        return super().commit(message=message, asynchronous=asynchronous)

    async def stop(self):
        self.stopped = True


@pytest.fixture(autouse=True)
def _reset_fake_consumers():
    # Clear the class-level instance tracker before and after each test.
    FakeConsumer.instances.clear()
    yield
    FakeConsumer.instances.clear()


def _build_consumer() -> KafkaConsumer:
    # Create one default plaintext consumer used in most tests.
    return KafkaConsumer(
        topics=["test-topic"],
        config=KafkaConsumerConfig(group_id="group-a", bootstrap_servers="localhost:9092"),
        extra_config={"security.protocol": "PLAINTEXT"},
    )


def test_reuses_consumer_for_multiple_polls(mocker):
    # Same consumer instance should be reused across polls.
    mocker.patch("connecthub.kafka_consumer.Consumer", FakeConsumer)
    consumer = _build_consumer()

    first = consumer.create_consumer()
    first.poll_results.extend([None, None])

    assert consumer.poll(timeout=0.1) is None
    assert consumer.poll(timeout=0.1) is None
    assert len(FakeConsumer.instances) == 1


def test_poll_happy_path_and_manual_commit(mocker):
    # Poll one message and commit manually.
    mocker.patch("connecthub.kafka_consumer.Consumer", FakeConsumer)
    consumer = _build_consumer()

    internal = consumer.create_consumer()
    message = FakeMessage(value=b'{"event":"sample"}')
    internal.poll_results.append(message)

    polled = consumer.poll(timeout=0.1)
    assert polled is message

    consumer.commit(message=polled, asynchronous=False)
    assert internal.commit_calls[-1]["message"] is message
    assert internal.commit_calls[-1]["asynchronous"] is False


def test_poll_empty_returns_none(mocker):
    # Empty poll should return None.
    mocker.patch("connecthub.kafka_consumer.Consumer", FakeConsumer)
    consumer = _build_consumer()

    internal = consumer.create_consumer()
    internal.poll_results.append(None)

    assert consumer.poll(timeout=0.1) is None


def test_poll_error_raises(mocker, monkeypatch):
    # Poll error should raise KafkaException.
    mocker.patch("connecthub.kafka_consumer.Consumer", FakeConsumer)
    monkeypatch.setattr("connecthub.kafka_consumer.KafkaException", DummyKafkaException)

    consumer = _build_consumer()
    internal = consumer.create_consumer()
    internal.poll_results.append(FakeMessage(error=FakeError(123)))

    with pytest.raises(DummyKafkaException):
        consumer.poll(timeout=0.1)


def test_commit_error_raises(mocker, monkeypatch):
    # Commit error should bubble up.
    mocker.patch("connecthub.kafka_consumer.Consumer", FakeConsumer)
    monkeypatch.setattr("connecthub.kafka_consumer.KafkaException", DummyKafkaException)

    consumer = _build_consumer()
    internal = consumer.create_consumer()
    internal.raise_on_commit = DummyKafkaException("commit failed")

    with pytest.raises(DummyKafkaException):
        consumer.commit(asynchronous=False)


def test_rebalance_callbacks_commit_and_forward(mocker):
    # Rebalance hooks should forward callbacks and commit on revoke.
    mocker.patch("connecthub.kafka_consumer.Consumer", FakeConsumer)
    on_assign = mocker.Mock()
    on_revoke = mocker.Mock()

    consumer = KafkaConsumer(
        topics=["test-topic"],
        config=KafkaConsumerConfig(group_id="group-a", bootstrap_servers="localhost:9092"),
        on_assign=on_assign,
        on_revoke=on_revoke,
        extra_config={"security.protocol": "PLAINTEXT"},
    )
    internal = consumer.create_consumer()
    partitions = [SimpleNamespace(topic="test-topic", partition=0, offset=99)]

    consumer._default_on_assign(internal, partitions)
    consumer._default_on_revoke(internal, partitions)

    on_assign.assert_called_once_with(internal, partitions)
    on_revoke.assert_called_once_with(internal, partitions)
    assert internal.commit_calls[-1]["asynchronous"] is False


def test_close_is_clean_and_scoped_per_instance(mocker):
    # Each instance owns its consumer; closing one does not affect the other.
    mocker.patch("connecthub.kafka_consumer.Consumer", FakeConsumer)

    consumer_one = KafkaConsumer(
        topics=["test-topic"],
        config=KafkaConsumerConfig(group_id="group-one", bootstrap_servers="localhost:9092"),
        extra_config={"security.protocol": "PLAINTEXT"},
    )
    consumer_two = KafkaConsumer(
        topics=["test-topic"],
        config=KafkaConsumerConfig(group_id="group-two", bootstrap_servers="localhost:9092"),
        extra_config={"security.protocol": "PLAINTEXT"},
    )

    internal_one = consumer_one.create_consumer()
    internal_two = consumer_two.create_consumer()

    consumer_one.close()
    assert internal_one.closed is True
    assert internal_two.closed is False
    assert consumer_one._consumer is None

    consumer_two.close()
    assert internal_two.closed is True
    assert consumer_two._consumer is None


def test_each_instance_owns_its_own_consumer(mocker):
    # Two wrapper instances must create separate underlying consumers, never share one.
    mocker.patch("connecthub.kafka_consumer.Consumer", FakeConsumer)

    consumer_a = _build_consumer()
    consumer_b = _build_consumer()

    internal_a = consumer_a.create_consumer()
    internal_b = consumer_b.create_consumer()

    assert internal_a is not internal_b
    assert consumer_a._consumer is not consumer_b._consumer
    assert len(FakeConsumer.instances) == 2


def test_same_config_does_not_produce_shared_consumer(mocker):
    # Even identical config must not cause two instances to share an underlying consumer.
    mocker.patch("connecthub.kafka_consumer.Consumer", FakeConsumer)

    cfg = KafkaConsumerConfig(group_id="shared-group", bootstrap_servers="localhost:9092")
    consumer_one = KafkaConsumer(
        topics=["test-topic"],
        config=cfg,
        extra_config={"security.protocol": "PLAINTEXT"},
    )
    consumer_two = KafkaConsumer(
        topics=["test-topic"],
        config=cfg,
        extra_config={"security.protocol": "PLAINTEXT"},
    )

    consumer_one.create_consumer()
    consumer_two.create_consumer()

    assert consumer_one._consumer is not consumer_two._consumer
    assert len(FakeConsumer.instances) == 2


def test_repeated_create_consumer_reuses_instance_consumer(mocker):
    # Calling create_consumer() multiple times on the same instance must not
    # create additional underlying consumers.
    mocker.patch("connecthub.kafka_consumer.Consumer", FakeConsumer)
    consumer = _build_consumer()

    first = consumer.create_consumer()
    second = consumer.create_consumer()
    third = consumer.create_consumer()

    assert first is second is third
    assert len(FakeConsumer.instances) == 1


def test_close_resets_consumer_to_none(mocker):
    # After close(), _consumer is None so the next create_consumer() starts fresh.
    mocker.patch("connecthub.kafka_consumer.Consumer", FakeConsumer)
    consumer = _build_consumer()

    consumer.create_consumer()
    assert consumer._consumer is not None

    consumer.close()
    assert consumer._consumer is None


def test_context_manager_closes_on_exit(mocker):
    # Context manager should close even if body raises.
    mocker.patch("connecthub.kafka_consumer.Consumer", FakeConsumer)
    consumer = _build_consumer()

    def _boom():
        raise RuntimeError("Body Error")

    with pytest.raises(RuntimeError):
        with consumer:
            _boom()

    assert FakeConsumer.instances
    internal = FakeConsumer.instances[-1]
    assert internal.closed is True


def test_oauth_callback_creates_token_cache(mocker):
    # _oauth_callback should create CustomTokenCache on first call and reuse it.
    fake_credential = mocker.MagicMock()
    fake_credential.get_token.return_value = SimpleNamespace(
        token="test-token", expires_on=datetime.now(UTC) + timedelta(hours=1)
    )

    consumer = KafkaConsumer(
        topics=["test"],
        config=KafkaConsumerConfig(group_id="test-group", bootstrap_servers="localhost:9093"),
        credential=fake_credential,
        extra_config={"security.protocol": "PLAINTEXT"},
    )

    # First call should create the cache
    consumer._oauth_callback({})
    assert consumer._tokencache is not None
    assert isinstance(consumer._tokencache, CustomTokenCache)

    # Second call should reuse the same cache
    token_cache_first = consumer._tokencache
    consumer._oauth_callback({})
    assert consumer._tokencache is token_cache_first


def test_custom_token_cache_get_oauth_token_with_numeric_expiry(mocker):
    # get_oauth_token() should handle numeric (epoch) expires_on from credential.
    fake_credential = mocker.MagicMock()
    epoch_time = 1700000000.0  # Some future epoch
    fake_credential.get_token.return_value = SimpleNamespace(
        token="raw-token-string", expires_on=epoch_time
    )

    cache = CustomTokenCache(credential=fake_credential, scope="https://test/.default")
    token, expires_on = cache.get_token_with_expiry()

    assert token == "raw-token-string"
    assert expires_on == epoch_time


def test_custom_token_cache_get_oauth_token_with_datetime_expiry(mocker):
    # get_oauth_token() should handle datetime expires_on from credential.
    fake_credential = mocker.MagicMock()
    future_time = datetime.now(UTC) + timedelta(hours=1)
    fake_credential.get_token.return_value = SimpleNamespace(
        token="raw-token-string", expires_on=future_time
    )

    cache = CustomTokenCache(credential=fake_credential, scope="https://test/.default")
    token, expires_on = cache.get_token_with_expiry()

    assert token == "raw-token-string"
    assert expires_on == future_time.timestamp()


@pytest.mark.asyncio
async def test_async_consumer_happy_path(mocker, monkeypatch):
    # Basic async create/poll/commit/close flow.
    monkeypatch.setattr(
        "connecthub.kafka_consumer.AsyncKafkaConsumer._get_aio_consumer_class",
        staticmethod(lambda: FakeAIOConsumer),
    )

    consumer = AsyncKafkaConsumer(
        topics=["test-topic"],
        config=KafkaConsumerConfig(group_id="group-async", bootstrap_servers="localhost:9092"),
        extra_config={"security.protocol": "PLAINTEXT"},
    )

    internal = await consumer.create_consumer()
    internal.poll_results.append(FakeMessage(value=b'{"ok":true}'))

    message = await consumer.poll(timeout=0.1)
    assert message is not None

    await consumer.commit(message=message, asynchronous=False)
    assert internal.commit_calls[-1]["asynchronous"] is False

    await consumer.close()
    assert internal.started is True
    assert internal.stopped is True
