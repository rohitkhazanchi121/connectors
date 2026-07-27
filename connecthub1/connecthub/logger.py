import logging
import os
import time
import traceback

from azure.monitor.opentelemetry import configure_azure_monitor
from azure.monitor.opentelemetry.exporter import AzureMonitorLogExporter
from opentelemetry._logs import set_logger_provider
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.trace import get_tracer

from connecthub import globals

# Initialize OpenTelemetry Tracer
tracer = get_tracer(__name__)


# ToDo Will be moved to central class, adding this temporarily for graphql testing.
def initialize_azure_monitoring(logger):
    """Configures Azure Monitor for traces and logs, and adds Jaeger exporter for local testing."""
    try:
        connection_string = os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING")
        if not connection_string:
            raise ValueError("Missing APPLICATIONINSIGHTS_CONNECTION_STRING")

        configure_azure_monitor(connection_string=connection_string)

        # provider = trace.get_tracer_provider()
        # if isinstance(provider, TracerProvider):
        #     jaeger_exporter = JaegerExporter(
        #         agent_host_name="localhost",
        #         agent_port=6831,
        #     )
        #     provider.add_span_processor(BatchSpanProcessor(jaeger_exporter))
        #     logger.info("Jaeger exporter added to TracerProvider for local testing.")
        # else:
        #     logger.warning("Could not add Jaeger exporter: current TracerProvider is not an SDK provider.")

        log_provider = LoggerProvider()
        set_logger_provider(log_provider)

        log_exporter = AzureMonitorLogExporter(connection_string=connection_string)
        log_provider.add_log_record_processor(BatchLogRecordProcessor(log_exporter))

        root_logger = logging.getLogger()
        if not any(isinstance(h, LoggingHandler) for h in root_logger.handlers):
            otlp_log_handler = LoggingHandler(level=logging.DEBUG, logger_provider=log_provider)
            root_logger.addHandler(otlp_log_handler)

        logger.info("Azure Monitor successfully initialized for logs and traces.")

    except Exception as ex:
        logger.critical(f"Azure Monitor initialization failed: {ex}")
        logger.critical(traceback.format_exc())


def get_logger(name: str = "Connecthub"):
    """
    Configures and returns a logger instance.

    Args:
        name (str): Name of the logger (defaults to "live").

    Returns:
        logging.Logger: Configured logger instance.
    """
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)

    console_handler = None  # Ensure the variable is always declared

    # Ensure handler is not added multiple times
    if not logger.hasHandlers():
        console_handler = logging.StreamHandler()
        handler_level = logging.DEBUG if globals.DEBUG_LOG else logging.INFO
        console_handler.setLevel(handler_level)

        # Define log format
        logging.Formatter.converter = time.gmtime
        log_formatter = logging.Formatter(
            "%(asctime)s %(levelname)-10s %(filename)s:%(lineno)d %(funcName)20s() :: %(message)s"
        )
        console_handler.setFormatter(log_formatter)
        logger.addHandler(console_handler)

    # Ensure eventhub_logger is properly configured
    eventhub_logger = logging.getLogger("azure.eventhub")
    eventhub_logger.setLevel(getattr(globals, "LIB_LOG_LEVEL", logging.WARNING))

    if console_handler and not any(
        isinstance(h, logging.StreamHandler) for h in eventhub_logger.handlers
    ):
        eventhub_logger.addHandler(console_handler)

    return logger


if __name__ == "__main__":
    # Example usage
    logger = get_logger("Connecthub")
