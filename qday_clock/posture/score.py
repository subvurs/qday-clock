"""Score posture events into a :class:`PostureState` (rubric §6–§8)."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any

from qday_clock.core.time import to_utc, utcnow
from qday_clock.posture import rubric
from qday_clock.posture.schemas import (
    ActionKind,
    PostureEvent,
    PostureSignal,
    PostureState,
)
from qday_clock.score.gates import GateVerdict

POSTURE_SCHEMA_VERSION = "0.3.0"


def _verdict(name: str, target: str, reason: str, multiplier: float = 1.0) -> dict[str, Any]:
    return GateVerdict(
        name=name, target=target, fired=True, multiplier=multiplier, reason=reason
    ).to_dict()


def compute_posture_state(
    events: list[PostureEvent],
    *,
    now: datetime | None = None,
    previous_reading: float | None = None,
    capability_clock_hours: float | None = None,
    capability_generated_at: datetime | None = None,
    events_reviewed_at: datetime | None = None,
) -> PostureState:
    """Apply the frozen rubric to ``events``.

    ``previous_reading`` arms the posture AntiStiffnessGate; ``None`` is
    a cold start (recorded, not an error). The capability fields are a
    snapshot copied in so the gap between the two readings is signed
    together with the posture reading. ``events_reviewed_at`` is the
    events file's human-review date, carried into the signed state
    unchanged; it is not a scoring input.
    """
    observed = to_utc(now) if now is not None else utcnow()
    gates: list[dict[str, Any]] = []

    # --- EventDedupeGate + superseded records -----------------------------
    seen: set[str] = set()
    superseded = {e.superseded_by for e in events if e.superseded_by}
    live: list[PostureEvent] = []
    for e in events:
        if e.event_id in seen:
            gates.append(_verdict("EventDedupeGate", e.event_id, "duplicate event_id dropped", 0.0))
            continue
        seen.add(e.event_id)
        if e.event_id in superseded:
            gates.append(
                _verdict("EventDedupeGate", e.event_id, "superseded by a later record", 0.0)
            )
            continue
        live.append(e)

    # --- per-event contribution -------------------------------------------
    signals: list[PostureSignal] = []
    for e in live:
        age_days = (observed - to_utc(e.published_at)).total_seconds() / 86400.0
        if age_days < 0:
            gates.append(
                _verdict(
                    "FutureDatedEventGate",
                    e.event_id,
                    f"event dated {age_days:.1f} d after the reading; treated as current",
                )
            )
        d = rubric.decay(age_days)
        if d <= 0.0:
            continue  # outside the window; not an event for this reading
        action_score = rubric.ACTION_SCORES[e.action_kind]
        if e.action_kind is ActionKind.STATEMENT:
            gates.append(
                _verdict("StatementZeroGate", e.event_id, "statement-class action scores 0.0", 0.0)
            )
        actor_weight = rubric.ACTOR_WEIGHTS[e.actor_class]
        confidence = rubric.CONFIDENCE[e.source_kind]
        contribution = action_score * actor_weight * confidence * d
        signals.append(
            PostureSignal(
                event_id=e.event_id,
                actor=e.actor,
                actor_class=e.actor_class,
                action_kind=e.action_kind,
                title=e.title,
                url=e.url,
                published_at=e.published_at,
                action_score=action_score,
                actor_weight=actor_weight,
                confidence=confidence,
                decay=d,
                contribution=min(1.0, contribution),
            )
        )

    # --- SingleActorCapGate -----------------------------------------------
    total = sum(s.contribution for s in signals)
    if total > 0:
        per_actor: dict[str, float] = defaultdict(float)
        for s in signals:
            per_actor[s.actor] += s.contribution
        for actor, amt in per_actor.items():
            share = amt / total
            if share > rubric.SINGLE_ACTOR_CAP + 1e-9:
                if len(per_actor) == 1:
                    # Sole actor: no scaling can reduce a 100% share, and
                    # zeroing it would erase the only evidence. Rubric §7:
                    # recorded, multiplier 1.0; MultiActorLabelGate governs.
                    gates.append(
                        _verdict(
                            "SingleActorCapGate",
                            actor,
                            "sole actor in window; share cannot be reduced by scaling "
                            "(MultiActorLabelGate caps the label instead)",
                            1.0,
                        )
                    )
                    continue
                # Scale this actor so its share becomes exactly the cap:
                # m = cap * (total - amt) / (amt * (1 - cap)).
                m = (
                    rubric.SINGLE_ACTOR_CAP
                    * (total - amt)
                    / (amt * (1.0 - rubric.SINGLE_ACTOR_CAP))
                )
                m = max(0.0, min(1.0, m))
                gates.append(
                    _verdict(
                        "SingleActorCapGate",
                        actor,
                        f"actor supplies {share:.2f} of total contribution; capped at "
                        f"{rubric.SINGLE_ACTOR_CAP}",
                        m,
                    )
                )
                signals = [
                    s.model_copy(update={"contribution": s.contribution * m})
                    if s.actor == actor
                    else s
                    for s in signals
                ]

    # --- top-K aggregation (rubric §6) ------------------------------------
    ranked = sorted(signals, key=lambda s: (-s.contribution, s.event_id))
    top = ranked[: rubric.TOP_K]
    reading = sum(s.contribution for s in top) / rubric.TOP_K
    reading = max(0.0, min(1.0, reading))

    # --- confidence band (rubric §6a) -------------------------------------
    low = (sum(s.contribution for s in top) - (top[0].contribution if top else 0.0)) / rubric.TOP_K
    bumped = 0.0
    for s in top:
        if s.action_score > 0:
            bumped += (
                rubric.next_tier_score(s.action_kind) * s.actor_weight * s.confidence * s.decay
            )
    high = min(1.0, max(reading, bumped / rubric.TOP_K))
    low = max(0.0, min(low, reading))

    # --- AntiStiffnessGate (posture) ----------------------------------------
    if previous_reading is not None:
        step = reading - previous_reading
        if abs(step) > rubric.ANTI_STIFFNESS_MAX_STEP + 1e-9:
            gates.append(
                _verdict(
                    "AntiStiffnessGate",
                    "posture",
                    f"reading moved {step:+.3f} vs previous {previous_reading:.3f}; "
                    f"step halved (max {rubric.ANTI_STIFFNESS_MAX_STEP})",
                    0.5,
                )
            )
            reading = previous_reading + step / 2.0
            low = min(low, reading)
            high = max(high, reading)

    # --- label + MultiActorLabelGate ---------------------------------------
    label = rubric.label_for(reading)
    strong_actors = {
        s.actor for s in signals if s.contribution >= rubric.MULTI_ACTOR_MIN_CONTRIBUTION
    }
    capped = False
    if len(strong_actors) < rubric.MULTI_ACTOR_MIN_ACTORS and _label_rank(label) > _label_rank(
        rubric.LABEL_CAP_WHEN_FEW_ACTORS
    ):
        gates.append(
            _verdict(
                "MultiActorLabelGate",
                "posture",
                f"only {len(strong_actors)} actor(s) with contribution >= "
                f"{rubric.MULTI_ACTOR_MIN_CONTRIBUTION}; label capped at "
                f"'{rubric.LABEL_CAP_WHEN_FEW_ACTORS}' (reading unchanged)",
            )
        )
        label = rubric.LABEL_CAP_WHEN_FEW_ACTORS
        capped = True

    return PostureState(
        version=POSTURE_SCHEMA_VERSION,
        rubric_version=rubric.RUBRIC_VERSION,
        generated_at=observed,
        posture_reading=reading,
        posture_label=label,
        label_capped=capped,
        confidence_band_low=low,
        confidence_band_high=high,
        window_days=rubric.WINDOW_DAYS,
        n_events_in_window=len(signals),
        n_independent_actors=len({s.actor for s in signals}),
        events_reviewed_at=to_utc(events_reviewed_at) if events_reviewed_at else None,
        top_contributions=top,
        gates_fired=gates,
        capability_clock_hours=capability_clock_hours,
        capability_generated_at=capability_generated_at,
        rubric_url=rubric.RUBRIC_URL,
    )


def _label_rank(label: str) -> int:
    order = [name for name, _ in reversed(rubric.LABEL_BANDS)]
    return order.index(label)
