import asyncio
from enum import StrEnum

from kubernetes_asyncio import client
from kubernetes_asyncio import config as k8s_config
from kubernetes_asyncio.client.exceptions import ApiException
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from connecthub.logger import get_logger

logger = get_logger()


class K8sAuthMode(StrEnum):
    KUBECONFIG = "kubeconfig"
    IN_CLUSTER = "in_cluster"
    BEARER_TOKEN = "bearer_token"


class KubernetesConfig(BaseSettings):
    """
    Optional:   K8S_AUTH_MODE (default kubeconfig), KUBECONFIG,
                K8S_CONTEXT, K8S_SERVER, K8S_NAMESPACE (default default),
                K8S_BEARER_TOKEN
    """

    auth_mode: K8sAuthMode = Field(default=K8sAuthMode.KUBECONFIG, validation_alias="K8S_AUTH_MODE")
    kubeconfig_path: str | None = Field(default=None, validation_alias="KUBECONFIG")
    context: str | None = Field(default=None, validation_alias="K8S_CONTEXT")
    server: str | None = Field(default=None, validation_alias="K8S_SERVER")
    bearer_token: SecretStr | None = Field(default=None, validation_alias="K8S_BEARER_TOKEN")
    verify_ssl: bool = Field(default=True)
    namespace: str = Field(default="default", validation_alias="K8S_NAMESPACE")

    model_config = SettingsConfigDict(env_ignore_empty=True, populate_by_name=True)

    @model_validator(mode="after")
    def validate_auth_fields(self) -> "KubernetesConfig":
        if self.auth_mode == K8sAuthMode.BEARER_TOKEN:
            if not self.server:
                raise ValueError("server is required for bearer_token auth mode")
            if not self.bearer_token:
                raise ValueError("bearer_token is required for bearer_token auth mode")
        return self


