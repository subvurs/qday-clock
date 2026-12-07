"""Adversarial fixture — DemonstrationGate (0.3.3, 2026-12-07).

Attack scenario: a decoder or simulation preprint reports "20 logical
qubits" from a numerical study. Tagged ``hardware`` by the Curator's
thematic topic model and phrased "we demonstrate", it used to count on
axis 1 exactly like a measured device result, and on the 2026-12-06
manifest such papers supplied a third of axis-1 signals at readings up
to 0.7.

Expectation: on the demonstration axes (1, 2, 4) any signal whose
evidence class is neither HARDWARE nor ROADMAP is down-weighted to
``theory_weight`` (0.25) of a measured signal's weight. HARDWARE passes
untouched; ROADMAP is left to RoadmapWeightCapGate; axes 3 and 5 are
not gated.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from qday_clock.core.schemas import AxisId, EvidenceClass, Signal
from qday_clock.score.axes import aggregate_axis
from qday_clock.score.gates import DEMONSTRATION_AXES, DemonstrationGate

_NOW = datetime(2026, 12, 7, tzinfo=UTC)


def _sig(
    *,
    axis: AxisId = AxisId.LOGICAL_QUBITS,
    evidence_class: EvidenceClass,
    normalized_value: float,
    signal_id: str,
    source: str = "arXiv Quantum Physics",
) -> Signal:
    return Signal(
        signal_id=signal_id,
        axis=axis,
        title="t",
        summary="s",
        source=source,
        url=None,
        published_at=_NOW,
        observed_at=_NOW,
        evidence_class=evidence_class,
        raw_value=1.0,
        normalized_value=normalized_value,
        confidence=1.0,
    )


def test_theory_on_demonstration_axis_fires() -> None:
    gate = DemonstrationGate()
    v = gate.check(_sig(evidence_class=EvidenceClass.THEORY, normalized_value=0.7, signal_id="a"))
    assert v.fired is True and v.multiplier == pytest.approx(0.25)
    v = gate.check(
        _sig(evidence_class=EvidenceClass.SIMULATION, normalized_value=0.7, signal_id="b")
    )
    assert v.fired is True


def test_hardware_and_roadmap_pass_through() -> None:
    gate = DemonstrationGate()
    for ec in (EvidenceClass.HARDWARE, EvidenceClass.ROADMAP):
        v = gate.check(_sig(evidence_class=ec, normalized_value=0.7, signal_id=ec.value))
        assert v.fired is False and v.multiplier == 1.0


def test_non_demonstration_axes_not_gated() -> None:
    gate = DemonstrationGate()
    for axis in (AxisId.RESOURCE_ESTIMATE, AxisId.PQC_MIGRATION):
        assert axis not in DEMONSTRATION_AXES
        v = gate.check(
            _sig(
                axis=axis, evidence_class=EvidenceClass.THEORY, normalized_value=0.7, signal_id="x"
            )
        )
        assert v.fired is False


def test_aggregate_weights_theory_at_a_quarter() -> None:
    """One measured 0.2 and one simulated 0.7 on axis 1: without the gate
    the mean is 0.45; with it the simulated paper carries a quarter of
    the weight → (0.2 + 0.25·0.7) / 1.25 = 0.30."""
    sigs = [
        _sig(
            evidence_class=EvidenceClass.HARDWARE,
            normalized_value=0.2,
            signal_id="hw",
            source="Google",
        ),
        _sig(evidence_class=EvidenceClass.SIMULATION, normalized_value=0.7, signal_id="sim"),
    ]
    ungated, _ = aggregate_axis(AxisId.LOGICAL_QUBITS, sigs)
    gated, verdicts = aggregate_axis(
        AxisId.LOGICAL_QUBITS, sigs, demonstration_gate=DemonstrationGate()
    )
    assert ungated.reading == pytest.approx(0.45)
    assert gated.reading == pytest.approx(0.30)
    assert [v.name for v in verdicts] == ["DemonstrationGate"]
    assert verdicts[0].target == "sim"


def test_all_theory_axis_reads_their_mean_not_zero() -> None:
    """Symmetric weighting: if every signal is theory the axis still reads
    their mean (weak evidence is not no evidence)."""
    sigs = [
        _sig(evidence_class=EvidenceClass.THEORY, normalized_value=0.6, signal_id="a"),
        _sig(
            evidence_class=EvidenceClass.THEORY,
            normalized_value=0.4,
            signal_id="b",
            source="arXiv CS",
        ),
    ]
    gated, _ = aggregate_axis(AxisId.LOGICAL_QUBITS, sigs, demonstration_gate=DemonstrationGate())
    assert gated.reading == pytest.approx(0.5)
