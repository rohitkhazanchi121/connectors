# Postgres Database Connector

This module provides a robust and reusable implementation for interacting with a PostgreSQL database. It supports both synchronous and asynchronous operations, including connection pooling, query execution, bulk inserts, and explicit connection lifecycle management.

---

## Features

* **Connection Pooling**: Efficient management of database connections using synchronous and asynchronous connection pools.
* **Explicit Connection Lifecycle**: Public APIs for cleanly shutting down shared connection pools.
* **Retry Mechanism**: Automatic retries for failed connections with exponential backoff.
* **Query Execution**: Execute SQL queries with support for parameterized queries and file-based queries.
* **Bulk Insert**: Perform high-performance bulk inserts using PostgreSQL's `COPY` command.
* **Error Handling**: Comprehensive error handling for database-related issues.
* **Tracing**: Integrated tracing for monitoring query execution and connection pool initialization.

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

3. Configure environment variables:

```bash
PG_DATABASE=your_database_name
PG_USERNAME=your_username
PG_PASSWORD=your_password
PG_HOST=your_host
PG_PORT=your_port
```

---

# Usage

## Synchronous Operations

```python
from connecthub.postgres_sync import SyncPostgres

postgres = SyncPostgres(sql_file_dir="/path/to/sql/files")
```

### Execute Query

```python
query = "UPDATE your_table SET column_name = %s WHERE id = %s"
params = ("new_value", 1)

postgres.sync_execute_query(
    query,
    query_params=params,
)
```

### Fetch Data

```python
query = "SELECT * FROM your_table WHERE id = %s"

rows = postgres.sync_execute_query(
    query,
    query_params=(1,),
    fetch=True,
    fetch_mode="all",
)
```

### Bulk Insert

```python
table_name = "your_table"
columns = ["column1", "column2", "column3"]

rows = [
    [1, "value1", "value2"],
    [2, "value3", "value4"],
]

postgres.sync_bulk_insert(
    table_name,
    columns,
    rows,
)
```

### Close the Connection Pool

```python
SyncPostgres.close()
```

---

## Asynchronous Operations

```python
import asyncio

from connecthub.postgres_async import AsyncPostgres

postgres = AsyncPostgres(sql_file_dir="/path/to/sql/files")
```

### Execute Query

```python
async def main():
    await postgres.async_execute_query(
        "INSERT INTO your_table (column1, column2) VALUES (%s, %s)",
        query_params=("value1", "value2"),
    )

asyncio.run(main())
```

### Bulk Insert

```python
async def main():
    await postgres.async_bulk_insert(
        "your_table",
        ["column1", "column2", "column3"],
        [
            [1, "value1", "value2"],
            [2, "value3", "value4"],
        ],
    )

asyncio.run(main())
```

### Close the Connection Pool

```python
await AsyncPostgres.close()
```

---

# Connection Lifecycle

`SyncPostgres` and `AsyncPostgres` maintain shared singleton connection pools.

Applications are responsible for closing these pools during shutdown or when they are no longer needed.

Calling `close()` is safe multiple times. If the pool has already been closed or was never initialized, the method simply returns.

### Example

```python
postgres = SyncPostgres()

# Execute queries...

SyncPostgres.close()
```

```python
postgres = AsyncPostgres()

# Execute queries...

await AsyncPostgres.close()
```

> **Note**
>
> `SyncPostgres.close_pool()` is deprecated and will be removed in a future release. Use `SyncPostgres.close()` instead.

---

# Methods

## Connection Management

* `initialize_sync_pool()` – Initializes the synchronous connection pool.
* `initialize_async_pool()` – Initializes the asynchronous connection pool.
* `SyncPostgres.close()` – Closes the shared synchronous connection pool.
* `AsyncPostgres.close()` – Closes the shared asynchronous connection pool.
* `connect()` – Establishes a direct database connection with retry logic.

## Query Execution

* `sync_execute_query()`
* `async_execute_query()`

## Bulk Insert

* `sync_bulk_insert()`
* `async_bulk_insert()`

---

# Error Handling

The module raises and logs the following exceptions:

* `ValueError` – Invalid input parameters.
* `psycopg.OperationalError` – Database connection failures.
* `psycopg.DatabaseError` – General database errors.
* `MemoryError` – Memory issues during bulk inserts.
* `Exception` – Unexpected errors.

---

# Logging and Tracing

* **Logging**: Logs are generated for connection initialization, query execution, retries, pool shutdown, and errors.
* **Tracing**: Integrated tracing using the project tracer for connection pool initialization and query execution.

---

# Environment Variables

The following environment variables are required:

| Variable      | Description              |
| ------------- | ------------------------ |
| `PG_DATABASE` | PostgreSQL database name |
| `PG_USERNAME` | Database username        |
| `PG_PASSWORD` | Database password        |
| `PG_HOST`     | Database host            |
| `PG_PORT`     | Database port            |

---

# Testing

Run the test suite:

```bash
pytest tests/postgres
```

When using fixtures, explicitly close the shared connection pools during teardown.

### Sync fixture

```python
@pytest.fixture
def postgres():
    db = SyncPostgres()
    yield db
    SyncPostgres.close()
```

### Async fixture

```python
@pytest.fixture
async def postgres():
    db = AsyncPostgres()
    yield db
    await AsyncPostgres.close()
```
