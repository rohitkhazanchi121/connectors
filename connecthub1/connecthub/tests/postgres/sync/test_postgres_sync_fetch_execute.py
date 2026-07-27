from unittest.mock import MagicMock

import psycopg
import pytest
from psycopg_pool import ConnectionPool

from connecthub.postgres_sync import SyncPostgres


@pytest.fixture
def postgres(monkeypatch):
    monkeypatch.setenv("PG_DATABASE", "test_db")
    monkeypatch.setenv("PG_USERNAME", "test_username")
    monkeypatch.setenv("PG_HOST", "test_host")
    monkeypatch.setenv("PG_PORT", "5432")
    monkeypatch.setenv("PG_PASSWORD", "test_password")
    return SyncPostgres()


def test_init(postgres):
    assert postgres.db_config.dbname == "test_db"
    assert postgres.db_config.user == "test_username"
    assert postgres.db_config.host == "test_host"
    assert postgres.db_config.port == 5432


def test_get_sync_pool_existing(mocker, postgres):
    mock_pool = mocker.MagicMock(spec=ConnectionPool)
    mocker.patch.object(postgres, "initialize_sync_pool", return_value=mock_pool)
    pool = postgres._get_sync_pool()
    assert pool == mock_pool


def test_sync_reconnect_failed(mocker, caplog):
    with caplog.at_level("CRITICAL"):
        SyncPostgres.sync_reconnect_failed(MagicMock(), 60)
        assert any(
            "Couldnt get synchronous connection to database despite retries and reached RECONNECT_TIMEOUT: 60s"
            in message
            for message in caplog.text.split("\n")
        ), "Expected Error not found in logs"


def test_fetch_data_success(mocker, postgres, mock_sync_connection_pool):
    mock_pool, mock_conn, mock_cursor, mock_copy = mock_sync_connection_pool
    mock_cursor.fetchall.return_value = []

    mocker.patch.object(postgres, "_get_sync_pool", return_value=mock_pool)
    result = postgres.sync_execute_query(
        query_or_filename="SELECT * FROM table",
        query_params=(),
        fetch=True,
        fetch_mode="all",
    )
    assert result == []


def test_fetch_data_success_with_file(mocker, postgres, mock_sync_connection_pool):
    mock_pool, mock_conn, mock_cursor, mock_copy = mock_sync_connection_pool
    mock_cursor.fetchall.return_value = []

    mocker.patch.object(postgres, "_get_sync_pool", return_value=mock_pool)
    mocker.patch.object(postgres.utilities, "read_file", return_value="SELECT id, value from test")
    result = postgres.sync_execute_query(
        query_or_filename="query.sql", query_params=(), is_file=True, fetch=True, fetch_mode="all"
    )
    assert result == []
    mock_cursor.execute.assert_called_once_with("SELECT id, value from test", ())


def test_fetch_data_success_with_header(mocker, postgres, mock_sync_connection_pool):
    mock_pool, mock_conn, mock_cursor, mock_copy = mock_sync_connection_pool

    mock_cursor.fetchall.return_value = [(1, 2), (3, 4)]
    mock_cursor.description = [("id",), ("values",)]

    mocker.patch.object(postgres, "_get_sync_pool", return_value=mock_pool)
    result = postgres.sync_execute_query(
        query_or_filename="SELECT id , values FROM table",
        query_params=(),
        fetch=True,
        fetch_mode="all",
        with_header=True,
    )
    assert result.columns.to_list() == ["id", "values"]
    mock_cursor.execute.assert_called_once_with("SELECT id , values FROM table", ())


def test_fetch_data_exception_value(mocker, postgres, mock_sync_connection_pool):
    mock_pool, mock_conn, mock_cursor, mock_copy = mock_sync_connection_pool

    mock_cursor.fetchall.return_value = [(1, 2), (3, 4)]
    mock_cursor.description = [("id",), ("values",)]

    mocker.patch.object(postgres, "_get_sync_pool", return_value=mock_pool)
    with pytest.raises(ValueError, match="Invalid fetch_mode:"):
        postgres.sync_execute_query(
            query_or_filename="SELECT id , values FROM table",
            query_params=(),
            fetch=True,
            fetch_mode="any",
            with_header=True,
        )


