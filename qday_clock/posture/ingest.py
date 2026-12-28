"""Load reviewed posture events from ``data/posture_events.json``."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from pydantic import ValidationError

from qday_clock.core.errors import IngestError
from qday_clock.posture.schemas import PostureEvent


@dataclass(frozen=True)
class PostureEventsFile:
    """The events file: its header plus the validated event records.

    ``events_reviewed_at`` is the date a human last reviewed the intake
    for candidate events. The daily refresh re-scores this file but
    never adds to it, so between reviews the reading can change only
    through decay; the date bounds how current the reading is and is
    published with it. ``None`` for files written before the field
    existed (Dec 2026).
    """

    version: str
    rubric_version: str | None
    events_reviewed_at: datetime | None
    events: list[PostureEvent]


def _parse_reviewed_at(raw: object) -> datetime | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise IngestError(
            f"events_reviewed_at must be an ISO date string, got {type(raw).__name__}",
            error_code="posture.reviewed_at_invalid",
        )
    try:
        if len(raw) == 10:
            d = date.fromisoformat(raw)
            return datetime(d.year, d.month, d.day, tzinfo=UTC)
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise IngestError(
            f"events_reviewed_at is not an ISO date: {raw!r}",
            error_code="posture.reviewed_at_invalid",
        ) from exc
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def load_posture_events(path: Path | str) -> list[PostureEvent]:
    """Load the event records only (see :func:`load_posture_events_file`)."""
    return load_posture_events_file(path).events


def load_posture_events_file(path: Path | str) -> PostureEventsFile:
    """Load the events file. Shape: ``{"version": ..., "events": [...]}``
    with optional ``rubric_version`` and ``events_reviewed_at`` headers.

    Errors propagate as :class:`IngestError` (CLAUDE.md §8). Duplicate
    ``event_id`` values are *not* rejected here: ``EventDedupeGate``
    drops and records them at scoring time so the fire is visible.
    """
    path = Path(path)
    if not path.exists():
        raise IngestError(
            f"posture events file does not exist: {path}",
            error_code="posture.events_missing",
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise IngestError(
            f"posture events file is not valid JSON: {exc}",
            error_code="posture.events_bad_json",
        ) from exc
    if not isinstance(data, dict) or not isinstance(data.get("events"), list):
        raise IngestError(
            "posture events file must be {'version': ..., 'events': [...]}",
            error_code="posture.events_bad_shape",
        )
    out: list[PostureEvent] = []
    for idx, entry in enumerate(data["events"]):
        try:
            out.append(PostureEvent.model_validate(entry))
        except ValidationError as exc:
            raise IngestError(
                f"posture event #{idx} is invalid: {exc}",
                error_code="posture.event_invalid",
            ) from exc
    version = data.get("version")
    rubric_version = data.get("rubric_version")
    return PostureEventsFile(
        version=str(version) if version is not None else "",
        rubric_version=str(rubric_version) if rubric_version is not None else None,
        events_reviewed_at=_parse_reviewed_at(data.get("events_reviewed_at")),
        events=out,
    )
