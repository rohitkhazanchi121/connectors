import os

from azure.eventhub.extensions.checkpointstoreblobaio import BlobCheckpointStore
from azure.identity.aio import DefaultAzureCredential

from connecthub.logger import get_logger

logger = get_logger()


class EventHubCheckpointStoreBlob(BlobCheckpointStore):
    """
    Azure Blob based CheckpointStore for Azure EventHub.
    """

    def __init__(
        self,
        account_name: str | None = None,
        container_name: str | None = None,
        credential=None,
    ) -> None:
        """
         Initialize the EventHubCheckpointStoreBlob.

        Args:
            account_name (str | None):
            Optional storage account name. Overrides the STORAGE_ACCOUNT
            environment variable if provided.

            container_name (str | None):
            Optional checkpoint container name. Overrides the
            STORAGE_ACCOUNT_CONTAINER environment variable if provided.

            credential (Any):
            Optional Azure credential instance. If not provided,
            `DefaultAzureCredential()` is used. Useful for dependency injection in tests.

        Raises:
            ValueError:
                 If the storage account name or container name is missing.

            Exception:
                Any exception raised by the underlying BlobCheckpointStore.
        """

        logger.info("Initializing EventHubCheckpointStoreBlob...")
        account_name = account_name or os.getenv("STORAGE_ACCOUNT")
        container_name = container_name or os.getenv("STORAGE_ACCOUNT_CONTAINER")

        if not account_name:
            logger.error("Missing required environment variable STORAGE_ACCOUNT")
            raise ValueError("Missing STORAGE_ACCOUNT")

        if not container_name:
            logger.error("Missing required environment variable STORAGE_ACCOUNT_CONTAINER")
            raise ValueError("Missing STORAGE_ACCOUNT_CONTAINER")

        blob_account_url = f"https://{account_name}.blob.core.windows.net"

        logger.debug(
            f"Configuring BlobCheckpointStore "
            f"(account='{account_name}', container='{container_name}') "
            f"using DefaultAzureCredential."
        )

        # Allow DI for tests | fallback to DefaultAzureCredential
        credential = credential or DefaultAzureCredential()

        try:
            super().__init__(
                blob_account_url,
                container_name,
                credential=credential,
            )
            logger.info("EventHubCheckpointStoreBlob initialized successfully.")

        except Exception as e:
            logger.error(f"Failed to initialize BlobCheckpointStore: {e}", exc_info=True)
            raise
