from unittest.mock import MagicMock, patch

import pytest

from connecthub.cosmos import CosmosDBClient


def test_connect_success():
    with patch("connecthub.cosmos.CosmosClient.from_connection_string") as mock_client:
        mock_client.return_value.get_database_client.return_value.get_container_client.return_value = MagicMock()

        client = CosmosDBClient("test_db", "test_container", connection_string="test_conn_str")
        client.connect()

        assert hasattr(client, "container_client")


def test_connect_retry_success():
    with patch("connecthub.cosmos.CosmosClient.from_connection_string") as mock_client:
        mock_client.side_effect = [
            Exception("Connection failed"),
            Exception("Connection failed"),
            MagicMock(),
        ]

        client = CosmosDBClient("test_db", "test_container", connection_string="test_conn_str")
        client.connect()

        assert hasattr(client, "container_client")


def test_connect_failure():
    with patch("connecthub.cosmos.CosmosClient.from_connection_string") as mock_client:
        mock_client.side_effect = Exception("Connection failed")

        client = CosmosDBClient("test_db", "test_container", connection_string="test_conn_str")
        with pytest.raises(
            ConnectionError, match="Failed to connect to Cosmos DB: Connection failed"
        ):
            client.connect()
