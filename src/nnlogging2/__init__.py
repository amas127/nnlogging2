from __future__ import annotations

import logging

from . import _helpers as helpers
from ._logging import *
from ._smoothed_val import *

__all__ = [
    "AttyStreamHandler",
    "ContextedMetricFormatter",
    "ContextedMetricLogger",
    "MetricLogger",
    "getMetricLogger",
    "get_metric_logger",
]


def get_metric_logger(name: str | None = None) -> MetricLogger:  # pragma: no cover
    """Get a logger using `logging.getLogger` then promote it in-place.

    For promotion details please goto `nnlogging2._helpers::promote_logger`.
    """

    logger = logging.getLogger(name)
    logger = helpers.promote_logger(logger, MetricLogger)
    return logger


getMetricLogger = get_metric_logger
