import asyncio
import ssl
import urllib.parse
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from connecthub.helpers.custom_token_cache import CustomTokenCache
from connecthub.mqtt import (
    BrokerSettings,
    ClientSettings,
    JWTSettings,
    LWTSettings,
    MQTTClient,
    SSLSettings,
    WorkloadIDSettings,
)


@pytest.fixture(name="no_ssl_settings")
def ssl_settings_to_disable_client_auth():
    """Disable client certification auth."""
    return SSLSettings(client_cert_path=None, client_key_path=None)


@pytest.fixture(name="no_client_settings")
def client_settings_to_disable_simple_auth():
    """Disable simple auth."""
    return ClientSettings(username=None, password=None)


@pytest.fixture(name="no_jwt_settings")
def jwt_settings_to_disable_jwt_password_auth():
    """Disable JWT flow to get access token."""
    return JWTSettings(tenant_id=None)


@pytest.fixture(name="no_workload_id_settings")
def workload_id_settings_to_disable_workload_id_password_auth():
    """Disable workload ID flow to get token."""
    return WorkloadIDSettings(authority_host=None)


def test_auth_by_access_credentials(
    mocker, no_ssl_settings, no_jwt_settings, no_workload_id_settings
):
    """Verify username and password are being set to indicate correct auth method."""
    patched = mocker.patch("connecthub.mqtt.mqtt.Client.username_pw_set")
    test_cred_params = {
        "username": "test",
        "password": "secret",
    }
    settings = ClientSettings(**test_cred_params)
    MQTTClient(
        client_settings=settings,
        ssl_settings=no_ssl_settings,
        jwt_settings=no_jwt_settings,
        workload_id_settings=no_workload_id_settings,
    )
    patched.assert_called_once_with(**test_cred_params)


def test_auth_by_jwt_password_and_client_certificate(
    mocker, no_client_settings, no_workload_id_settings
):
    """Verify that the JWT auth flow sets the token that is used as the password.

    Also check to make sure that TLS is set with client certificate.
    """
    import ssl

    class MockedResponse:  # noqa
        def json(self):  # noqa
            return {"access_token": "secret_access_token"}

        def raise_for_status(self):  # noqa
            return

    patched_user_pw = mocker.patch("connecthub.mqtt.mqtt.Client.username_pw_set")
    patched_tls = mocker.patch("connecthub.mqtt.mqtt.Client.tls_set")
    patched_post = mocker.patch("connecthub.mqtt.requests.post", return_value=MockedResponse())

    ssl_settings = SSLSettings(
        ca_cert_path="/tmp/test/test_ca_cert.pem",
        client_cert_path="/tmp/test/test_client_cert.pem",
        client_key_path="/tmp/test/test_client_key.pem",
        client_key_password="secret_password",
    )
    jwt_settings = JWTSettings(
        tenant_id="test_tenant_id",
        client_id="test_client_id",
        client_secret="secret_client_secret",
        scope="test_scope",
        grant_type="test_grant_type",
    )
    MQTTClient(
        client_settings=no_client_settings,
        ssl_settings=ssl_settings,
        jwt_settings=jwt_settings,
        workload_id_settings=no_workload_id_settings,
    )

    expected_token_url = "https://login.microsoftonline.com/test_tenant_id/oauth2/v2.0/token"
    expected_payload = {
        "grant_type": jwt_settings.grant_type,
        "client_id": jwt_settings.client_id,
        "client_secret": jwt_settings.client_secret,
        "scope": jwt_settings.scope,
    }
    patched_post.assert_called_once_with(expected_token_url, data=expected_payload)
    patched_user_pw.assert_called_once_with(
        username="unused",
        password="secret_access_token",
    )
    patched_tls.assert_called_once_with(
        ca_certs=ssl_settings.ca_cert_path,
        cert_reqs=ssl_settings.verify_mode,
        tls_version=ssl.PROTOCOL_TLSv1_2,
        certfile=ssl_settings.client_cert_path,
        keyfile=ssl_settings.client_key_path,
        keyfile_password=ssl_settings.client_key_password,
    )


def test_auth_by_workload_id_password(mocker, no_client_settings, no_jwt_settings):
    """Verify that the workload ID auth flow sets the token that is used as the password."""
    import ssl

    @dataclass
    class MockToken:  # noqa
        token: str

    class MockedDefaultAzureCredential:  # noqa
        def get_token(self, scope):  # noqa
            return MockToken("secret_access_token")

    patched_user_pw = mocker.patch("connecthub.mqtt.mqtt.Client.username_pw_set")
    patched_tls = mocker.patch("connecthub.mqtt.mqtt.Client.tls_set")
    patched_default_credential = mocker.patch(
        "connecthub.mqtt.DefaultAzureCredential",
        return_value=MockedDefaultAzureCredential(),
    )

    ssl_settings = SSLSettings(
        ca_cert_path="/tmp/test/test_ca_cert.pem",
        client_cert_path="/tmp/test/test_client_cert.pem",
        client_key_path="/tmp/test/test_client_key.pem",
        client_key_password="secret_password",
    )
    workload_id_settings = WorkloadIDSettings(
        authority_host="test_authority_host",
        client_id="test_client_id",
        tenant_id="test_tenant_id",
        federated_token_file="test_federated_token_file",
        scope="test_scope",
    )
    MQTTClient(
        client_settings=no_client_settings,
        ssl_settings=ssl_settings,
        jwt_settings=no_jwt_settings,
        workload_id_settings=workload_id_settings,
    )

    patched_default_credential.assert_called_once()
    patched_user_pw.assert_called_once_with(
        username="unused",
        password="secret_access_token",
    )
    patched_tls.assert_called_once_with(
        ca_certs=ssl_settings.ca_cert_path,
        cert_reqs=ssl_settings.verify_mode,
        tls_version=ssl.PROTOCOL_TLSv1_2,
        certfile=ssl_settings.client_cert_path,
        keyfile=ssl_settings.client_key_path,
        keyfile_password=ssl_settings.client_key_password,
    )


def test_auth_by_simple_auth_precedes_workload_id_auth(mocker, no_jwt_settings, no_ssl_settings):
    """Verify that, when given simple auth and workload ID settings, simple auth is preferred."""

    @dataclass
    class MockToken:  # noqa
        token: str

    class MockedDefaultAzureCredential:  # noqa
        def get_token(self, scope):  # noqa
            return MockToken("secret_workload_id_token")

    patched_user_pw = mocker.patch("connecthub.mqtt.mqtt.Client.username_pw_set")
    patched_default_credential = mocker.patch(
        "connecthub.mqtt.DefaultAzureCredential",
        return_value=MockedDefaultAzureCredential(),
    )

    client_settings = ClientSettings(username="test", password="secret_simple_password")
    workload_id_settings = WorkloadIDSettings(
        authority_host="test_authority_host",
        client_id="test_client_id",
        tenant_id="test_tenant_id",
        federated_token_file="test_federated_token_file",
        scope="test_scope",
    )
    MQTTClient(
        client_settings=client_settings,
        ssl_settings=no_ssl_settings,
        jwt_settings=no_jwt_settings,
        workload_id_settings=workload_id_settings,
    )

    patched_default_credential.assert_not_called()  # workload is not used
    patched_user_pw.assert_called_once_with(
        username="test",
        password="secret_simple_password",
    )


