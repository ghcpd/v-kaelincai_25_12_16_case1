"""
Logging utilities for the v2 coupon service

Provides structured JSON-friendly logging helpers.
"""

import logging
import json

class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        # Build a structured JSON object
        base = {
            'level': record.levelname,
            'message': record.getMessage(),
            'logger': record.name,
            'time': self.formatTime(record, self.datefmt),
        }
        # include extra fields if present
        extra = getattr(record, 'extra', None)
        if extra and isinstance(extra, dict):
            base.update(extra)
        # Support logging 'extra' args via record.__dict__ trick
        # flask/pytest often pass extra via extra parameter
        for key in ('request_id', 'payload', 'response', 'error'):
            if hasattr(record, key):
                base[key] = getattr(record, key)
        return json.dumps(base)


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger
