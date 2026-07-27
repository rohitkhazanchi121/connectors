import asyncio
import os
from unittest.mock import MagicMock, patch

import pytest

from connecthub.databricks_connect import Databricks

mock_env = {  # Mock environment variables
    "AZURE_TENANT_ID": "test-tenant",
    "AZURE_CLIENT_ID": "test-client",
    "AZURE_CLIENT_SECRET": "test-secret",
    "DB_SERVER_HOSTNAME": "test-host",
    "DB_HTTP_PATH": "test-path",
}


@pytest.fixture
@patch.dict(os.environ, mock_env)
def databricks_instance():
    db = Databricks()
    return db


@pytest.fixture
def mock_databricks_connection(mocker):
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mocker.patch.object(Databricks, "_get_connection", return_value=mock_conn)
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

    yield mock_conn, mock_cursor


def test_fetch_data_all(databricks_instance, mock_databricks_connection):
    mock_conn, mock_cursor = mock_databricks_connection
    mock_cursor.fetchall.return_value = [(1, "test")]

    db = databricks_instance
    result = asyncio.run(db.fetch_data("SELECT * FROM test;"))
    assert result == [(1, "test")]
    mock_cursor.execute.assert_called_once_with("SELECT * FROM test;", ())


def test_fetch_data_many(databricks_instance, mock_databricks_connection):
    mock_conn, mock_cursor = mock_databricks_connection
    mock_cursor.fetchmany.return_value = [(1, "row1"), (2, "row2")]

    db = databricks_instance
    result = asyncio.run(db.fetch_data("SELECT * FROM test;", fetch_mode="many", chunk_size=2))
    assert result == [(1, "row1"), (2, "row2")]
    mock_cursor.execute.assert_called_once_with("SELECT * FROM test;", ())


def test_fetch_data_one(databricks_instance, mock_databricks_connection):
    mock_conn, mock_cursor = mock_databricks_connection
    mock_cursor.fetchone.return_value = (1, "row1")

    db = databricks_instance
    result = asyncio.run(db.fetch_data("SELECT * FROM test;", fetch_mode="one", chunk_size=2))
    assert result == (1, "row1")
    mock_cursor.execute.assert_called_once_with("SELECT * FROM test;", ())


@pytest.mark.asyncio
async def test_fetch_many_queue(databricks_instance, mock_databricks_connection):
    mock_conn, mock_cursor = mock_databricks_connection
    mock_cursor.fetchmany.side_effect = [
        [(1, "row1"), (2, "row2")],
        [(3, "row3")],
        [],
    ]  # Simulating chunks

    db = databricks_instance

    async_queue = asyncio.Queue()

    await db.fetch_data(
        "SELECT * FROM test_table", fetch_mode="many_queue", chunk_size=2, async_queue=async_queue
    )

    # Validate queue contents
    queue_data = []
    while not async_queue.empty():
        item = await async_queue.get()
        queue_data.append(item)

    assert queue_data == [[(1, "row1"), (2, "row2")], [(3, "row3")], None]


@pytest.mark.asyncio
async def test_fetch_data_exception(databricks_instance, mock_databricks_connection, caplog):
    """Test fetch_data with an exception during execution"""
    db = databricks_instance
    mock_conn, mock_cursor = mock_databricks_connection
    mock_cursor.execute.side_effect = Exception("SQL execution error")

    with pytest.raises(Exception) as context:
        await db.fetch_data("SELECT * FROM test_table")

        # Verify error logging
        assert any("SQL execution error" in str(context.exception))
