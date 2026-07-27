# SQLAlchemy Database Connector

This module provides reusable SQLAlchemy wrappers for interacting with PostgreSQL, Azure SQL / SQL Server, and Databricks databases. It supports synchronous and asynchronous operations, including connection management, query execution, and ORM workflows.

---
### Features

- **Postgres, Azure SQL, and Databricks Support**: Uses `DBDriver.POSTGRES` by default, supports Azure SQL / SQL Server with `DBDriver.AZURE_SQL`, and supports Databricks with `DBDriver.DATABRICKS` on the synchronous SQLAlchemy connector.
- **Connection Pooling**: Efficient management of database connections using synchronous and asynchronous connection pools.
- **Retry Mechanism**: Automatic retries for failed connections with exponential backoff.
- **ORM Support**: Supports Python objects for tables and columns for cleaner and easier to maintain code.
- **Sync/Async Support**: Two independent classes for sync and async operations with similar structures.
- **Built-in Azure Workload Identity token retrieval and caching**: Retrieves, caches and renews auth token when Azure identity authentication is used.
- **Error Handling**: Comprehensive error handling for database-related issues.
- **Tracing**: Integrated tracing for monitoring query execution and connection pool initialization.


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

    To install SQLAlchemy support across Postgres, Azure SQL, and Databricks, use the `sqlalchemy-connections` extra.

    ```bash
    poetry install --extras "sqlalchemy-connections"
    ```

3. Set up environment variables in a .env file:

    ```bash
    PG_DATABASE=your_database_name
    PG_USERNAME=your_username
    PG_PASSWORD=your_password
    PG_HOST=your_host
    PG_PORT=your_port
    ```

Usage
1. Initialization
    Create a Postgres instance of the SyncSQLAlchemy class:
    ```python
    from connecthub.sqlalchemy_sync import SyncSQLAlchemy

    engine = SyncSQLAlchemy() 
    engine = SyncSQLAlchemy(host='localhost', port=5432) # can also override connection config in arguments
    ```
    
    Create a Postgres instance of the ASyncSQLAlchemy class:
    ```python
    from connecthub.sqlalchemy_async import ASyncSQLAlchemy
    engine = ASyncSQLAlchemy() 
    engine = ASyncSQLAlchemy(host='localhost', port=5432) # can also override connection config in arguments
    ```

    Create Azure SQL / SQL Server instances by setting `driver=DBDriver.AZURE_SQL`:
    ```python
    from connecthub.helpers.dbconfig import DBDriver
    from connecthub.sqlalchemy_sync import SyncSQLAlchemy
    from connecthub.sqlalchemy_async import ASyncSQLAlchemy

    sync_engine = SyncSQLAlchemy(driver=DBDriver.AZURE_SQL)
    async_engine = ASyncSQLAlchemy(driver=DBDriver.AZURE_SQL)
    ```
# Option to pass kwargs directly when constructing SQLAlchemy
s = SyncSQLAlchemy(
    driver=DBDriver.AZURE_SQL,
    host="my-azuresql.database.windows.net",
    dbname="mydb",
    user="dbuser",
    password="s3cr3t",
    sqlalchemy_engine_kwargs={
        # override default pool_recycle
        "pool_recycle": 600,
        # driver-level connect args (pyodbc / ODBC examples)
        "connect_args": {"timeout": 30},
        # any other SQLAlchemy engine kwargs (e.g., echo for debugging)
        "echo": False,
    },
)
    Azure SQL configuration can be supplied through `AZURE_SQL_*` environment variables or explicit constructor overrides. For managed identity or workload identity authentication, use `AuthMode.AZURE_IDENTITY` or `AuthMode.AZURE_FEDERATED_IDENTITY`.

### Recommended: Creator / Pool pattern flags

