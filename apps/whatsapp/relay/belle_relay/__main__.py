"""python -m belle_relay  ->  serve the relay with uvicorn."""

import logging
import os

import uvicorn

from . import config
from .app import create_app
from .observability import init_sentry

init_sentry()
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")

uvicorn.run(
    create_app(config.load()),
    host=os.environ.get("RELAY_HOST", "0.0.0.0"),
    port=int(os.environ.get("RELAY_PORT", "8080")),
    # Phones on a flaky WLAN: keep idle sockets a bit, never log query strings with secrets (there are none).
    timeout_keep_alive=30,
    access_log=os.environ.get("RELAY_ACCESS_LOG", "0") == "1",
)
