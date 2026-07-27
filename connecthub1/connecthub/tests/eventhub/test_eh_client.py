import os

import pytest
from pytest_mock import MockerFixture

from connecthub.eventhub import ConnectError, EventHubError, EventHubReceiver


@pytest.fixture
def mock_azure_credentials(mocker: MockerFixture):
    mocker.patch.dict(
        os.environ,
        {
            "AZURE_CLIENT_ID": "testf5f3-697d-42f2-a2d4-99te55uu006d",
            "AZURE_TENANT_ID": "testf5f3-697d-42f2-a2d4-99te55uu006d",
        },
    )
    yield
    os.environ.clear()


@pytest.fixture
def mock_eventhub_receiver():
    mock_eventhub = EventHubReceiver(
        "test_consumer", "test_eh", "test_checkpoint_store", "test_namespace"
    )

    return mock_eventhub


@pytest.fixture(autouse=True)
def clear_env():
    # Clear specific environment variables
    keys_to_clear = [
        "AZURE_CLIENT_ID",
        "AZURE_TENANT_ID",
    ]
    for key in keys_to_clear:
        os.environ.pop(key, None)


def test_init(mock_eventhub_receiver):
    assert mock_eventhub_receiver.checkpoint_store == "test_checkpoint_store"
    assert mock_eventhub_receiver.consumer_group == "test_consumer"
    assert mock_eventhub_receiver.eh_namespace == "test_namespace"
    assert mock_eventhub_receiver.eventhub_name == "test_eh"
    assert mock_eventhub_receiver.epoch_value == 1
    assert mock_eventhub_receiver.connection_type == "SP"
    assert mock_eventhub_receiver.connection_string is None


def test_create_consumer_client_success(
    mock_azure_credentials, mock_eventhub_receiver, mocker: MockerFixture, caplog
):
    mock_credentials = mocker.patch(
        "connecthub.eventhub.DefaultAzureCredential", return_value=mocker.MagicMock()
    )
    mock_eh_client = mocker.patch("connecthub.eventhub.EventHubConsumerClient")

    # mock_credentials = MagicMock()

    mock_eventhub_receiver.create_eh_consumer_client()

    mock_eh_client.assert_called_once_with(
        fully_qualified_namespace="test_namespace",
        credential=mock_credentials.return_value,
        eventhub_name="test_eh",
        consumer_group="test_consumer",
        epoch_value=1,
        checkpoint_store="test_checkpoint_store",
        auth_timeout=60,
        retry_total=4,
        retry_backoff_factor=0.5,
    )

    assert "Created client for test_eh" in caplog.text


def test_create_consumer_client_success_connectionstring(
    mock_eventhub_receiver, mocker: MockerFixture, caplog
):
    mock_eventhub_receiver.connection_type = "connection_string"
    mock_eventhub_receiver.connection_string = "test_conn_str"

    mock_eh_client = mocker.patch("connecthub.eventhub.EventHubConsumerClient")

    mock_eventhub_receiver.create_eh_consumer_client()

    mock_eh_client.from_connection_string.assert_called_once_with(
        conn_str="test_conn_str",
        eventhub_name="test_eh",
        consumer_group="test_consumer",
        epoch_value=1,
        checkpoint_store="test_checkpoint_store",
        auth_timeout=60,
        retry_total=4,
        retry_backoff_factor=0.5,
    )

    assert "Created client for test_eh" in caplog.text


def test_create_consumer_client_invalid_azureCredential(
    clear_env, mock_eventhub_receiver, mocker: MockerFixture, caplog
):
    with pytest.raises(ConnectError, match="Service Principal credentials missing."):
        mock_eventhub_receiver.create_eh_consumer_client()


def test_create_consumer_client_returns_none(
    mock_azure_credentials,
    mock_eventhub_receiver,
    mocker: MockerFixture,
    caplog,
):
    mocker.patch(
        "connecthub.eventhub.EventHubConsumerClient",
        return_value=None,
    )

    mock_eventhub_receiver.create_eh_consumer_client()

    assert "Client not created for test_eh" in caplog.text


def test_create_consumer_client_raises_exception(
    mock_azure_credentials,
    mock_eventhub_receiver,
    mocker: MockerFixture,
):
    mock_eh_client = mocker.patch("connecthub.eventhub.EventHubConsumerClient")

    mock_eh_client.side_effect = Exception("other error to connect to eh")

    with pytest.raises(Exception, match="other error to connect to eh"):
        mock_eventhub_receiver.create_eh_consumer_client()


def test_create_consumer_client_exception_eventhuberror(
    mock_azure_credentials, mock_eventhub_receiver, mocker: MockerFixture
):
    mock_eh_client = mocker.patch("connecthub.eventhub.EventHubConsumerClient")

    mock_eh_client.side_effect = EventHubError("event hub error")

    with pytest.raises(EventHubError, match="event hub error"):
        mock_eventhub_receiver.create_eh_consumer_client()


def test_create_consumer_client_exception_connecterror(
    mock_azure_credentials, mock_eventhub_receiver, mocker: MockerFixture
):
    mock_eh_client = mocker.patch("connecthub.eventhub.EventHubConsumerClient")

    mock_eh_client.side_effect = ConnectError("connection error to eh")

    with pytest.raises(ConnectError, match="connection error to eh"):
        mock_eventhub_receiver.create_eh_consumer_client()
