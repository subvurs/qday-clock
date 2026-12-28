"""Pydantic schemas for the posture reading.

Kept separate from :mod:`qday_clock.core.schemas` so the capability
clock's signed artifact, golden fixtures, and axis enum are untouched.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from qday_clock.core.errors import SchemaError


class ActionKind(StrEnum):
    """Action tiers, POSTURE_RUBRIC.md §3."""

    STATEMENT = "statement"
    COMMITMENT = "commitment"
    ACCELERATION = "acceleration"
    BREAKING_CHANGE = "breaking_change"
    EMERGENCY = "emergency"


class ActorClass(StrEnum):
    """Actor tiers, POSTURE_RUBRIC.md §4."""

    SIGINT_OR_NATIONAL_CYBER_AUTHORITY = "signals_intelligence_or_national_cyber_authority"
    FRONTIER_AI_LAB = "frontier_ai_lab_with_cryptanalysis_programme"
    BROWSER_ROOT_PROGRAM_CA_OR_CDN = "browser_root_program_ca_or_cdn_operator"
    STANDARDS_BODY = "standards_body"
    FINANCIAL_REGULATOR = "financial_regulator_or_central_bank"
    ENTERPRISE_VENDOR = "enterprise_vendor_or_integrator"
    COMMENTATOR = "commentator"


class SourceKind(StrEnum):
    """Confidence rule, POSTURE_RUBRIC.md §5."""

    PRIMARY = "primary"
    SECONDARY_MULTIPLE = "secondary_multiple"
    SECONDARY_SINGLE = "secondary_single"


class PostureEvent(BaseModel):
    """One actor, one action, one public record (input record)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    event_id: str = Field(..., pattern=r"^[a-z0-9\-]+:[a-z0-9\-]+:\d{4}-\d{2}-\d{2}$")
    actor: str
    actor_class: ActorClass
    action_kind: ActionKind
    title: str
    summary: str
    justification: str = Field(..., description="Why this tier (one line, reviewed)")
    url: str
    published_at: datetime
    source_kind: SourceKind
    superseded_by: str | None = None


class PostureSignal(BaseModel):
    """A scored event (what ends up in ``posture_state.json``)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    event_id: str
    actor: str
    actor_class: ActorClass
    action_kind: ActionKind
    title: str
    url: str
    published_at: datetime
    action_score: float = Field(..., ge=0.0, le=1.0)
    actor_weight: float = Field(..., ge=0.0, le=1.0)
    confidence: float = Field(..., ge=0.0, le=1.0)
    decay: float = Field(..., ge=0.0, le=1.0)
    contribution: float = Field(..., ge=0.0, le=1.0)


class PostureState(BaseModel):
    """The signed posture artifact served at ``site/data/posture_state.json``."""

    model_config = ConfigDict(extra="forbid")

    version: str
    rubric_version: str
    generated_at: datetime
    posture_reading: float = Field(..., ge=0.0, le=1.0)
    posture_label: str
    label_capped: bool = False
    confidence_band_low: float = Field(..., ge=0.0, le=1.0)
    confidence_band_high: float = Field(..., ge=0.0, le=1.0)
    window_days: int
    n_events_in_window: int = Field(..., ge=0)
    n_independent_actors: int = Field(..., ge=0)
    #: When a human last reviewed the intake for candidate events. The
    #: refresh re-scores the file daily but never adds to it, so this
    #: date, not ``generated_at``, bounds how current the reading is.
    #: ``None`` only for states produced from a pre-Dec-2026 events file.
    events_reviewed_at: datetime | None = None
    top_contributions: list[PostureSignal] = Field(default_factory=list)
    gates_fired: list[dict[str, Any]] = Field(default_factory=list)
    capability_clock_hours: float | None = None
    capability_generated_at: datetime | None = None
    rubric_url: str
    signature: str | None = None
    signing_pubkey: str | None = None

    @model_validator(mode="after")
    def _band_ordering(self) -> PostureState:
        if self.confidence_band_low > self.confidence_band_high:
            raise SchemaError(
                f"confidence_band_low ({self.confidence_band_low}) "
                f"> confidence_band_high ({self.confidence_band_high})",
                error_code="posture.bad_band",
            )
        return self
