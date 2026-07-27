# ConnectHub Package

## Table of Contents

1. [Documentation of Connectors](#1-documentation-of-connectors)
2. [Important Links](#2-important-links)
3. [How to Add `connecthub` Dependency to My Project](#3-how-to-add-connecthub-dependency-to-my-project)
4. [Azure DevOps Pipeline: Semantic Release](#4-azure-devops-pipeline-semantic-release)
5. [Local Installation](#5-local-installation)
6. [Breaking Change in 2.0.0](#6-breaking-change-in-200)
7. [Publishing New Versions via Commits and Merge](#7-publishing-new-versions-via-commits-and-merge)
8. [Contributing Guidelines](#8-contributing-guidelines)
9. [FAQ](#9-faq)

---

## 1. Documentation of Connectors

| Connector  | Docs                                          | Last Updated |
|------------|-----------------------------------------------|--------------|
| Postgres | [Link](connecthub/docs/postgres.md) | 2026-06-29 |
| Cosmos | [Link](connecthub/docs/cosmos.md) | 2026-05-21 |
| Databricks | [Link](connecthub/docs/databricks_connect.md) | 2026-07-02 |
| Eventhub | [Link](connecthub/docs/eventhub.md) | 2026-05-21 |
| MQTT | [Link](connecthub/docs/mqtt.md) | 2026-05-21 |
| GraphQL | [Link](connecthub/docs/graphql.md) | 2026-05-21 |
| AzureSQL | [Link](connecthub/docs/azuresql.md) | 2026-06-19 |
| SQLAlchemy | [Link](connecthub/docs/sqlalchemy.md) | 2026-07-02 |
| Kubernetes | [Link](connecthub/docs/kubernetes.md) | 2026-05-26 |
| Kafka Consumer| [Link](connecthub/docs/kafka_consumer.md) | 2026-06-02   |
  
---

## 2. Important Links

1. **Pipeline**:  
   [Azure Pipelines](https://dev.azure.com/GalileoDigital/DA%20-%20Core%20Technology/_build?definitionId=2053)  
2. **Feed**:  
   [Azure Artifacts Feed](https://dev.azure.com/GalileoDigital/DA%20-%20Core%20Technology/_artifacts/feed/Pro-opti)

---

## 3. How to Add `connecthub` Dependency to My Project

To install `connecthub` (imported as `connecthub.utilities`, `connecthub.postgres_async`,
`connecthub.logger`). It is a private package **not available on PyPI** — hosted on an internal
Azure Artifacts feed.

`connecthub` requires **Python `>=3.11,<3.14`** and exposes optional extras for each connector
type. Only install the extras your project needs.

### 3.1 Feed Details

| Field     | Value |
|-----------|-------|
| Feed name | `Pro-opti` |
| Feed URL  | `https://pkgs.dev.azure.com/GalileoDigital/_packaging/Pro-opti/pypi/simple/` |

### 3.2 Available Extras

| Extra        | Installs |
|--------------|----------|
| `postgres`   | `psycopg`, `sqlalchemy` |
| `azure-cosmos` | `azure-cosmos` |
| `azure-eventhub` | `azure-eventhub`, `azure-eventhub-checkpointstoreblob-aio`, `azure-identity` |
| `azure`      | Legacy compatibility alias for all Azure extras |
| `http`       | `aiohttp` |
| `data`       | `pandas` |
| `databricks` | `databricks-sql-connector`, `pandas`, `azure-identity` |
| `mssql`      | `aioodbc`, `pyodbc`, `pandas` |
| `mqtt`       | `paho-mqtt` |
| `kubernetes` | `kubernetes-asyncio` |
| `all`        | All of the above |

### 3.3 Adding to Your Project

1. Register the feed in `pyproject.toml`:

    ```toml
    [[tool.poetry.source]]
    name = "Pro-opti"
    url = "https://pkgs.dev.azure.com/GalileoDigital/_packaging/Pro-opti/pypi/simple/"
    priority = "supplemental"
    ```

2. Add the dependency with only the extras your project requires:

    ```toml
    [tool.poetry.dependencies]
    connecthub = {version = "<version>", source = "Pro-opti", extras = ["postgres", "azure-identity"]}
    ```

### 3.4 Authentication

#### 3.4.1 Azure Pipelines (CI/CD)

Uses `System.AccessToken` via `PipAuthenticate@1` to authenticate before `poetry install`:

```yaml
- task: PipAuthenticate@1
  inputs:
    artifactFeeds: 'Pro-opti'
    onlyAddExtraIndex: true
- script: |
    pip install poetry==2.2.1
    poetry config http-basic.Pro-opti poetry "$(System.AccessToken)"
    poetry install
```

#### 3.4.2 Docker Builds

For **CI/pipeline builds**, the pipeline passes these build args automatically (from `azure-pipelines.yaml`):

```yaml
Arguments: |
  --build-arg AZDO_ORG="$(azdoOrg)"
  --build-arg AZDO_TOKEN="$(azdoToken)"
  --build-arg AZDO_FEEDS="$(azdoFeeds)"
```

where `azdoOrg = $(System.CollectionUri)`, `azdoToken = $(System.AccessToken)`, and `azdoFeeds = Pro-opti`.

---

#### 3.4.3 Alternative: Install Directly from Git

Useful when testing a branch or before a feed release.

From the default branch:
```toml
connecthub = {git = "https://github.com/TeckResources/connecthub.git", extras = ["postgres", "azure-identity"]}
```

From a specific branch:
```toml
connecthub = {git = "https://github.com/TeckResources/connecthub.git", branch = "feat/my-feature", extras = ["postgres", "azure-identity"]}
```

From a specific tag or commit:
```toml
connecthub = {git = "https://github.com/TeckResources/connecthub.git", rev = "abc1234", extras = ["postgres", "azure-identity"]}
```

#### 3.4.4 Alternative: Local Editable Install

When developing `connecthub` and this project side-by-side:

```toml
connecthub = {path = "../connecthub", develop = true, extras = ["postgres", "azure-identity"]}
```

`develop = true` makes it an editable install — changes to the local `connecthub` source are
reflected immediately without reinstalling.

---

## 4. Azure DevOps Pipeline: Semantic Release

This project uses a shared pipeline template from
`TeckResources/EnterpriseApps-AzDoPipelineTemplates` for automated semantic versioning and release.

### 4.1 Template Reference

```yaml
resources:
  repositories:
  - repository: templates
    type: github
    endpoint: TeckResources
    name: TeckResources/EnterpriseApps-AzDoPipelineTemplates
    ref: refs/tags/v5
```

### 4.2 Enabling Semantic Release in Your Pipeline

```yaml
- template: 'Templates/EntApps.yml@templates'
  parameters:
    SemanticRelease:
      Enabled: true
      Credential: da-platform-semantic-release
```

The `da-platform-semantic-release` variable group must be linked to your pipeline in Azure DevOps. Reach out to the platform team if your project don't have access.
It holds the credentials (token/identity) the semantic release tooling uses to push tags and
publish release notes.

Sample project with semantic release enabled and connecthub installation reference:
https://github.com/TeckResources/pro-plant-opti-dataprep/blob/main/live_ingestion/pyproject.toml

---

## 5. Local Installation

1. Get the PAT (Personal Access Token) by following the instructions here:  
   https://learn.microsoft.com/en-us/azure/devops/organizations/accounts/use-personal-access-tokens-to-authenticate?view=azure-devops&tabs=Windows

2. Configure Poetry with your Azure DevOps credentials:

   ```bash
   poetry config http-basic.Pro-opti <USERNAME> <PAT>
   poetry install
   ```

---

## 6. Breaking Change in 2.0.0

All installation methods have been updated starting from version **2.0.0** of `connecthub`.

Dependencies are now modular and installed via **extras**, allowing you to install only what you need.

### 6.1 Installation

#### 6.1.1 Using pip (recommended for consumers)

##### Minimal install
```bash
pip install connecthub
```

##### Postgres support
```bash
pip install connecthub[postgres]
```

##### Azure identity support
```bash
pip install connecthub[azure-identity]
```

Azure Monitor observability support is included in the base installation because all connectors use the common logger.

##### Azure Event Hub support
```bash
pip install connecthub[azure-eventhub]
```

##### Azure Cosmos DB support
```bash
pip install connecthub[azure-cosmos]
```

##### Legacy full Azure stack alias
```bash
pip install connecthub[azure]
```

##### Databricks + data processing
```bash
pip install connecthub[databricks,data]
```

##### Data processing only (pandas)
```bash
pip install connecthub[data]
```

##### Full installation (all features)
```bash
pip install connecthub[all]
```

#### 6.1.2 Using Poetry (for development)

Install with selected extras:

```bash
poetry install --extras "postgres azure-identity"
```

```bash
poetry install --extras "azure-eventhub"
```

---

## 7. Publishing New Versions via Commits and Merge

This repository uses a commit-based versioning strategy in line with semantic versioning. New versions of the package are automatically published when specific types of commits are merged into the default branch (ie. main).

### 7.1 Commit Message Guidelines

Use conventional commit messages to indicate the type of change:

```bash
feat: Introduces a new feature (bumps the minor version)
fix: Fixes a bug (bumps the patch version)
perf: Performance improvements (bumps the patch version)
feat!: Introduces an incompatible API change (bumps the major version)
```

### 7.2 Linting and Formatting

##### Run Ruff linting

```bash
poetry run ruff check .
```

##### Auto-fix Ruff issues

```bash
poetry run ruff check . --fix
```

##### Run Ruff formatting

```bash
poetry run ruff format .
```

##### Check formatting only

```bash
poetry run ruff format . --check
```

### 7.3 How It Works

A version bump is triggered based on commit messages when a pull request is merged into the default branch.
A new version is automatically calculated and tagged (e.g., v1.2.0).
The package is built and published to Azure DevOps Artifacts via CI/CD.

### 7.4 Publishing Notes

1. Do not manually bump versions in pyproject.toml.
2. Use PR merges instead of direct pushes to trigger the automated release pipeline.
3. Use granular commits and descriptive messages to maintain clear release notes.
4. Commit lock files by running poetry check --lock to ensure the lock file is up to date with the pyproject.toml.

---

## 8. Contributing Guidelines

Thank you for considering contributing to this project! We follow a structured process to ensure smooth collaboration.

### 8.1 Create an Issue

Before submitting a pull request, **please create an issue** describing your bug report, feature request, or proposal.

- Provide as much detail as possible.
- Label the issue appropriately (e.g., `bug`, `enhancement`, `question`).
- Wait for a maintainer to acknowledge and comment on the issue.

This ensures your effort aligns with the project goals and avoids redundant work.

### 8.2 Acknowledgement

Once a maintainer has reviewed your issue and provided feedback or a go-ahead, you're welcome to proceed.

We appreciate the time and effort of all contributors—thank you for helping improve this project!

### 8.3 Bring Your Own PR

Ready to contribute?

- Fork the repository or clone it.
- Create a new branch from `main`.
- Implement your changes.
- Ensure your code is tested and linted.
- Submit a pull request referencing the original issue.

#### Referencing the Issue

In your pull request description, please **reference the related issue using GitHub syntax**, such as:

```
Fixes #123
Closes #123
Resolves #123
```

This helps link the pull request to the issue and provides better traceability during the review process.

We'll review your PR and provide feedback as needed. Merged contributions will be credited in release notes.

---

## 9. FAQ

### Q1: I see this error when pushing:

```
remote: - Commit message must start with a matching pattern:
  ^(feat|fix|chore|docs|style|refactor|perf|test|build|ci|revert|merge)(\([\w-]+\))?: .+
remote:   Found 1 violation:
```

### A1:

That means one of your commits doesn't use a valid Conventional Commit header. Make sure every commit message matches the regex above (e.g. `feat: add new feature`, `docs: update README`, `fix(scope): correct bug`, etc.), then rebase/amend and force-push to fix it. The above that the push is rejected it means there is a violation in the set pattern, which expects the conventional commit messages to be set always in the commit messages.
