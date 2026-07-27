# Kubernetes Connector

This module provides an async connector for interacting with a Kubernetes cluster. It wraps `kubernetes_asyncio` and supports pod inspection, job pod UID lookups, and on-demand CronJob triggering.

---
### Features

- **Async-only**: Built on `kubernetes_asyncio` for non-blocking I/O.
- **Three auth modes**: `kubeconfig` (default, with in-cluster fallback), `in_cluster`, and `bearer_token`.
- **Config via Pydantic Settings**: `KubernetesConfig` reads from environment variables with validation.
- **Pod operations**: List pods in a namespace, fetch pod UIDs for a job.
- **CronJob triggering**: Manually instantiate a Job from a CronJob template and poll until completion.
- **Error Handling**: Raises `ApiException` for Kubernetes API errors; `RuntimeError`/`TimeoutError` for job lifecycle failures.

## Installation

1. Install dependencies:
   ```bash
   poetry install
   ```

2. Ensure runtime dependencies are available:
   ```bash
   pip install kubernetes_asyncio pydantic pydantic-settings
   ```

3. Set up environment variables in a `.env` file (all optional):
   ```bash
   K8S_AUTH_MODE=kubeconfig
   KUBECONFIG=/path/to/.kube/config
   K8S_CONTEXT=my-context
   K8S_NAMESPACE=default
   K8S_SERVER=https://k8s.example.com
   K8S_BEARER_TOKEN=your-bearer-token
   ```

## Usage

1. Initialization

   **Default (reads kubeconfig automatically)**
   ```python
   from connecthub.kubernetes import KubernetesConnector

   k8s = KubernetesConnector()
   await k8s.connect()
   ```

   **Explicit config**
   ```python
   from connecthub.kubernetes import KubernetesConnector, KubernetesConfig, K8sAuthMode
   from pydantic import SecretStr

   config = KubernetesConfig(
       auth_mode=K8sAuthMode.BEARER_TOKEN,
       server="https://k8s.example.com",
       bearer_token=SecretStr("my-token"),
       namespace="production",
   )
   k8s = KubernetesConnector(config)
   await k8s.connect()
   ```

2. Pod Operations

   **a. List pods in a namespace**
   ```python
   pods = await k8s.list_pods(namespace="default")
   for pod in pods.items:
       print(pod.metadata.name, pod.status.phase)
   ```

   **b. Get pod UIDs for a job**
   ```python
   pod_uids = await k8s.get_job_pod_uids("my-job", namespace="default")
   ```

3. CronJob Operations

   **Trigger a CronJob manually**
   ```python
   pod_uids = await k8s.trigger_cron_job(
       original_cron_job_name="my-cronjob",
       name="my-job-001",
       timeout_seconds=300,
       poll_interval=10,
   )
   ```
   Returns the list of pod UIDs once the job completes successfully.

4. Cleanup
   ```python
     await k8s.disconnect()
   ```

----

### Methods

1. #### Connection Management
- `KubernetesConnector.connect`: Loads kube config and initializes `CoreV1Api` and `BatchV1Api` clients based on the configured auth mode.
- `KubernetesConnector.disconnect`: Closes the underlying API client and clears references.

2. #### Pod Operations
- `KubernetesConnector.list_pods`: Lists pods in a namespace. Returns the raw `V1PodList` response.
- `KubernetesConnector.get_job_pod_uids`: Returns the list of pod UIDs created by a given job (`label_selector="job-name=<job_name>"`).

3. #### CronJob Operations
- `KubernetesConnector.trigger_cron_job`: Reads a CronJob template, creates a new `V1Job` from it (`restart_policy=Never`, `backoff_limit=0`), and polls `read_namespaced_job_status` until success, failure, or timeout.

-----

### Authentication

Auth mode is controlled by `KubernetesConfig.auth_mode` (or `K8S_AUTH_MODE`):

- `K8sAuthMode.KUBECONFIG` (default): Tries in-cluster config first; if that fails (i.e. not running inside a pod), falls back to reading `~/.kube/config` or the path in `KUBECONFIG`.
- `K8sAuthMode.IN_CLUSTER`: Uses the service account token mounted inside a running pod. Raises `RuntimeError` if not running inside a pod.
- `K8sAuthMode.BEARER_TOKEN`: Explicit API server URL + bearer token. Both `server` and `bearer_token` are required and validated at config construction.

----

### Error Handling

The module raises and logs the following exceptions:
- `ValueError` (from Pydantic `ValidationError`): Missing required fields for the chosen auth mode (e.g. `server` and `bearer_token` for `BEARER_TOKEN` mode).
- `RuntimeError`:
  - `IN_CLUSTER` auth attempted outside a pod.
  - CronJob-triggered job reports `failed > 0`.
- `TimeoutError`: CronJob-triggered job did not complete within `timeout_seconds`.
- `ApiException`: Any failure from the Kubernetes API (e.g. 403 Forbidden, 404 Not Found, 409 Conflict).

----

### Logging
- Logs are generated for auth mode selection, kubeconfig loading, pod discovery, job creation, and API failures.

---

### Environment Variables

All optional:
- `K8S_AUTH_MODE`: One of `kubeconfig`, `in_cluster`, `bearer_token` (default `kubeconfig`).
- `KUBECONFIG`: Path to kubeconfig file.
- `K8S_CONTEXT`: Context name within kubeconfig.
- `K8S_SERVER`: API server URL (required for `bearer_token` mode).
- `K8S_BEARER_TOKEN`: Bearer token (required for `bearer_token` mode).
- `K8S_NAMESPACE`: Default namespace for operations (default `default`).

----
### Testing
Run Kubernetes tests using pytest:
```bash
pytest connecthub/tests/kubernetes -v
```

Or by file:
```bash
pytest connecthub/tests/kubernetes/test_kubernetes_connect.py -v
pytest connecthub/tests/kubernetes/test_kubernetes_operations.py -v
```