def test_auth_by_workload_id_precedes_jwt_auth(mocker, no_client_settings, no_ssl_settings):
    """Verify that, when given workload ID and JWT settings, workload ID is preferred."""

    @dataclass
    class MockToken:  # noqa
        token: str

    class MockedResponse:  # noqa
        def json(self):  # noqa
            return {"access_token": "secret_jwt_token"}

        def raise_for_status(self):  # noqa
            return

    class MockedDefaultAzureCredential:  # noqa
        def get_token(self, scope):  # noqa
            return MockToken("secret_workload_id_token")

    patched_user_pw = mocker.patch("connecthub.mqtt.mqtt.Client.username_pw_set")
    patched_post = mocker.patch("connecthub.mqtt.requests.post", return_value=MockedResponse())
    patched_default_credential = mocker.patch(
        "connecthub.mqtt.DefaultAzureCredential",
        return_value=MockedDefaultAzureCredential(),
    )

    jwt_settings = JWTSettings(
        tenant_id="test_tenant_id",
        client_id="test_client_id",
        client_secret="secret_client_secret",
        scope="test_scope",
        grant_type="test_grant_type",
    )
    workload_id_settings = WorkloadIDSettings(
        authority_host="test_authority_host",
        client_id="test_client_id",
        tenant_id="test_tenant_id",
        federated_token_file="test_federated_token_file",
        scope="test_scope",
    )
    MQTTClient(
        client_settings=no_client_settings,
        ssl_settings=no_ssl_settings,
        jwt_settings=jwt_settings,
        workload_id_settings=workload_id_settings,
    )

    patched_default_credential.assert_called_once()  # workload ID is used
    patched_post.assert_not_called()  # JWT is not used
    patched_user_pw.assert_called_once_with(
        username="unused",
        password="secret_workload_id_token",
    )


def test_no_valid_auth_methods(
    no_ssl_settings, no_client_settings, no_jwt_settings, no_workload_id_settings
):
    """Verify exception when no valid auth method found."""
    with pytest.raises(RuntimeError, match="No valid authentication found."):
        MQTTClient(
            client_settings=no_client_settings,
            ssl_settings=no_ssl_settings,
            jwt_settings=no_jwt_settings,
            workload_id_settings=no_workload_id_settings,
        )


@pytest.mark.asyncio
async def test_connect_and_loop_start_success(
    mocker, no_ssl_settings, no_jwt_settings, no_workload_id_settings
):
    """Verify connect and loop_start are called."""
    import paho.mqtt.client as mqtt

    mocker.patch("connecthub.mqtt.mqtt.Client.username_pw_set")
    patched_connect = mocker.patch(
        "connecthub.mqtt.mqtt.Client.connect",
        return_value=mqtt.MQTTErrorCode.MQTT_ERR_SUCCESS,
    )
    patched_loop_start = mocker.patch("connecthub.mqtt.mqtt.Client.loop_start")

    settings = ClientSettings(
        username="test",
        password="secret",
    )
    broker_settings = BrokerSettings()
    client = MQTTClient(
        client_settings=settings,
        broker_settings=broker_settings,
        ssl_settings=no_ssl_settings,
        jwt_settings=no_jwt_settings,
        workload_id_settings=no_workload_id_settings,
    )

    await client.connect_and_loop_start()
    patched_connect.assert_called_once_with(
        host=broker_settings.hostname,
        port=broker_settings.port,
        keepalive=broker_settings.keepalive,
    )
    patched_loop_start.assert_called_once()


def test_disconnect_success(mocker, no_ssl_settings, no_jwt_settings, no_workload_id_settings):
    """Verify disconnect and loop_stop are called."""
    mocker.patch("connecthub.mqtt.mqtt.Client.username_pw_set")
    patched_disconnect = mocker.patch("connecthub.mqtt.mqtt.Client.disconnect")
    patched_loop_stop = mocker.patch("connecthub.mqtt.mqtt.Client.loop_stop")

    settings = ClientSettings(
        username="test",
        password="secret",
    )
    client = MQTTClient(
        client_settings=settings,
        ssl_settings=no_ssl_settings,
        jwt_settings=no_jwt_settings,
        workload_id_settings=no_workload_id_settings,
    )

    client.disconnect()
    patched_disconnect.assert_called_once()
    patched_loop_stop.assert_called_once()


@pytest.mark.asyncio
async def test_publish_success(mocker, no_ssl_settings, no_jwt_settings, no_workload_id_settings):
    """Verify publish is called."""
    import paho.mqtt.client as mqtt

    class MockedPublishResponse:  # noqa
        def __init__(self):
            self.rc = mqtt.MQTT_ERR_SUCCESS  # successful publish

        def wait_for_publish(self, wait_publish_timeout=None):  # noqa
            return

    mocker.patch("connecthub.mqtt.mqtt.Client.username_pw_set")
    patched_publish = mocker.patch(
        "connecthub.mqtt.mqtt.Client.publish", return_value=MockedPublishResponse()
    )

    settings = ClientSettings(
        username="test",
        password="secret",
    )
    client = MQTTClient(
        client_settings=settings,
        ssl_settings=no_ssl_settings,
        jwt_settings=no_jwt_settings,
        workload_id_settings=no_workload_id_settings,
    )

    is_success = await client.publish("test_topic", "test_payload")
    patched_publish.assert_called_once_with("test_topic", "test_payload", 0)
    assert is_success


