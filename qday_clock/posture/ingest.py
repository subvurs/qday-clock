"""Load reviewed posture events from ``data/posture_events.json``."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from qday_clock.core.errors import IngestError
from qday_clock.posture.schemas import PostureEvent


def load_posture_events(path: Path | str) -> list[PostureEvent]:
    """Load events. Shape: ``{"version": ..., "events": [...]}``.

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
    return out
