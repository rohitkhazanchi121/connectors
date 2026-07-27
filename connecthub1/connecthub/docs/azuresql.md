# Azure SQL Database Connector

This module provides a robust and reusable implementation for interacting with Azure SQL / SQL Server. It supports synchronous and asynchronous operations, retry handling, query execution, and bulk inserts.

---
### Features

- **Sync and Async Support**: Dedicated `SyncAzureSQLClient` and `AsyncAzureSQLPool` connectors.
- **Authentication Modes**: Supports SQL password auth and Azure identity auth.
- **Connection Management**: Sync connector creates connections on demand; async connector uses a singleton pool.
- **Retry Mechanism**: Connection and query retries with exponential backoff.
- **Query Execution**: Supports direct SQL text and file-based SQL.
- **Bulk Insert**: Uses `fast_executemany` in sync mode and `executemany` in async mode.
- **Error Handling**: Raises and logs database and operational exceptions.
- **Tracing**: Tracing spans are added around execute and bulk-insert operations.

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

3. Ensure runtime dependencies are available (if not already managed by your environment):
   ```bash
   pip install pyodbc aioodbc azure-identity
   ```

4. Set up environment variables in a `.env` file:
   ```bash
   AZURE_SQL_DATABASE=your_database_name
   AZURE_SQL_USERNAME=your_username
   AZURE_SQL_PASSWORD=your_password
   AZURE_SQL_HOST=your_server.database.windows.net
   AZURE_SQL_PORT=1433
   ODBC_DRIVER=ODBC Driver 18 for SQL Server
   USE_AZURE_IDENTITY=false
   ```

Usage
1. Initialization

   **Synchronous connector**
   ```python
   from connecthub.azure_sql_sync import SyncAzureSQLClient

   azure_sql = SyncAzureSQLClient(sql_file_dir="/path/to/sql/files")
   ```

   **Asynchronous connector**
   ```python
   from connecthub.azure_sql_async import AsyncAzureSQLPool

   azure_sql_async = AsyncAzureSQLPool(sql_file_dir="/path/to/sql/files")
   ```

2. Synchronous Operations

   **a. Execute Query**
   ```python
   query = "UPDATE dbo.your_table SET value = ? WHERE id = ?"
   params = ("new_value", 1)
   azure_sql.sync_execute_query(query_or_filename=query, query_params=params)
   ```

   **b. Fetch Data**
   ```python
   rows = azure_sql.sync_execute_query(
       query_or_filename="SELECT id, value FROM dbo.your_table",
       query_params=(),
       fetch=True,
       fetch_mode="all",
   )
   print(rows)
   ```

   **c. Bulk Insert**
   ```python
   table_name = "dbo.your_table"
   columns = ["id", "value"]
   data = [(1, "one"), (2, "two")]
   azure_sql.sync_bulk_insert(table_name, columns, data)
   ```

3. Asynchronous Operations

   **a. Execute Query**
   ```python
   import asyncio

   async def async_query():
       query = "INSERT INTO dbo.your_table (id, value) VALUES (?, ?)"
       params = (1, "one")
       await azure_sql_async.async_execute_query(query_or_filename=query, query_params=params)

   asyncio.run(async_query())
   ```

   **b. Bulk Insert**
   ```python
   import asyncio

   async def async_bulk_insert():
       table_name = "dbo.your_table"
       columns = ["id", "value"]
       data = [(1, "one"), (2, "two")]
       await azure_sql_async.async_bulk_insert(table_name, columns, data)

   asyncio.run(async_bulk_insert())
   ```

----

### Methods
1. #### Connection Management
- `SyncAzureSQLClient.connect`: Opens a connection with retry logic.
- `AsyncAzureSQLPool._get_pool`: Initializes/reuses singleton async pool.
- `AsyncAzureSQLPool.close_pool`: Closes and resets async pool.

