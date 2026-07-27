# Eventhub Connector


## Installation

1. Clone the repository:
   ```bash
   git clone https://github.com/your-repo-name.git
   cd your-repo-name
   ```

2. Install dependencies:    
   ```bash 
   poetry install
   ```

3. Set up environment variables in a `.env` file:
    ```bash 
    AZURE_TENANT_ID=your_tenant_id
    AZURE_CLIENT_ID=your_client_id
    AZURE_CLIENT_SECRET=your_client_secret
    ```
----

### Usage
1. Initialization
Create an instance of the `EventHubReceiver` class:
    ```bash 
    from connecthub.eventhub import EventHubReceiver

    receiver = EventHubReceiver(
        consumer_group="your_consumer_group",
        eventhub_name="your_eventhub_name",
        checkpoint_store="your_checkpoint_store",
        eh_namespace="your_eventhub_namespace",
        connection_string="your_connection_string",
        connection_type="SP",  # Use "SP" for Service Principal or "CS" for connection string
        auth_timeout=60,
        retry_total=4,
        retry_backoff_factor=0.5
    )
    ```

2. Create Event Hub Consumer Client
To create the Event Hub consumer client:
    ```bash 
    client = receiver.create_eh_consumer_client()
    ```

3. Start Receiving Events

    To start receiving events, implement a callback function and use the `client` to receive events

----
### Methods
1. [`__init__`](connecthub/eventhub.py#L26)

    Initializes the [`EventHubReceiver`](connecthub/eventhub.py#L10) with the following parameters:

    - `consumer_group`: The name of the consumer group.
    - `eventhub_name`: The name of the Event Hub.
    - `checkpoint_store`: The checkpoint store for tracking progress.
    - `eh_namespace`: The namespace of the Event Hub (required for SP-based authentication).
    - `connection_string`: The connection string for the Event Hub (required for connection string-based authentication).
    - `auth_timeout`: Timeout for authentication (default: 60 seconds).
    - `retry_total`: Total number of retry attempts (default: 4).
    - `retry_backoff_factor`: Backoff factor for retries (default: 0.5).

2. [`create_eh_consumer_client`](connecthub/eventhub.py#L63)

    Creates an EventHubConsumerClient for receiving events. Supports both connection string-based and SP-based authentication.

----

### Error Handling
The `EventHubReceiver` class raises and logs the following exceptions:

- `EventHubError`: Raised for Event Hub-specific errors.
- `ConnectError`: Raised when Service Principal credentials are missing or invalid.
- `Exception`: Raised for unexpected errors during client creation.

----

### Environment Variables
The following environment variables are required for SP-based authentication:

- `AZURE_TENANT_ID`: The Azure Active Directory tenant ID.
- `AZURE_CLIENT_ID`: The client ID of the Azure Service Principal.
- `AZURE_CLIENT_SECRET`: The client secret of the Azure Service Principal.

---

### Logging
The `EventHubReceiver` class uses a logger to log important events and errors:

- Info Logs: Logs successful client creation.
- Error Logs: Logs errors during client creation and Event Hub operations.

---

### Testing
Run the test suite using pytest:

```bash
pytest tests/eventhub
```

# EventHubReceiver

The `EventHubReceiver` class provides a robust implementation for receiving events from an Azure Event Hub. It supports both connection string-based authentication and Service Principal (SP)-based authentication, allowing flexibility in connecting to the Event Hub.

---

## Features

- **Event Hub Integration**: Connects to Azure Event Hub to receive and process events in batches.
- **Flexible Authentication**:
  - Supports connection string-based authentication.
  - Supports Service Principal (SP)-based authentication using Azure credentials.
- **Checkpointing**: Uses a checkpoint store to track progress in event processing.
- **Retry Mechanism**: Configurable retry logic for handling transient errors.
- **Logging**: Comprehensive logging for connection creation, errors, and operations.



# Eventhub Blob Checkpoint 


`EventHubCheckpointStoreBlob` is a lightweight, production‑grade wrapper around Azure’s `BlobCheckpointStore` used specifically for Event Hub checkpointing. It simplifies configuration, logging, authentication, and testability while remaining fully compatible with AKS Workload Identity, Managed Identity, and local development environments.


### 1. Azure Event Hub Checkpointing
This class is a thin wrapper built **only** for Event Hub checkpointing.  
It is **not** a general-purpose blob client.

### 2. Environment‑First Configuration
If constructor arguments are not provided, fallback variables are used:

| Variable | Description |
|---------|-------------|
| `STORAGE_ACCOUNT` | Name of the storage account |
| `STORAGE_ACCOUNT_CONTAINER` | Blob container for checkpoint blobs |


## Constructor Signature

```python
EventHubCheckpointStoreBlob(
    account_name: str | None = None,
    container_name: str | None = None,
    credential=None,
)
```

### When arguments are omitted  
`account_name` ← `STORAGE_ACCOUNT`  
`container_name` ← `STORAGE_ACCOUNT_CONTAINER`  
`credential` ← `DefaultAzureCredential()`

---

## Example Usage

```python
from connecthub.eventhub.checkpoint import EventHubCheckpointStoreBlob
from connecthub.eventhub import EventHubReceiver

checkpoint_store = EventHubCheckpointStoreBlob()

receiver = EventHubReceiver(
    connection_string=eh_conn,
    eventhub_name="capstone-ingestion",
    consumer_group="$Default",
    checkpoint_store=checkpoint_store,
)
```

---

## Unit Testing with DI

```python
@patch("connecthub.eventhub.checkpoint.BlobCheckpointStore.__init__")
@patch("connecthub.eventhub.checkpoint.DefaultAzureCredential")
def test_checkpoint_store_init(mock_cred, mock_super, monkeypatch):
    monkeypatch.setenv("STORAGE_ACCOUNT", "acc")
    monkeypatch.setenv("STORAGE_ACCOUNT_CONTAINER", "c1")

    EventHubCheckpointStoreBlob()

    mock_super.assert_called_once()
    mock_cred.assert_called_once()
```

No network calls occur during construction, keeping tests fast and isolated.

---

## Notes

- This class should **not** be used for general Azure Blob operations.
- For general blob reading/writing, use `azure-storage-blob`’s `BlobServiceClient`.
