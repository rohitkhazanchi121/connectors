import time

from azure.cosmos import CosmosClient

from connecthub.logger import get_logger

logger = get_logger()


class CosmosDBClient:
    """
    A client for connecting to and querying an Azure Cosmos DB container.
    """

    def __init__(self, database_name: str, container_name: str, connection_string: str = None):
        """
        Initialize the CosmosDBClient.

        :param connection_string: The connection string for Cosmos DB.
        :param database_name: The name of the database.
        :param container_name: The name of the container.
        """
        self.connection_string = connection_string
        self.database = database_name
        self.container = container_name

    def connect(self, max_retries=3, backoff_second=2):
        """
        Establishes a connection to the Cosmos DB database and container.
        Uses a connection string if provided; otherwise, authenticates using Azure AD credentials.

        :raises ConnectionError: If unable to connect to Cosmos DB.
        """
        for attempt in range(max_retries):
            try:
                self.client = CosmosClient.from_connection_string(conn_str=self.connection_string)
                database = self.client.get_database_client(database=self.database)
                self.container_client = database.get_container_client(self.container)
                logger.info("Cosmos Client Created")
            except Exception as e:
                logger.info(f"Attempt {attempt + 1} failed: {str(e)}")
                if attempt < max_retries - 1:
                    delay = backoff_second * (2**attempt)
                    logger.debug(f"retrying in {delay} seconds...")
                    time.sleep(delay)
                else:
                    raise ConnectionError(f"Failed to connect to Cosmos DB: {e}") from e

    def query_items(self, query: str, parameters: list | None = None):
        """
        Executes a SQL query against the Cosmos DB container.

        :param query: The SQL query string.
        :param parameters: A list of query parameters (optional).
        :return: A list of items matching the query.
        """
        try:
            if not hasattr(self, "container_client"):  # Check if the connection exists
                self.connect()  # Establish connection only if not already connected
            logger.info("Querying Cosmos Client")

            parameters = parameters or []
            return list(
                self.container_client.query_items(
                    query=query, parameters=parameters, enable_cross_partition_query=True
                )
            )
        except Exception as e:
            logger.error(f"Error querying items: {e}")
            raise