2. #### Query Execution
- `SyncAzureSQLClient.sync_execute_query`: Executes SQL in sync mode with optional fetch.
- `AsyncAzureSQLPool.async_execute_query`: Executes SQL in async mode and returns rows/columns for SELECT.

3. #### Bulk Insert
- `SyncAzureSQLClient.sync_bulk_insert`: Bulk insert using `fast_executemany`.
- `AsyncAzureSQLPool.async_bulk_insert`: Bulk insert using async `executemany`.

4. #### Shared Helpers
- `is_token_auth`: Checks whether an auth mode uses Azure SQL token authentication.
- `pack_azure_sql_token`: Packs an Azure access token for the ODBC `attrs_before` token format.
- `build_odbc_connection_string`: Builds the shared Azure SQL ODBC connection string from `DBConfig`.
- `build_sqlalchemy_azure_sql_url`: Builds the SQLAlchemy URL used by the SQLAlchemy connector wrappers.

These helper methods live in `connecthub/helpers/azure_sql.py`. They sync and async connectors (`connecthub/azure_sql_sync.py` and `connecthub/azure_sql_async.py`) and SQLAlchemy wrappers all build their connection string through `build_odbc_connection_string`, so Azure SQL connection-string and token behavior stays consistent across direct pyodbc/aioodbc usage and SQLAlchemy usage. The driver name in the resulting string uses literal spaces (e.g. `DRIVER={ODBC Driver 18 for SQL Server}`); SQLAlchemy applies its own URL encoding via `odbc_connect`, which pyodbc decodes back to the original string with spaces, so the same driver name works for both direct pyodbc and SQLAlchemy usage.

-----

### Authentication

Supported auth modes are controlled by `DBConfig`:
- `AuthMode.PASSWORD`: Uses `AZURE_SQL_USERNAME` and `AZURE_SQL_PASSWORD`.
- `AuthMode.AZURE_IDENTITY`: Uses `DefaultAzureCredential` and token scope `https://database.windows.net/.default`.

By default, mode is selected by:
- `USE_AZURE_IDENTITY=true` -> Azure identity mode
- `USE_AZURE_IDENTITY=false` -> Password mode

----

### Error Handling

The module raises and logs the following exceptions:
- `ValueError`: Invalid input parameters or configuration.
- `pyodbc.OperationalError`: Connection-level issues in sync connector.
- `pyodbc.DatabaseError`: Database operation failures in sync connector.
- `aioodbc.Error`: Async connector database errors.
- `Exception`: Unexpected runtime failures.

----

### Logging and Tracing
- Logging: Logs are generated for connection setup, retries, query execution, and failures.
- Tracing: Spans are provided for sync/async execute and bulk insert methods.

---

### Environment Variables

Common Azure SQL variables:
- `AZURE_SQL_DATABASE`: Database name.
- `AZURE_SQL_USERNAME`: Username for password mode.
- `AZURE_SQL_PASSWORD`: Password for password mode.
- `AZURE_SQL_HOST`: Hostname or SQL endpoint.
- `AZURE_SQL_PORT`: Port number (default 1433).
- `AZURE_SQL_TRUST_SERVER_CERTIFICATE`: The default is `True`.
- `ODBC_DRIVER`: ODBC driver name (default `ODBC Driver 18 for SQL Server`).

Authentication mode selector:
- `USE_AZURE_IDENTITY`: `true` to use Azure identity, otherwise password mode.

Optional Azure identity variables (environment-dependent):
- `AZURE_TENANT_ID`
- `AZURE_CLIENT_ID`
- `AZURE_CLIENT_SECRET`

----
### Testing
Run Azure SQL tests using pytest:
```bash
pytest connecthub/tests/azure_sql -v
```

Or run by category:
```bash
pytest connecthub/tests/azure_sql/connect -v
pytest connecthub/tests/azure_sql/sync -v
pytest connecthub/tests/azure_sql/async -v
```

----------
