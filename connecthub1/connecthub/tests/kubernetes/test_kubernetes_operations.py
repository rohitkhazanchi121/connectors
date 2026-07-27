from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from kubernetes_asyncio.client.exceptions import ApiException

from connecthub.kubernetes import KubernetesConfig, KubernetesConnector


def _connected_connector():
    connector = KubernetesConnector()
    connector.core_v1 = AsyncMock()
    connector.batch_v1 = AsyncMock()
    connector.api_client = MagicMock()
    return connector


def _make_pod(name="pod-1", phase="Running", uid="uid-1"):
    pod = MagicMock()
    pod.metadata.name = name
    pod.metadata.uid = uid
    pod.status.phase = phase
    return pod


# ------------------------------------------------------------------
# list_pods
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_pods_calls_api():
    connector = _connected_connector()
    connector.core_v1.list_namespaced_pod.return_value = MagicMock()

    await connector.list_pods(namespace="production")

    connector.core_v1.list_namespaced_pod.assert_called_once_with("production")


@pytest.mark.asyncio
@patch("connecthub.kubernetes.k8s_config")
@patch("connecthub.kubernetes.client")
async def test_list_pods_auto_connects(mock_client, mock_k8s_config):
    mock_k8s_config.load_kube_config = AsyncMock()
    mock_core = AsyncMock()
    mock_core.list_namespaced_pod.return_value = MagicMock()
    mock_client.ApiClient.return_value = MagicMock()
    mock_client.CoreV1Api.return_value = mock_core
    mock_client.BatchV1Api.return_value = AsyncMock()

    connector = KubernetesConnector()
    await connector.list_pods()

    mock_core.list_namespaced_pod.assert_called_once()


# ------------------------------------------------------------------
# get_job_pod_uids
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_job_pod_uids_returns_uids():
    connector = _connected_connector()
    pods = MagicMock()
    pods.items = [_make_pod("pod-a", uid="uid-a"), _make_pod("pod-b", uid="uid-b")]
    connector.core_v1.list_namespaced_pod.return_value = pods

    result = await connector.get_job_pod_uids("my-job", namespace="default")

    assert result == ["uid-a", "uid-b"]
    connector.core_v1.list_namespaced_pod.assert_called_once_with(
        namespace="default", label_selector="job-name=my-job"
    )


@pytest.mark.asyncio
async def test_get_job_pod_uids_returns_empty_when_no_pods():
    connector = _connected_connector()
    pods = MagicMock()
    pods.items = []
    connector.core_v1.list_namespaced_pod.return_value = pods

    result = await connector.get_job_pod_uids("my-job")

    assert result == []


# ------------------------------------------------------------------
# trigger_cron_job
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_trigger_cron_job_returns_pod_uids_on_success():
    connector = _connected_connector()

    cron_job = MagicMock()
    cron_job.spec.job_template.metadata.labels = {"app": "test"}
    cron_job.spec.job_template.spec.template.spec.restart_policy = "OnFailure"
    cron_job.spec.job_template.spec.backoff_limit = 3
    connector.batch_v1.read_namespaced_cron_job.return_value = cron_job
    connector.batch_v1.create_namespaced_job.return_value = MagicMock()

    succeeded_status = MagicMock()
    succeeded_status.status.succeeded = 1
    succeeded_status.status.failed = None
    connector.batch_v1.read_namespaced_job_status.return_value = succeeded_status

    pods = MagicMock()
    pods.items = [_make_pod("job-pod-1", uid="uid-abc")]
    connector.core_v1.list_namespaced_pod.return_value = pods

    result = await connector.trigger_cron_job("my-cronjob", "my-job-001")

    assert result == ["uid-abc"]
    assert cron_job.spec.job_template.spec.template.spec.restart_policy == "Never"
    assert cron_job.spec.job_template.spec.backoff_limit == 0


@pytest.mark.asyncio
async def test_trigger_cron_job_raises_on_failure():
    connector = _connected_connector()

    cron_job = MagicMock()
    cron_job.spec.job_template.metadata.labels = {}
    connector.batch_v1.read_namespaced_cron_job.return_value = cron_job
    connector.batch_v1.create_namespaced_job.return_value = MagicMock()

    failed_status = MagicMock()
    failed_status.status.succeeded = None
    failed_status.status.failed = 1
    connector.batch_v1.read_namespaced_job_status.return_value = failed_status

    with pytest.raises(RuntimeError, match="failed"):
        await connector.trigger_cron_job("my-cronjob", "my-job-001")


