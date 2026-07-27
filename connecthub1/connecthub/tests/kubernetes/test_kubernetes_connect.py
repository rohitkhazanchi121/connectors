from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import SecretStr, ValidationError

from connecthub.kubernetes import K8sAuthMode, KubernetesConfig, KubernetesConnector

# ------------------------------------------------------------------
# KubernetesConfig tests
# ------------------------------------------------------------------


def test_config_defaults_to_kubeconfig():
    cfg = KubernetesConfig()
    assert cfg.auth_mode == K8sAuthMode.KUBECONFIG
    assert cfg.namespace == "default"
    assert cfg.verify_ssl is True


def test_config_reads_from_env(monkeypatch):
    monkeypatch.setenv("K8S_AUTH_MODE", "in_cluster")
    monkeypatch.setenv("K8S_NAMESPACE", "production")
    monkeypatch.setenv("K8S_CONTEXT", "my-context")

    cfg = KubernetesConfig()
    assert cfg.auth_mode == K8sAuthMode.IN_CLUSTER
    assert cfg.namespace == "production"
    assert cfg.context == "my-context"


def test_config_bearer_token_missing_server_raises():
    with pytest.raises(ValidationError, match="server is required"):
        KubernetesConfig(auth_mode=K8sAuthMode.BEARER_TOKEN, bearer_token=SecretStr("tok"))


def test_config_bearer_token_missing_token_raises():
    with pytest.raises(ValidationError, match="bearer_token is required"):
        KubernetesConfig(auth_mode=K8sAuthMode.BEARER_TOKEN, server="https://k8s.example.com")


def test_config_bearer_token_valid():
    cfg = KubernetesConfig(
        auth_mode=K8sAuthMode.BEARER_TOKEN,
        server="https://k8s.example.com",
        bearer_token=SecretStr("mytoken"),
    )
    assert cfg.server == "https://k8s.example.com"
    assert cfg.bearer_token.get_secret_value() == "mytoken"


def test_no_arg_constructor_uses_default_config():
    connector = KubernetesConnector()
    assert connector.config.auth_mode == K8sAuthMode.KUBECONFIG
    assert connector.config.namespace == "default"


# ------------------------------------------------------------------
# connect() — auth mode routing
# ------------------------------------------------------------------


@pytest.mark.asyncio
@patch("connecthub.kubernetes.k8s_config")
@patch("connecthub.kubernetes.client")
async def test_connect_in_cluster_mode(mock_client, mock_k8s_config):
    mock_client.ApiClient.return_value = MagicMock()
    mock_client.BatchV1Api.return_value = MagicMock()
    mock_client.CoreV1Api.return_value = MagicMock()

    connector = KubernetesConnector(KubernetesConfig(auth_mode=K8sAuthMode.IN_CLUSTER))
    await connector.connect()

    mock_k8s_config.load_incluster_config.assert_called_once()
    mock_k8s_config.load_kube_config.assert_not_called()


@pytest.mark.asyncio
@patch("connecthub.kubernetes.k8s_config")
@patch("connecthub.kubernetes.client")
async def test_connect_bearer_token_mode(mock_client, mock_k8s_config):
    mock_client.Configuration.return_value = MagicMock()
    mock_client.ApiClient.return_value = MagicMock()
    mock_client.BatchV1Api.return_value = MagicMock()
    mock_client.CoreV1Api.return_value = MagicMock()

    cfg = KubernetesConfig(
        auth_mode=K8sAuthMode.BEARER_TOKEN,
        server="https://k8s.example.com",
        bearer_token=SecretStr("mytoken"),
    )
    connector = KubernetesConnector(cfg)
    await connector.connect()

    mock_client.Configuration.set_default.assert_called_once()
    mock_k8s_config.load_incluster_config.assert_not_called()
    mock_k8s_config.load_kube_config.assert_not_called()


@pytest.mark.asyncio
@patch("connecthub.kubernetes.k8s_config")
@patch("connecthub.kubernetes.client")
async def test_connect_kubeconfig_mode_falls_back_when_not_in_cluster(mock_client, mock_k8s_config):
    mock_k8s_config.ConfigException = Exception
    mock_k8s_config.load_incluster_config.side_effect = Exception("not in cluster")
    mock_k8s_config.load_kube_config = AsyncMock()
    mock_client.ApiClient.return_value = MagicMock()
    mock_client.BatchV1Api.return_value = MagicMock()
    mock_client.CoreV1Api.return_value = MagicMock()

    connector = KubernetesConnector()
    await connector.connect()

    mock_k8s_config.load_kube_config.assert_called_once_with(config_file=None, context=None)


@pytest.mark.asyncio
@patch("connecthub.kubernetes.k8s_config")
@patch("connecthub.kubernetes.client")
async def test_connect_kubeconfig_uses_config_path_and_context(mock_client, mock_k8s_config):
    mock_k8s_config.ConfigException = Exception
    mock_k8s_config.load_incluster_config.side_effect = Exception("not in cluster")
    mock_k8s_config.load_kube_config = AsyncMock()
    mock_client.ApiClient.return_value = MagicMock()
    mock_client.BatchV1Api.return_value = MagicMock()
    mock_client.CoreV1Api.return_value = MagicMock()

    cfg = KubernetesConfig(kubeconfig_path="/custom/.kube/config", context="my-context")
    connector = KubernetesConnector(cfg)
    await connector.connect()

    mock_k8s_config.load_kube_config.assert_called_once_with(
        config_file="/custom/.kube/config", context="my-context"
    )


# ------------------------------------------------------------------
# disconnect()
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_disconnect_closes_api_client():
    connector = KubernetesConnector()
    mock_api_client = AsyncMock()
    connector.api_client = mock_api_client
    connector.core_v1 = MagicMock()
    connector.batch_v1 = MagicMock()

    await connector.disconnect()

    mock_api_client.close.assert_called_once()
    assert connector.api_client is None
    assert connector.core_v1 is None
    assert connector.batch_v1 is None


@pytest.mark.asyncio
async def test_disconnect_is_safe_when_not_connected():
    connector = KubernetesConnector()
    await connector.disconnect()  # should not raise


# ------------------------------------------------------------------
# connect() — error handling
# ------------------------------------------------------------------


@pytest.mark.asyncio
@patch("connecthub.kubernetes.k8s_config")
@patch("connecthub.kubernetes.client")
async def test_connect_in_cluster_raises_runtime_error_when_not_in_pod(
    mock_client, mock_k8s_config
):
    mock_k8s_config.ConfigException = Exception
    mock_k8s_config.load_incluster_config.side_effect = Exception("not in cluster")

    connector = KubernetesConnector(KubernetesConfig(auth_mode=K8sAuthMode.IN_CLUSTER))
    with pytest.raises(RuntimeError, match="IN_CLUSTER auth failed"):
        await connector.connect()


@pytest.mark.asyncio
@patch("connecthub.kubernetes.k8s_config")
@patch("connecthub.kubernetes.client")
async def test_connect_kubeconfig_raises_when_load_kube_config_fails(mock_client, mock_k8s_config):
    mock_k8s_config.ConfigException = Exception
    mock_k8s_config.load_incluster_config.side_effect = Exception("not in cluster")
    mock_k8s_config.load_kube_config = AsyncMock(side_effect=Exception("bad kubeconfig"))

    connector = KubernetesConnector()
    with pytest.raises(Exception, match="bad kubeconfig"):
        await connector.connect()