def test_fetch_data_exception_database(mocker, postgres, mock_sync_connection_pool):
    mock_pool, mock_conn, mock_cursor, mock_copy = mock_sync_connection_pool
    mock_cursor.fetchall.side_effect = psycopg.DatabaseError("Operational error")

    mocker.patch.object(postgres, "_get_sync_pool", return_value=mock_pool)

    with pytest.raises(psycopg.DatabaseError, match="Operational error"):
        postgres.sync_execute_query(
            query_or_filename="SELECT id , values FROM table",
            query_params=(),
            fetch=True,
            fetch_mode="all",
            with_header=True,
        )


def test_fetch_data_exception_general(mocker, postgres, mock_sync_connection_pool):
    mock_pool, mock_conn, mock_cursor, mock_copy = mock_sync_connection_pool

    mock_cursor.fetchall.side_effect = Exception("General Error!!")

    mocker.patch.object(postgres, "_get_sync_pool", return_value=mock_pool)

    with pytest.raises(Exception, match="General Error!"):
        postgres.sync_execute_query(
            query_or_filename="SELECT id , values FROM table",
            query_params=(),
            fetch=True,
            fetch_mode="all",
            with_header=True,
        )


def test_execute_query_success(mocker, postgres, mock_sync_connection_pool):
    mock_pool, mock_conn, mock_cursor, mock_copy = mock_sync_connection_pool

    mocker.patch.object(postgres, "_get_sync_pool", return_value=mock_pool)
    postgres.sync_execute_query("INSERT INTO table VALUES (%s)", (1,))
    mock_cursor.execute.assert_called_once_with("INSERT INTO table VALUES (%s)", (1,))


def test_execute_query_success_with_file(mocker, postgres, mock_sync_connection_pool):
    mock_pool, mock_conn, mock_cursor, mock_copy = mock_sync_connection_pool

    mocker.patch.object(postgres, "_get_sync_pool", return_value=mock_pool)
    mocker.patch.object(postgres.utilities, "read_file", return_value="SELECT id, value from test")
    postgres.sync_execute_query("query.sql", (), is_file=True)
    mock_cursor.execute.assert_called_once_with("SELECT id, value from test", ())


def test_execute_query_success_auto_commit(mocker, postgres, mock_sync_connection_pool):
    mock_pool, mock_conn, mock_cursor, mock_copy = mock_sync_connection_pool

    mocker.patch.object(postgres, "_get_sync_pool", return_value=mock_pool)
    postgres.sync_execute_query("INSERT INTO table VALUES (%s)", (1,))
    mock_cursor.execute.assert_called_once_with("INSERT INTO table VALUES (%s)", (1,))


def test_execute_query_exception_database(mocker, postgres, mock_sync_connection_pool):
    mock_pool, mock_conn, mock_cursor, mock_copy = mock_sync_connection_pool

    mock_cursor.execute.side_effect = psycopg.DatabaseError("Operational error")

    mocker.patch.object(postgres, "_get_sync_pool", return_value=mock_pool)
    with pytest.raises(psycopg.DatabaseError, match="Operational error"):
        postgres.sync_execute_query("INSERT INTO table VALUES (%s)", (1,))


def test_execute_query_exception_others(mocker, postgres, mock_sync_connection_pool):
    mock_pool, mock_conn, mock_cursor, mock_copy = mock_sync_connection_pool

    mock_cursor.execute.side_effect = Exception("General error")

    mocker.patch.object(postgres, "_get_sync_pool", return_value=mock_pool)
    with pytest.raises(Exception, match="General error"):
        postgres.sync_execute_query("INSERT INTO table VALUES (%s)", (1,))