class KubernetesConnector:
    """
    Async connector for interacting with a Kubernetes cluster.

    Accepts an optional ``KubernetesConfig`` for explicit auth configuration.
    When no config is provided, defaults are read from environment variables
    and fall back to ``~/.kube/config``.

    Auth modes:
    - ``kubeconfig`` (default): tries in-cluster first, then reads kubeconfig
    - ``in_cluster``: uses the service account mounted inside a running pod
    - ``bearer_token``: explicit API server URL + bearer token

    Usage::

        # simplest — reads kubeconfig automatically
        k8s = KubernetesConnector()
        await k8s.connect()

        # explicit config
        k8s = KubernetesConnector(KubernetesConfig(
            auth_mode="bearer_token",
            server="https://k8s.example.com",
            bearer_token="<token>",
        ))
        await k8s.connect()

        pod_uids = await k8s.trigger_cron_job("my-cronjob", "my-job-001")
        await k8s.disconnect()
    """

    def __init__(self, config: KubernetesConfig | None = None):
        self.config = config or KubernetesConfig()
        self.api_client = None
        self.core_v1 = None
        self.batch_v1 = None

    async def connect(self) -> None:
        """Load kube config and initialize API clients."""
        try:
            if self.config.auth_mode == K8sAuthMode.IN_CLUSTER:
                try:
                    k8s_config.load_incluster_config()
                    logger.info("Kubernetes: loaded in-cluster config")
                except k8s_config.ConfigException as e:
                    raise RuntimeError("IN_CLUSTER auth failed — not running inside a pod.") from e

            elif self.config.auth_mode == K8sAuthMode.BEARER_TOKEN:
                configuration = client.Configuration()
                configuration.host = self.config.server
                configuration.verify_ssl = self.config.verify_ssl
                configuration.api_key = {
                    "authorization": f"Bearer {self.config.bearer_token.get_secret_value()}"
                }
                client.Configuration.set_default(configuration)
                logger.info("Kubernetes: configured with bearer token")

            else:  # KUBECONFIG — tries in-cluster first, falls back to kubeconfig file
                try:
                    k8s_config.load_incluster_config()
                    logger.info("Kubernetes: loaded in-cluster config")
                except k8s_config.ConfigException:
                    try:
                        await k8s_config.load_kube_config(
                            config_file=self.config.kubeconfig_path or None,
                            context=self.config.context or None,
                        )
                        logger.info("Kubernetes: loaded kubeconfig")
                    except Exception as e:
                        logger.error(f"Kubernetes: failed to load kubeconfig: {e}")
                        raise

            self.api_client = client.ApiClient()
            self.batch_v1 = client.BatchV1Api(self.api_client)
            self.core_v1 = client.CoreV1Api(self.api_client)

        except RuntimeError:
            raise
        except Exception as e:
            logger.error(f"Kubernetes: connect failed: {e}")
            raise

    async def disconnect(self) -> None:
        """Close the API client."""
        if self.api_client:
            await self.api_client.close()
            self.api_client = None
            self.core_v1 = None
            self.batch_v1 = None
            logger.info("Kubernetes: disconnected")

    # ------------------------------------------------------------------
    # Pod operations
    # ------------------------------------------------------------------

    async def list_pods(self, namespace: str = "default"):
        """List pods in a namespace. Returns the raw Kubernetes response."""
        if not self.core_v1:
            await self.connect()
        try:
            return await self.core_v1.list_namespaced_pod(namespace)
        except ApiException as e:
            logger.error(f"Kubernetes: failed to list pods in namespace '{namespace}': {e.reason}")
            raise

    async def get_job_pod_uids(self, job_name: str, namespace: str = "default") -> list[str]:
        """Return all pod UIDs created by *job_name*."""
        if not self.core_v1:
            await self.connect()

        try:
            pods = await self.core_v1.list_namespaced_pod(
                namespace=namespace,
                label_selector=f"job-name={job_name}",
            )
        except ApiException as e:
            logger.error(f"Kubernetes: failed to list pods for job '{job_name}': {e.reason}")
            raise

        pod_uids = []
        for pod in pods.items:
            logger.info(
                f"Found pod: {pod.metadata.name}  status={pod.status.phase}  uid={pod.metadata.uid}"
            )
            pod_uids.append(pod.metadata.uid)

        return pod_uids

    # ------------------------------------------------------------------
    # CronJob operations
    # ------------------------------------------------------------------

    async def trigger_cron_job(
        self,
        original_cron_job_name: str,
        name: str,
        timeout_seconds: int = 300,
        poll_interval: int = 10,
    ) -> list[str]:
        """
        Manually trigger a CronJob by creating a Job from its template.

        Waits for the job to succeed or fail (up to *timeout_seconds*).

        :returns: List of pod UIDs created by the job.
        :raises RuntimeError: If the job fails.
        :raises TimeoutError: If the job does not complete within *timeout_seconds*.
        """
        if not self.batch_v1:
            await self.connect()

        namespace = self.config.namespace

        try:
            cron_job = await self.batch_v1.read_namespaced_cron_job(
                original_cron_job_name, namespace
            )
        except ApiException as e:
            logger.error(
                f"Kubernetes: CronJob '{original_cron_job_name}' not found in namespace '{namespace}': {e.reason}"
            )
            raise

        job_template = cron_job.spec.job_template
        job_template.spec.template.spec.restart_policy = "Never"
        job_template.spec.backoff_limit = 0

        metadata = client.V1ObjectMeta(
            name=name,
            namespace=namespace,
            labels=job_template.metadata.labels,
            annotations={"cronjob.kubernetes.io/instantiate": "manual"},
        )

        job = client.V1Job(
            api_version="batch/v1",
            kind="Job",
            metadata=metadata,
            spec=job_template.spec,
        )

        try:
            await self.batch_v1.create_namespaced_job(namespace, job)
        except ApiException as e:
            logger.error(
                f"Kubernetes: failed to create job '{name}': {e.reason} (status {e.status})"
            )
            raise

        logger.info(
            f"Job {name} triggered from cronjob {original_cron_job_name}. Waiting for completion..."
        )

        loop = asyncio.get_running_loop()
        start_time = loop.time()

        while loop.time() - start_time < timeout_seconds:
            try:
                job_status = await self.batch_v1.read_namespaced_job_status(name, namespace)
            except ApiException as e:
                logger.error(f"Kubernetes: failed to read job status for '{name}': {e.reason}")
                raise

            if job_status.status.succeeded:
                logger.info(f"Job {name} succeeded.")
                return await self.get_job_pod_uids(name, namespace)

            if job_status.status.failed:
                raise RuntimeError(f"Job {name} failed.")

            await asyncio.sleep(poll_interval)

        raise TimeoutError(f"Job {name} timed out after {timeout_seconds} seconds.")
