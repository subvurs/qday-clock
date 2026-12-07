"""Frozen constants of the pre-registered posture rubric.

Every value here is a transcription of ``docs/POSTURE_RUBRIC.md``. The
rubric file is the authority; this module must not drift from it. A
test (``tests/posture/test_rubric.py``) pins both.
"""

from __future__ import annotations

from typing import Final

from qday_clock.posture.schemas import ActionKind, ActorClass, SourceKind

#: Bumped only with a CHANGELOG entry and a re-score (rubric §10).
RUBRIC_VERSION: Final[str] = "2026-12-06.2"
RUBRIC_URL: Final[str] = "https://icqubit.com/posture.html#rubric"

#: Rubric §3.
ACTION_SCORES: Final[dict[ActionKind, float]] = {
    ActionKind.STATEMENT: 0.0,
    ActionKind.COMMITMENT: 0.2,
    ActionKind.ACCELERATION: 0.4,
    ActionKind.BREAKING_CHANGE: 0.7,
    ActionKind.EMERGENCY: 1.0,
}

#: Ordered tiers, used for the "one tier under-judged" upper band (rubric §6a).
ACTION_ORDER: Final[tuple[ActionKind, ...]] = (
    ActionKind.STATEMENT,
    ActionKind.COMMITMENT,
    ActionKind.ACCELERATION,
    ActionKind.BREAKING_CHANGE,
    ActionKind.EMERGENCY,
)

#: Rubric §4.
ACTOR_WEIGHTS: Final[dict[ActorClass, float]] = {
    ActorClass.SIGINT_OR_NATIONAL_CYBER_AUTHORITY: 1.0,
    ActorClass.FRONTIER_AI_LAB: 0.8,
    ActorClass.BROWSER_ROOT_PROGRAM_CA_OR_CDN: 0.7,
    ActorClass.STANDARDS_BODY: 0.6,
    ActorClass.FINANCIAL_REGULATOR: 0.5,
    ActorClass.ENTERPRISE_VENDOR: 0.2,
    ActorClass.COMMENTATOR: 0.0,
}

#: Rubric §5.
CONFIDENCE: Final[dict[SourceKind, float]] = {
    SourceKind.PRIMARY: 1.0,
    SourceKind.SECONDARY_MULTIPLE: 0.7,
    SourceKind.SECONDARY_SINGLE: 0.4,
}

#: Rubric §6.
DECAY_FULL_DAYS: Final[int] = 180
WINDOW_DAYS: Final[int] = 365
TOP_K: Final[int] = 5

#: Rubric §7.
SINGLE_ACTOR_CAP: Final[float] = 0.5
MULTI_ACTOR_MIN_ACTORS: Final[int] = 3
MULTI_ACTOR_MIN_CONTRIBUTION: Final[float] = 0.2
ANTI_STIFFNESS_MAX_STEP: Final[float] = 0.3

#: Rubric §8 — (label, inclusive lower bound). Checked top-down.
LABEL_BANDS: Final[tuple[tuple[str, float], ...]] = (
    ("emergency", 0.70),
    ("urgent", 0.40),
    ("elevated", 0.15),
    ("routine", 0.0),
)
LABEL_CAP_WHEN_FEW_ACTORS: Final[str] = "elevated"


def decay(age_days: float) -> float:
    """Rubric §6: 1.0 to 180 d, linear to 0.0 at 365 d, excluded after."""
    if age_days < 0:
        # An event dated in the future relative to the reading is a data
        # error, not a stronger signal. Treat as fully current but let
        # the caller's gate record it.
        return 1.0
    if age_days <= DECAY_FULL_DAYS:
        return 1.0
    if age_days >= WINDOW_DAYS:
        return 0.0
    return 1.0 - (age_days - DECAY_FULL_DAYS) / (WINDOW_DAYS - DECAY_FULL_DAYS)


def label_for(reading: float) -> str:
    for name, lower in LABEL_BANDS:
        if reading >= lower:
            return name
    return LABEL_BANDS[-1][0]


def next_tier_score(kind: ActionKind) -> float:
    """Score of the tier one step above ``kind`` (capped at the top)."""
    idx = ACTION_ORDER.index(kind)
    nxt = ACTION_ORDER[min(idx + 1, len(ACTION_ORDER) - 1)]
    return ACTION_SCORES[nxt]
