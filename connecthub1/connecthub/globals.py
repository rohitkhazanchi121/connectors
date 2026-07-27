import logging
import os

from dotenv import load_dotenv

load_dotenv()

# ToDo Will be moved to central class, adding this temporarily for graphql testing.

DEBUG_LOG = os.environ.get("DEBUG_LOG", "false").strip().lower() == "true"
LIB_LOG_LEVEL = logging.WARNING

##PG connection
TIMEOUT = 240  # Client to pool timeout
RECONNECT_TIMEOUT = 180  # Pool to server timeout

###async connection
MIN_ASYNC = 5
MAX_ASYNC = 10

###sync connection
MIN_SYNC = 2
MAX_SYNC = 3
