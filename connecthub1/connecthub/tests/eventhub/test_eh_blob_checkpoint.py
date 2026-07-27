from unittest.mock import MagicMock

import pytest

from connecthub.eventhub_blob import EventHubCheckpointStoreBlob


@pytest.fixture
def mock_super_init(monkeypatch):
    from connecthub import eventhub_blob

    mock_init = MagicMock(return_value=None)
    monkeypatch.setattr(eventhub_blob.BlobCheckpointStore, "__init__", mock_init)
    return mock_init


@pytest.fixture
def mock_credential_cls(monkeypatch):
    from connecthub import eventhub_blob

    mock_cred = MagicMock()
    monkeypatch.setattr(eventhub_blob, "DefaultAzureCredential", mock_cred)
    return mock_cred


def test_initializes_correctly(mock_super_init, mock_credential_cls, monkeypatch):
    monkeypatch.setenv("STORAGE_ACCOUNT", "myaccount")
    monkeypatch.setenv("STORAGE_ACCOUNT_CONTAINER", "checkpoint-container")

    EventHubCheckpointStoreBlob()

    mock_super_init.assert_called_once()
    args, kwargs = mock_super_init.call_args

    assert args[0] == "https://myaccount.blob.core.windows.net"
    assert args[1] == "checkpoint-container"
    assert kwargs["credential"] == mock_credential_cls()


def test_missing_storage_account(monkeypatch):
    monkeypatch.delenv("STORAGE_ACCOUNT", raising=False)
    monkeypatch.setenv("STORAGE_ACCOUNT_CONTAINER", "checkpoint-container")

    with pytest.raises(ValueError) as exc:
        EventHubCheckpointStoreBlob()

    assert "Missing STORAGE_ACCOUNT" in str(exc.value)


def test_missing_container_name(monkeypatch):
    monkeypatch.setenv("STORAGE_ACCOUNT", "acc")
    monkeypatch.delenv("STORAGE_ACCOUNT_CONTAINER", raising=False)

    with pytest.raises(ValueError) as exc:
        EventHubCheckpointStoreBlob()

    assert "Missing STORAGE_ACCOUNT_CONTAINER" in str(exc.value)


def test_account_url_format(mock_super_init, mock_credential_cls, monkeypatch):
    monkeypatch.setenv("STORAGE_ACCOUNT", "acctest")
    monkeypatch.setenv("STORAGE_ACCOUNT_CONTAINER", "cont")

    EventHubCheckpointStoreBlob()

    args, _ = mock_super_init.call_args

    assert args[0] == "https://acctest.blob.core.windows.net"
    assert args[1] == "cont"


def test_constructor_arguments_override_env(mock_super_init, mock_credential_cls, monkeypatch):
    monkeypatch.setenv("STORAGE_ACCOUNT", "wrong")
    monkeypatch.setenv("STORAGE_ACCOUNT_CONTAINER", "wrongc")

    EventHubCheckpointStoreBlob(account_name="acc", container_name="cont")

    args, _ = mock_super_init.call_args

    assert args[0] == "https://acc.blob.core.windows.net"
    assert args[1] == "cont"


def test_custom_credential_used(mock_super_init, monkeypatch):
    monkeypatch.setenv("STORAGE_ACCOUNT", "acc")
    monkeypatch.setenv("STORAGE_ACCOUNT_CONTAINER", "cont")

    fake_cred = MagicMock()

    EventHubCheckpointStoreBlob(credential=fake_cred)

    _, kwargs = mock_super_init.call_args
    assert kwargs["credential"] == fake_cred
