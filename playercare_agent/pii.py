"""Active PII redaction utilities (Cloud DLP with deterministic regex fallback)."""

from __future__ import annotations

import re
from typing import Any

from .config import CONFIG

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?\d{1,3}[-\s]?)?(?:\(?\d{2,4}\)?[-\s]?)?\d{3,4}[-\s]?\d{4}(?!\d)"
)
_CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
_API_KEY_RE = re.compile(r"\b(?:AIza[0-9A-Za-z\-_]{20,}|sk-[A-Za-z0-9]{20,})\b")

_DLP_INFO_TYPES = (
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "CREDIT_CARD_NUMBER",
    "PERSON_NAME",
)


def _scrub_with_regex(text: str) -> str:
    text = _API_KEY_RE.sub("[REDACTED_SECRET]", text)
    text = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    text = _CARD_RE.sub("[REDACTED_CARD]", text)
    text = _PHONE_RE.sub("[REDACTED_PHONE]", text)
    return text


def _scrub_with_cloud_dlp(text: str, project_id: str) -> str | None:
    """De-identify PII via Google Cloud DLP when enabled in deployed environments."""
    try:
        from google.cloud import dlp_v2  # type: ignore[import-untyped]

        client = dlp_v2.DlpServiceClient()
        parent = f"projects/{project_id}/locations/global"
        inspect_config = {
            "info_types": [{"name": t} for t in _DLP_INFO_TYPES],
        }
        deidentify_config = {
            "info_type_transformations": {
                "transformations": [
                    {
                        "primitive_transformation": {
                            "replace_with_info_type_config": {}
                        }
                    }
                ]
            }
        }
        response = client.deidentify_content(
            request={
                "parent": parent,
                "deidentify_config": deidentify_config,
                "inspect_config": inspect_config,
                "item": {"value": text},
            }
        )
        return str(response.item.value)
    except Exception:  # noqa: BLE001
        return None


def scrub_pii(value: Any) -> Any:
    """Recursively redact PII from strings, dicts, and lists before logging or storage.

    Uses Google Cloud DLP ``deidentify_content`` when ``ENABLE_CLOUD_DLP=true``
    and a GCP project is configured, always applying deterministic regex
    redaction as a defense-in-depth floor.
    """
    if isinstance(value, str):
        redacted = value
        if CONFIG.enable_cloud_dlp and CONFIG.dlp_project:
            dlp_result = _scrub_with_cloud_dlp(redacted, CONFIG.dlp_project)
            if dlp_result is not None:
                redacted = dlp_result
        return _scrub_with_regex(redacted)
    if isinstance(value, dict):
        return {k: scrub_pii(v) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub_pii(item) for item in value]
    if isinstance(value, tuple):
        return tuple(scrub_pii(item) for item in value)
    return value
