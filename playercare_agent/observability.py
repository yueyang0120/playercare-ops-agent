"""Structured JSON logging and OpenTelemetry Cloud Trace setup."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any

from .config import CONFIG
from .pii import scrub_pii

_TRACING_CONFIGURED = False


class JsonLogFormatter(logging.Formatter):
    """Structured JSON formatter compatible with Google Cloud Logging."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": scrub_pii(record.getMessage()),
        }
        extra_fields = getattr(record, "structured_fields", None)
        if isinstance(extra_fields, dict):
            payload.update(scrub_pii(extra_fields))
        if record.exc_info:
            payload["exception"] = scrub_pii(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False, default=str)


def get_structured_logger(name: str = "playercare_agent") -> logging.Logger:
    """Return a logger emitting single-line PII-scrubbed JSON records."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonLogFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


def log_event(logger: logging.Logger, level: int, message: str, **fields: Any) -> None:
    """Emit a structured JSON log record with scrubbed metadata fields."""
    logger.log(level, message, extra={"structured_fields": fields})


def configure_observability() -> bool:
    """Wire OpenTelemetry TracerProvider with Google Cloud Trace exporter.

    Returns:
        ``True`` if Cloud Trace exporter was successfully registered, else ``False``.
    """
    global _TRACING_CONFIGURED
    logger = get_structured_logger()

    if _TRACING_CONFIGURED:
        return True
    if not CONFIG.enable_cloud_trace or not CONFIG.gcp_project:
        log_event(
            logger,
            logging.INFO,
            "Cloud Trace exporter skipped (ENABLE_CLOUD_TRACE=false or no GCP project).",
            event="observability_init",
            cloud_trace_enabled=False,
        )
        return False

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.cloud_trace import CloudTraceSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider = TracerProvider(
            resource=Resource.create({"service.name": CONFIG.app_name})
        )
        exporter = CloudTraceSpanExporter(project_id=CONFIG.gcp_project)
        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)
        _TRACING_CONFIGURED = True
        log_event(
            logger,
            logging.INFO,
            "Configured OpenTelemetry CloudTraceSpanExporter.",
            event="observability_init",
            cloud_trace_enabled=True,
            project_id=CONFIG.gcp_project,
        )
        return True
    except Exception as exc:  # noqa: BLE001
        log_event(
            logger,
            logging.WARNING,
            "Falling back to local OTel provider; Cloud Trace exporter unavailable.",
            event="observability_init",
            cloud_trace_enabled=False,
            error=str(exc),
        )
        return False