@pytest.mark.asyncio
async def test_publish_failed(mocker, no_ssl_settings, no_jwt_settings, no_workload_id_settings):
    """Verify publish is called but did not receive a successful return code."""
    import paho.mqtt.client as mqtt

    class MockedPublishResponse:  # noqa
        def __init__(self):
            self.rc = mqtt.MQTT_ERR_ERRNO  # unsuccessful publish - random error

        def wait_for_publish(self, wait_publish_timeout=None):  # noqa
            return

    mocker.patch("connecthub.mqtt.mqtt.Client.username_pw_set")
    mocker.patch("connecthub.mqtt.mqtt.Client.publish", return_value=MockedPublishResponse())

    settings = ClientSettings(
        username="test",
        password="secret",
    )
    broker_settings = BrokerSettings(
        publish_retries=0  # we don't want to test retries here
    )
    client = MQTTClient(
        client_settings=settings,
        broker_settings=broker_settings,
        ssl_settings=no_ssl_settings,
        jwt_settings=no_jwt_settings,
        workload_id_settings=no_workload_id_settings,
    )

    is_success = await client.publish("test_topic", "test_payload")
    assert is_success is False


def test_register_additional_message_callback(
    mocker, no_ssl_settings, no_jwt_settings, no_workload_id_settings
):
    """Verify message_callback_add is called."""
    mocker.patch("connecthub.mqtt.mqtt.Client.username_pw_set")
    patched_message_callback_add = mocker.patch("connecthub.mqtt.mqtt.Client.message_callback_add")

    settings = ClientSettings(
        username="test",
        password="secret",
    )
    client = MQTTClient(
        client_settings=settings,
        ssl_settings=no_ssl_settings,
        jwt_settings=no_jwt_settings,
        workload_id_settings=no_workload_id_settings,
    )

    def dummy_cb(client, userdata, message):  # noqa
        pass

    client.register_additional_message_callback("another_topic", dummy_cb)
    patched_message_callback_add.assert_called_once_with("another_topic", dummy_cb)


def test_subscribe_on_message_callback(mocker, no_ssl_settings, no_jwt_settings):
    """Verify on_message callback is called."""
    import paho.mqtt.client as mqtt

    mocker.patch("connecthub.mqtt.mqtt.Client.username_pw_set")

    settings = ClientSettings(
        username="test",
        password="secret",
    )
    client = MQTTClient(
        client_settings=settings,
        ssl_settings=no_ssl_settings,
        jwt_settings=no_jwt_settings,
    )

    # subscribe to test_topic with an on_message callback
    client.paho_client.subscribe("test_topic/#")
    mocked_on_message = mocker.MagicMock()
    client.on_message = mocked_on_message

    # subscribe to another_topic with a different callback
    mocked_on_additional_cb_message = mocker.MagicMock()
    client.register_additional_message_callback(
        "test_topic/specific", mocked_on_additional_cb_message
    )

    # create dummy messages to specific topics
    msg_1 = mqtt.MQTTMessage(topic=b"test_topic/#")
    msg_2 = mqtt.MQTTMessage(topic=b"test_topic/specific")

    # Call internal method to trigger callbacks
    client.paho_client._handle_on_message(msg_1)
    client.paho_client._handle_on_message(msg_2)

    # Verify that the callbacks are called with expected arguments
    mocked_on_message.assert_called_once_with(client.paho_client, None, msg_1)
    mocked_on_additional_cb_message.assert_called_once_with(client.paho_client, None, msg_2)