When the project supplies DBAPI connections to SQLAlchemy using the psycopg pool `creator`/`async_creator` pattern
(the repository's default for Postgres), avoid embedding credentials in the engine URL. Use the `DBConfig` helper
to build a Postgres `URL` without credentials and pass it to `create_engine` / `create_async_engine`.

Example:

```python
# Build a URL without credentials (safe for creator/async_creator)
url = db_config.get_sqlalchemy_postgres_url(include_credentials=False)

# Sync engine (creator borrows connections from the repo pool)
engine = create_engine(url, poolclass=NullPool, creator=my_pool_creator)

# Async engine (async_creator borrows connections from the repo async pool)
async_engine = create_async_engine(url, poolclass=NullPool, async_creator=my_async_pool_creator)
```

Why: the pool itself handles authentication (passwords or AAD tokens) when it opens connections. Omitting credentials
from the engine avoids leaking secrets into engine metadata and aligns with the `creator` pooling pattern used across this repo.

    Create a Databricks engine by setting `driver=DBDriver.DATABRICKS`:
    ```python
    from connecthub.helpers.dbconfig import DBDriver
    from connecthub.sqlalchemy_sync import SyncSQLAlchemy

    engine = SyncSQLAlchemy(driver=DBDriver.DATABRICKS).get_sync_engine()
    ```

    Databricks uses the same Azure service principal configuration as the raw Databricks connector:
    ```bash
    AZURE_TENANT_ID=your_tenant_id
    AZURE_CLIENT_ID=your_client_id
    AZURE_CLIENT_SECRET=your_client_secret
    DB_SERVER_HOSTNAME=your_databricks_server_hostname
    DB_HTTP_PATH=your_databricks_http_path
    DATABRICKS_CATALOG=main
    DATABRICKS_SCHEMA=default
    ```

    Databricks support is synchronous only. This matches pandas `DataFrame.to_sql()` and `read_sql()` usage through SQLAlchemy.

2. Non-ORM use
    SQLAlchemy engine can be used to execute regular SQL queries
    ```python
    with engine.get_sync_session() as session:
        result = session.execute(text("SELECT 'hello world'"))
        print(result.all())
    ```

    Write a pandas DataFrame to Databricks SQL:
    ```python
    from connecthub.helpers.dbconfig import DBDriver
    from connecthub.sqlalchemy_sync import SyncSQLAlchemy

    engine = SyncSQLAlchemy(driver=DBDriver.DATABRICKS).get_sync_engine()

    with engine.connect() as conn:
        df.to_sql("target_table", conn, if_exists="append", index=False)
    ```

3. Build ORM classes
    Build one class per table that you want to intereact with
    ```python
    from sqlalchemy import UUID, Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
    from sqlalchemy.orm import Mapped, mapped_column, relationship, DeclarativeBase

    class Base(DeclarativeBase):
        pass

    class MyTable(Base):
        """class for my table."""
        __tablename__ = "my_table"
        my_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
        column1 = Column(String, nullable=False)
        column2 = Column(Boolean)
        column3: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))
        column4: Mapped[str] = mapped_column(String, nullable=False)
        def __repr__(self):
            return f"Row(id={self.my_id!r})"
    ```

4. Synchronous Operations

    **a. Fetch Data**
    ```python
    session = engine.get_sync_session()
    stmt = select(MyTable.my_id, MyTable.column1).where(
        MyTable.column4 == "something", MyTable.column2.is_(True)
    )
    result = session.execute(stmt)
    print(result.all())
    ```

    **b. Insert Data**
    ```python
    with engine.get_sync_session() as session:
        row1 = (
            my_id=uuid.UUID(),
            column1='something',
            column2=False,
            column4='something'
        )
        row2 = (
            my_id=uuid.UUID(),
            column1='something else',
            column4='something else'
        )
        session.add_all([row1, row2])
        session.commit()
    ```

    **c. Update or Delete**
    ```python
    with engine.get_sync_session() as session:
        # Retrieve the user object first
        # Use .scalar_one() to ensure exactly one result is returned or an exception is raised
        row_to_update = session.scalar(select(MyTable).filter_by(column1="something"))

        # Modify attributes
        if row_to_update:
            row_to_update.column3 = now()
            session.commit() # Commit the change

        # Deleting an object
        row_to_delete = session.scalar(select(MyTable).filter_by(column1="something else"))
        if row_to_delete:
            session.delete(row_to_delete)
            session.commit() # Commit the deletion
    ```

3. Asynchronous Operations

    **a. Fetch Data**
    ```python
    session = engine.get_async_session()
    stmt = select(MyTable.my_id, MyTable.column1).where(
        MyTable.column4 == "something", MyTable.column2.is_(True)
    )
    result = await session.execute(stmt)
    print(result.all())
    ```

    **b. Insert Data**
    ```python
    async with get_async_session() as session:
        row1 = (
            my_id=uuid.UUID(),
            column1='something',
            column2=False,
            column4='something'
        )
        row2 = (
            my_id=uuid.UUID(),
            column1='something else',
            column4='something else'
        )
        await session.add_all([row1, row2])
        await session.commit()
    ```

    **c. Update or Delete**
    ```python
    async with get_async_session() as session:
        # Retrieve the user object first
        # Use .scalar_one() to ensure exactly one result is returned or an exception is raised
        row_to_update = await session.scalar(select(MyTable).filter_by(column1="something"))

        # Modify attributes
        if row_to_update:
            row_to_update.column3 = now()
            await session.commit() # Commit the change

        # Deleting an object
        row_to_delete = await session.scalar(select(MyTable).filter_by(column1="something else"))
        if row_to_delete:
            await session.delete(row_to_delete)
            await session.commit() # Commit the deletion
    ```
----

### Methods
1. #### Connection Management
- `initialize_sync_pool`: Initializes a synchronous connection pool.
- `initialize_async_pool`: Initializes an asynchronous connection pool.
- `get_sync_engine`: Gets a synchronous SQLAlchemy engine.
- `get_async_engine`: Gets an asynchronous SQLAlchemy engine.

2. #### Get session
- `get_sync_session`: Get a sync session instance
- `get_async_session`: Get an async session factory instance

-----

### Error Handling

The module raises and logs the following exceptions:
ValueError: Raised for invalid input parameters.
- `psycopg.OperationalError`: Raised for database connection issues.
- `psycopg.DatabaseError`: Raised for general database-related errors.
- `MemoryError`: Raised for memory issues during bulk inserts.
- `Exception`: Raised for unexpected errors.

----

### Logging and Tracing
- Logging: Logs are generated for all major operations, including connection initialization, query execution, and error handling.
- Tracing: Integrated tracing using the tracer utility for monitoring query execution and connection pool initialization.

---

### Environment Variables
The following environment variables are used for database configuration.

#### Postgres

- `PG_DATABASE`: Name of the PostgreSQL database.
- `PG_USERNAME`: Username for the database.
- `PG_PASSWORD`: Password for the database.
- `PG_HOST`: Hostname or IP address of the database server.
- `PG_PORT`: Port number for the database server.

#### Azure SQL / SQL Server

- `AZURE_SQL_DATABASE`: Name of the Azure SQL database.
- `AZURE_SQL_USERNAME`: Username for password authentication.
- `AZURE_SQL_PASSWORD`: Password for password authentication.
- `AZURE_SQL_HOST`: Hostname or SQL endpoint.
- `AZURE_SQL_PORT`: Port number for the database server.
- `ODBC_DRIVER`: ODBC driver name, such as `ODBC Driver 18 for SQL Server`.
- `USE_AZURE_IDENTITY`: Set to `true` to use Azure managed identity authentication.
- `USE_AZURE_FEDERATED_IDENTITY`: Set to `true` to use Azure workload/federated identity authentication.

----
### Testing
Run the test suite using pytest:
```bash
pytest tests/postgres
```

----------
