# Databricks SQL Connector

# Databricks Class

The `Databricks` class provides a robust implementation for querying unity catalog through the databricks sql connector.
It supports Service Principal (SP)-based authentication.
---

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
    DB_SERVER_HOSTNAME=your databricks server hostname
    DB_HTTP_PATH=your databricks http path
    DEBUG_LOG=True or False(default), if log level needs to be set as debug, especially for local testing
    ```
----

### Usage
1. Initialization
Create an instance of the `Databricks` class:
    ```bash 
    from connecthub.databricks_connect import Databricks
    db_client = Databricks() # Databricks(server_hostname, http_path) if you want to pass them directly instead of env variables
    ```

2. Run Query and Fetch data from Databricks SQL Connector
    Fetching and processing/writing the output of the databricks query are Async processes which uses queue as a buffer between fetching and writing.
    ```bash 
    fetch_task = Databricks().fetch_data(
        query_or_filename=query, 
        query_params=params,
        fetch_mode="many_queue", 
        chunk_size=chunk_size, 
        async_queue=queue
    )
    write_task = parallel_write(queue, table_name, fields, async_pool, assigned_day, semaphore)
    await asyncio.gather(fetch_task, write_task)
    ```

----
### Methods
1. [`__init__`](connecthub/databricks_connect.py#L18)

    Initializes the [`Databricks`](connecthub/databricks_connect.py#L18) with the following parameters:

    - `server_hostname`: The hostname of the databricks server.
    - `http_path`: The http path of the databricks server.

2. [`fetch_data`](connecthub/databricks_connect.py#L125)

    Runs the query on using databricks sql connector and adds data into queue for further processing.

----

### Logging
The `Databricks` class uses a logger to log important events and errors:

- Info Logs: Logs successful client creation.
- Error Logs: Logs errors during client creation and Event Hub operations.

---

### Testing
Run the test suite using pytest:

```bash
pytest tests/databricks
```