@pytest.mark.parametrize(
    "verify_mode, expected",
    [
        ("1", ssl.VerifyMode.CERT_OPTIONAL),
        (1, ssl.VerifyMode.CERT_OPTIONAL),
        ("test", ssl.VerifyMode.CERT_REQUIRED),  # uses default
        (None, ssl.VerifyMode.CERT_REQUIRED),  # uses default
    ],
)
def test_verify_mode(verify_mode, expected):
    """Verify SSLSettings parses verify_mode correctly."""
    ssl_settings = SSLSettings(verify_mode=verify_mode)
    assert ssl_settings.verify_mode == expected


def test_lwt_not_set(mocker, no_ssl_settings, no_jwt_settings, no_workload_id_settings):
    """Verify LWT is not set because env var and LWT message are not set."""
    patched_will_set = mocker.patch("connecthub.mqtt.mqtt.Client.will_set")

    settings = ClientSettings(
        username="test",
        password="secret",
    )
    lwt_settings = LWTSettings()
    MQTTClient(
        client_settings=settings,
        ssl_settings=no_ssl_settings,
        jwt_settings=no_jwt_settings,
        workload_id_settings=no_workload_id_settings,
        lwt_settings=lwt_settings,
    )
    patched_will_set.assert_not_called()


def test_lwt_set(mocker, no_ssl_settings, no_jwt_settings, no_workload_id_settings):
    """Verify LWT is set because LWT message is not set."""
    patched_will_set = mocker.patch("connecthub.mqtt.mqtt.Client.will_set")

    settings = ClientSettings(
        username="test",
        password="secret",
    )
    custom_lwt_message = "test message to send as last will"
    lwt_settings = LWTSettings(message=custom_lwt_message)
    MQTTClient(
        client_settings=settings,
        ssl_settings=no_ssl_settings,
        jwt_settings=no_jwt_settings,
        workload_id_settings=no_workload_id_settings,
        lwt_settings=lwt_settings,
    )
    patched_will_set.assert_called_with(
        payload=custom_lwt_message,
        topic="health/lwt",  # default value
        qos=1,  # default value
    )


def test_custom_cache_set(
    monkeypatch,
    mocker,
    no_client_settings,
    no_ssl_settings,
    no_jwt_settings,
    fake_credential_factory,
):
    """Verify MQTT client can use custom cache."""
    lwt_settings = LWTSettings()
    # Create custom token cache bsed on env
    monkeypatch.setenv("AZURE_AUTHORITY_HOST", "testhost")
    monkeypatch.setenv("AZURE_CLIENT_ID", "testclient")
    monkeypatch.setenv("AZURE_TENANT_ID", "testtenant")
    monkeypatch.setenv("AZURE_FEDERATED_TOKEN_FILE", "testtokenfile")
    cred = fake_credential_factory(returns_epoch=True)
    custom_token_cache = CustomTokenCache(
        credential=cred,
        scope="https://ossrdbms-aad.database.windows.net/.default",
    )
    patched_user_pw = mocker.patch("connecthub.mqtt.mqtt.Client.username_pw_set")

    client = MQTTClient(
        client_settings=no_client_settings,
        ssl_settings=no_ssl_settings,
        jwt_settings=no_jwt_settings,
        workload_id_settings=custom_token_cache,
        lwt_settings=lwt_settings,
    )

    # test if runs with fake token value
    patched_user_pw.assert_called_once_with(
        username="unused",
        password=urllib.parse.quote_plus("abc.def=="),
    )

    # test if authenticate fails
    try:
        client.authenticate()
    except Exception as e:
        pytest.fail(f"MQTT client could not authenticate with fake custom cache: {e}")


@pytest.mark.asyncio
async def test_static_auth_no_refresh_no_reconnect(
    mocker, no_jwt_settings, no_workload_id_settings, no_ssl_settings
):
    """
    Static username/password auth → refresh loop should not run, reconnect not called.
    """
    patched_user_pw = mocker.patch("connecthub.mqtt.mqtt.Client.username_pw_set")
    mocker.patch("connecthub.mqtt.mqtt.Client.connect", return_value=0)
    client = MQTTClient(
        client_settings=ClientSettings(username="user", password="pass"),
        jwt_settings=no_jwt_settings,
        workload_id_settings=no_workload_id_settings,
        ssl_settings=no_ssl_settings,
    )

    reconnect_spy = AsyncMock()
    client.reconnect = reconnect_spy

    await client.connect_and_loop_start()

    patched_user_pw.assert_called_once_with(username="user", password="pass")

    # No refresh expected, so reconnect must not be called
    await asyncio.sleep(0.05)
    reconnect_spy.assert_not_awaited()


