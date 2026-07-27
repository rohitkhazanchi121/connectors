import os

from azure.eventhub.aio import EventHubConsumerClient
from azure.eventhub.exceptions import ConnectError, EventHubError
from azure.identity.aio import DefaultAzureCredential

from connecthub.logger import get_logger

logger = get_logger()


class EventHubReceiver:
    """A class to receive events from an Azure Event Hub and process them in batches.

    Attributes:
        connection_string (str): The connection string to the Azure Event Hub.
        consumer_group (str): The name of the consumer group to connect to.
        eventhub_name (str): The name of the Event Hub to receive events from.
        epoch_value (int): The epoch value for the EventHubConsumerClient. Defaults to 1.
        eh_namespace (str, optional): The namespace of the Event Hub. Defaults to None.
        client (EventHubConsumerClient): The client used to connect to the Event Hub.

    Methods:
        start(max_batch_size=100, max_wait_time=5, starting_position="@latest"):
            Starts receiving events from the Event Hub, processing them in batches.
    """

    def __init__(
        self,
        consumer_group,
        eventhub_name,
        checkpoint_store,
        eh_namespace=None,
        connection_string=None,
        epoch_value=1,
        connection_type="SP",
        auth_timeout=60,
        retry_total=4,
        retry_backoff_factor=0.5,
    ):
        """Initializes the EventHubReceiver with the necessary parameters.

        Args:
            connection_string (str): The connection string to the Azure Event Hub.
            consumer_group (str): The name of the consumer group to connect to.
            eventhub_name (str): The name of the Event Hub to receive events from.
            eh_namespace (str, optional): The namespace of the Event Hub. Defaults to None.
            epoch_value (int, optional): The epoch value for the EventHubConsumerClient. Defaults to 1.
        """
        self.connection_string = connection_string
        self.consumer_group = consumer_group
        self.eventhub_name = eventhub_name
        self.epoch_value = epoch_value
        self.eh_namespace = eh_namespace
        self.checkpoint_store = checkpoint_store
        self.client = None
        self.connection_type = connection_type
        self.tenant_id = os.getenv("AZURE_TENANT_ID", default=None)
        self.client_id = os.getenv("AZURE_CLIENT_ID", default=None)
        self.auth_timeout = auth_timeout
        self.retry_total = retry_total
        self.retry_backoff_factor = retry_backoff_factor

    def create_eh_consumer_client(self):
        """Creates the EventHubConsumerClient.

        Returns:
            EventHubConsumerClient: The client used to connect to the Event Hub.
        """
        try:
            client_params = {
                "eventhub_name": self.eventhub_name,
                "consumer_group": self.consumer_group,
                "epoch_value": self.epoch_value,
                "checkpoint_store": self.checkpoint_store,
                "auth_timeout": self.auth_timeout,
                "retry_total": self.retry_total,
                "retry_backoff_factor": self.retry_backoff_factor,
            }

            if self.connection_type != "SP":
                self.client = EventHubConsumerClient.from_connection_string(
                    conn_str=self.connection_string,
                    **client_params,
                )

            else:
                # Validate environment variables
                if not (self.tenant_id and self.client_id):
                    logger.warning(
                        """Error: Missing required environment variables."""
                        """Can only connect using Event Hub connection string."""
                    )
                    raise ConnectError("Service Principal credentials missing.")

                credential = DefaultAzureCredential()

                self.client = EventHubConsumerClient(
                    fully_qualified_namespace=self.eh_namespace,
                    credential=credential,
                    **client_params,
                )

            if self.client is not None:
                logger.info(f"Created client for {self.eventhub_name}")
                return self.client
            else:
                logger.error(f"Client not created for {self.eventhub_name}")

        except EventHubError as ehe:
            logger.error(f"Event Hub operation failed: {ehe}")
            raise ehe
        except ConnectError as ce:
            logger.error(f"Could not connect to EventHub: {ce}")
            raise ce
        except Exception as e:
            logger.error(
                f"Error creating eventhub consumer client for {self.eventhub_name} : {str(e)}"
            )
            raise e