@pytest.mark.asyncio
async def test_trigger_cron_job_raises_on_timeout():
    connector = _connected_connector()

    cron_job = MagicMock()
    cron_job.spec.job_template.metadata.labels = {}
    connector.batch_v1.read_namespaced_cron_job.return_value = cron_job
    connector.batch_v1.create_namespaced_job.return_value = MagicMock()

    pending_status = MagicMock()
    pending_status.status.succeeded = None
    pending_status.status.failed = None
    connector.batch_v1.read_namespaced_job_status.return_value = pending_status

    with pytest.raises(TimeoutError, match="timed out"):
        await connector.trigger_cron_job(
            "my-cronjob", "my-job-001", timeout_seconds=0, poll_interval=0
        )


# ------------------------------------------------------------------
# ApiException handling
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_pods_raises_on_api_exception():
    connector = _connected_connector()
    connector.core_v1.list_namespaced_pod.side_effect = ApiException(status=403, reason="Forbidden")

    with pytest.raises(ApiException):
        await connector.list_pods(namespace="default")


@pytest.mark.asyncio
async def test_get_job_pod_uids_raises_on_api_exception():
    connector = _connected_connector()
    connector.core_v1.list_namespaced_pod.side_effect = ApiException(status=403, reason="Forbidden")

    with pytest.raises(ApiException):
        await connector.get_job_pod_uids("my-job", namespace="default")


@pytest.mark.asyncio
async def test_trigger_cron_job_raises_when_cronjob_not_found():
    connector = _connected_connector()
    connector.batch_v1.read_namespaced_cron_job.side_effect = ApiException(
        status=404, reason="Not Found"
    )

    with pytest.raises(ApiException):
        await connector.trigger_cron_job("missing-cronjob", "my-job-001")


@pytest.mark.asyncio
async def test_trigger_cron_job_raises_when_job_already_exists():
    connector = _connected_connector()

    cron_job = MagicMock()
    cron_job.spec.job_template.metadata.labels = {}
    connector.batch_v1.read_namespaced_cron_job.return_value = cron_job
    connector.batch_v1.create_namespaced_job.side_effect = ApiException(
        status=409, reason="Conflict"
    )

    with pytest.raises(ApiException):
        await connector.trigger_cron_job("my-cronjob", "my-job-001")


@pytest.mark.asyncio
async def test_trigger_cron_job_raises_when_status_poll_fails():
    connector = _connected_connector()

    cron_job = MagicMock()
    cron_job.spec.job_template.metadata.labels = {}
    connector.batch_v1.read_namespaced_cron_job.return_value = cron_job
    connector.batch_v1.create_namespaced_job.return_value = MagicMock()
    connector.batch_v1.read_namespaced_job_status.side_effect = ApiException(
        status=500, reason="Internal Server Error"
    )

    with pytest.raises(ApiException):
        await connector.trigger_cron_job("my-cronjob", "my-job-001")


# ------------------------------------------------------------------
# Namespace resolution
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_trigger_cron_job_uses_config_namespace():
    connector = _connected_connector()
    connector.config = KubernetesConfig(namespace="staging")

    cron_job = MagicMock()
    cron_job.spec.job_template.metadata.labels = {}
    connector.batch_v1.read_namespaced_cron_job.return_value = cron_job
    connector.batch_v1.create_namespaced_job.return_value = MagicMock()

    succeeded_status = MagicMock()
    succeeded_status.status.succeeded = 1
    succeeded_status.status.failed = None
    connector.batch_v1.read_namespaced_job_status.return_value = succeeded_status

    pods = MagicMock()
    pods.items = []
    connector.core_v1.list_namespaced_pod.return_value = pods

    await connector.trigger_cron_job("my-cronjob", "my-job-001")

    connector.batch_v1.read_namespaced_cron_job.assert_called_once_with("my-cronjob", "staging")
    connector.batch_v1.create_namespaced_job.assert_called_once()
    call_namespace, _ = connector.batch_v1.create_namespaced_job.call_args[0]
    assert call_namespace == "staging"