@pytest.mark.asyncio
async def test_custom_token_cache_refresh_reconnects(
    monkeypatch,
    mocker,
    no_client_settings,
    no_jwt_settings,
    fake_credential_factory,
):
    # Build cache and client
    monkeypatch.setenv("AZURE_AUTHORITY_HOST", "testhost")
    monkeypatch.setenv("AZURE_CLIENT_ID", "testclient")
    monkeypatch.setenv("AZURE_TENANT_ID", "testtenant")
    monkeypatch.setenv("AZURE_FEDERATED_TOKEN_FILE", "testtokenfile")
    cred = fake_credential_factory(
        returns_epoch=True,
        token_str="abc.def==",
        default_expiry=datetime.now(UTC) + timedelta(seconds=1),
    )
    cache = CustomTokenCache(
        credential=cred, scope="https://ossrdbms-aad.database.windows.net/.default"
    )

    mocker.patch("connecthub.mqtt._REFRESH_INTERVAL", 0.01)
    patched_user_pw = mocker.patch("connecthub.mqtt.mqtt.Client.username_pw_set")
    patched_reconnect = mocker.patch("connecthub.mqtt.MQTTClient.reconnect")
    mocker.patch("connecthub.mqtt.mqtt.Client.connect", return_value=0)

    client = MQTTClient(
        client_settings=no_client_settings,
        jwt_settings=no_jwt_settings,
        workload_id_settings=cache,
    )

    await client.connect_and_loop_start()

    patched_user_pw.assert_any_call(
        username="unused",
        password=urllib.parse.quote_plus("abc.def=="),
    )

    cred.token_str = "xyz.ghi=="

    await asyncio.sleep(2)

    patched_reconnect.assert_awaited_once()
    patched_user_pw.assert_any_call(
        username="unused",
        password=urllib.parse.quote_plus("xyz.ghi=="),
    )


@pytest.mark.asyncio
async def test_jwt_refresh_reconnects(
    monkeypatch,
    mocker,
    no_client_settings,
    no_workload_id_settings,
):
    class MockedResponse:
        _last_response = None

        def json(self):
            if self._last_response == "abc.def==":
                self._last_response = "xyz.ghi=="
            elif self._last_response == "xyz.ghi==":
                self._last_response = "stu.123=="
            else:
                self._last_response = "abc.def=="
            return {"access_token": urllib.parse.quote_plus(self._last_response)}

        def raise_for_status(self):
            return

    mocker.patch("connecthub.mqtt._REFRESH_INTERVAL", 1)
    patched_user_pw = mocker.patch("connecthub.mqtt.mqtt.Client.username_pw_set")
    patched_reconnect = mocker.patch("connecthub.mqtt.MQTTClient.reconnect")
    mocker.patch("connecthub.mqtt.mqtt.Client.connect", return_value=0)
    mocker.patch(
        "connecthub.mqtt.requests.post",
        return_value=MockedResponse(),
    )
    jwt_settings = JWTSettings(
        tenant_id="test_tenant_id",
        client_id="test_client_id",
        client_secret="secret_client_secret",
        scope="test_scope",
        grant_type="test_grant_type",
    )
    client = MQTTClient(
        client_settings=no_client_settings,
        jwt_settings=jwt_settings,
        workload_id_settings=no_workload_id_settings,
    )
    patched_user_pw.assert_any_call(
        username="unused",
        password=urllib.parse.quote_plus("abc.def=="),
    )

    await client.connect_and_loop_start()

    await asyncio.sleep(2)

    patched_reconnect.assert_awaited_once()
    patched_user_pw.assert_any_call(
        username="unused",
        password=urllib.parse.quote_plus("stu.123=="),
    )


def test_jwtsettings_deprecated_warning():
    with pytest.warns(DeprecationWarning):
        JWTSettings()


def test_workloadidsettings_deprecated_warning():
    with pytest.warns(DeprecationWarning):
        WorkloadIDSettings()
