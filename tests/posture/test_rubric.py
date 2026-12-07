"""Pin the frozen rubric constants to docs/POSTURE_RUBRIC.md.

If either side changes without the other, this fails. Per CLAUDE.md §7
the fix is a rubric version bump documented in CHANGELOG, never a
silent edit here.
"""

from __future__ import annotations

import re
from pathlib import Path

from qday_clock.posture import rubric
from qday_clock.posture.schemas import ActionKind, ActorClass, SourceKind

RUBRIC_MD = Path(__file__).resolve().parents[2] / "docs" / "POSTURE_RUBRIC.md"


def test_rubric_version_matches_document() -> None:
    text = RUBRIC_MD.read_text(encoding="utf-8")
    m = re.search(r"\*\*Rubric version:\*\* `([^`]+)`", text)
    assert m is not None
    assert m.group(1) == rubric.RUBRIC_VERSION


def test_action_scores_match_document() -> None:
    text = RUBRIC_MD.read_text(encoding="utf-8")
    for kind, score in rubric.ACTION_SCORES.items():
        assert re.search(rf"\| {kind.value} \| {score:.1f} \|", text), kind


def test_actor_weights_match_document() -> None:
    text = RUBRIC_MD.read_text(encoding="utf-8")
    for cls, w in rubric.ACTOR_WEIGHTS.items():
        assert re.search(rf"\| {re.escape(cls.value)} \| {w:.1f} \|", text), cls


def test_confidence_decay_window_topk_and_labels() -> None:
    text = RUBRIC_MD.read_text(encoding="utf-8")
    assert rubric.CONFIDENCE[SourceKind.PRIMARY] == 1.0
    assert rubric.CONFIDENCE[SourceKind.SECONDARY_MULTIPLE] == 0.7
    assert rubric.CONFIDENCE[SourceKind.SECONDARY_SINGLE] == 0.4
    assert "`age_days ≤ 180`" in text and rubric.DECAY_FULL_DAYS == 180
    assert "`age_days = 365`" in text and rubric.WINDOW_DAYS == 365
    assert "five largest contributions" in text and rubric.TOP_K == 5
    for label, lower in rubric.LABEL_BANDS:
        assert re.search(rf"\| {label} \| \[{lower:.2f}, ", text), label
    assert rubric.label_for(0.0) == "routine"
    assert rubric.label_for(0.15) == "elevated"
    assert rubric.label_for(0.399) == "elevated"
    assert rubric.label_for(0.40) == "urgent"
    assert rubric.label_for(0.70) == "emergency"
    assert rubric.label_for(1.0) == "emergency"


def test_decay_shape() -> None:
    assert rubric.decay(0) == 1.0
    assert rubric.decay(180) == 1.0
    assert abs(rubric.decay(272.5) - 0.5) < 1e-9
    assert rubric.decay(365) == 0.0
    assert rubric.decay(400) == 0.0


def test_every_enum_member_has_a_constant() -> None:
    assert set(rubric.ACTION_SCORES) == set(ActionKind)
    assert set(rubric.ACTOR_WEIGHTS) == set(ActorClass)
    assert set(rubric.CONFIDENCE) == set(SourceKind)
