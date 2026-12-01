"""
Structured JSON logging compatible with Google Cloud Logging.

Cloud Run forwards stdout to Cloud Logging and parses JSON lines: the `severity` and `message`
fields map to the log entry's severity and text, so logs are filterable without extra agents.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime


class CloudLoggingFormatter(logging.Formatter):
    """Format records as single-line JSON understood by Cloud Logging."""

    def format(self, record: logging.LogRecord) -> str:
        """Serialise one record (with stack trace when present) as JSON."""
        entry = {
            "severity": record.levelname,
            "message": record.getMessage(),
            "logger": record.name,
            "time": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
        }
        if record.exc_info:
            entry["stack_trace"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False)


def configure_logging(level: int = logging.INFO) -> None:
    """Route the app's "uaqa" loggers to stdout as structured JSON."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(CloudLoggingFormatter())
    root = logging.getLogger("uaqa")
    root.handlers[:] = [handler]
    root.setLevel(level)
    root.propagate = False
