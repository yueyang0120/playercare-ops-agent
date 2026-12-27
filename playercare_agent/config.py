"""Configuration and secret loading for PlayerCare Ops Agent."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def load_secret_from_manager(secret_id: str, project_id: str | None = None) -> str | None:
    """Fetch a secret from Google Cloud Secret Manager when running on GCP.

    Args:
        secret_id: Secret name in Secret Manager (e.g. ``gemini-api-key``).
        project_id: Optional GCP project ID; falls back to ``GOOGLE_CLOUD_PROJECT``.

    Returns:
        Secret UTF-8 string value, or ``None`` if Secret Manager is unavailable.
    """
    project = project_id or os.getenv("GOOGLE_CLOUD_PROJECT")
    if not project:
        return None
    try:
        from google.cloud import secretmanager  # type: ignore[import-untyped]

        client = secretmanager.SecretManagerServiceClient()
        name = f"projects/{project}/secrets/{secret_id}/versions/latest"
        response = client.access_secret_version(request={"name": name})
        return response.payload.data.decode("utf-8")
    except Exception:  # noqa: BLE001
        return None


@dataclass(frozen=True)
class ModelConfig:
    """Config-driven model routing tiers matched to task complexity."""

    triage: str = field(
        default_factory=lambda: os.getenv("MODEL_TRIAGE", "gemini-2.5-flash-lite")
    )
    investigate: str = field(
        default_factory=lambda: os.getenv("MODEL_INVESTIGATE", "gemini-2.5-flash")
    )
    resolve: str = field(
        default_factory=lambda: os.getenv("MODEL_RESOLVE", "gemini-2.5-pro")
    )


@dataclass(frozen=True)
class PolicyConfig:
    """Deterministic business guardrails enforced in code (never prompt-only)."""

    refund_hitl_threshold_usd: float = field(
        default_factory=lambda: float(os.getenv("REFUND_HITL_THRESHOLD_USD", "100.0"))
    )
    refund_hard_cap_usd: float = field(
        default_factory=lambda: float(os.getenv("REFUND_HARD_CAP_USD", "500.0"))
    )
    refund_window_hours: int = field(
        default_factory=lambda: int(os.getenv("REFUND_WINDOW_HOURS", "48"))
    )
    allowed_regions: frozenset[str] = field(
        default_factory=lambda: frozenset({"SG", "JP", "KR", "TW", "US", "EU"})
    )


@dataclass(frozen=True)
class RuntimeConfig:
    """Runtime infrastructure, session persistence, and telemetry settings."""

    app_name: str = "playercare_ops_agent"
    gcp_project: str | None = field(default_factory=lambda: os.getenv("GOOGLE_CLOUD_PROJECT"))
    gcp_location: str = field(
        default_factory=lambda: os.getenv("GOOGLE_CLOUD_LOCATION", "us-west1")
    )
    session_db_url: str | None = field(
        default_factory=lambda: os.getenv("SESSION_DB_URL") or None
    )
    agent_engine_id: str | None = field(
        default_factory=lambda: os.getenv("AGENT_ENGINE_ID") or None
    )
    enable_cloud_trace: bool = field(
        default_factory=lambda: _env_bool("ENABLE_CLOUD_TRACE", default=True)
    )
    enable_cloud_dlp: bool = field(
        default_factory=lambda: _env_bool("ENABLE_CLOUD_DLP", default=False)
    )
    dlp_project: str | None = field(
        default_factory=lambda: os.getenv("GCP_DLP_PROJECT") or os.getenv("GOOGLE_CLOUD_PROJECT")
    )
    compaction_token_threshold: int = 4000
    compaction_event_retention_size: int = 5
    models: ModelConfig = field(default_factory=ModelConfig)
    policy: PolicyConfig = field(default_factory=PolicyConfig)


CONFIG = RuntimeConfig()
