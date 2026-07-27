from unittest.mock import MagicMock, patch

import pytest
from azure.cosmos import exceptions

from connecthub.cosmos import CosmosDBClient


def test_query_items_success():
    with patch("connecthub.cosmos.CosmosClient.from_connection_string") as mock_client:
        mock_container = MagicMock()
        mock_container.query_items.return_value = [{"id": "1", "value": "test"}]
        mock_client.return_value.get_database_client.return_value.get_container_client.return_value = mock_container

        client = CosmosDBClient("test_db", "test_container", connection_string="test_conn_str")
        client.connect()

        result = client.query_items("SELECT * FROM c")
        assert result == [{"id": "1", "value": "test"}]


def test_query_items_no_connection():
    with patch("connecthub.cosmos.CosmosClient.from_connection_string") as mock_client:
        mock_container = MagicMock()
        mock_container.query_items.return_value = [{"id": "1", "value": "test"}]
        mock_client.return_value.get_database_client.return_value.get_container_client.return_value = mock_container

        client = CosmosDBClient("test_db", "test_container", connection_string="test_conn_str")

        result = client.query_items("SELECT * FROM c")  # Should automatically call connect()
        assert result == [{"id": "1", "value": "test"}]


def test_query_items_failure():
    with patch("connecthub.cosmos.CosmosClient.from_connection_string") as mock_client:
        mock_container = MagicMock()
        mock_container.query_items.side_effect = exceptions.CosmosHttpResponseError(
            500, "Query failed"
        )
        mock_client.return_value.get_database_client.return_value.get_container_client.return_value = mock_container

        client = CosmosDBClient("test_db", "test_container", connection_string="test_conn_str")
        client.connect()

        with pytest.raises(exceptions.CosmosHttpResponseError, match="Query failed"):
            client.query_items("SELECT * FROM c")
