"""Regressions for the 2026-12-07 fixes (CHANGELOG 0.3.1).

1. Resource-estimate texts no longer produce axis-1 / axis-2 signals
   unless they also report a device result (Jacobi-symbol factoring
   paper; Alice & Bob RSA-2048 estimate).
2. An arXiv preprint tagged ``hardware`` by the Curator is HARDWARE
   evidence only when it reports something done on a device.
3. "1900 logical qubits" is read as 1900, not 900.
4. Axis-5 bare mentions yield no signal; tiered phrases still do.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from qday_clock.core.schemas import CuratorArticleRef, EvidenceClass
from qday_clock.extract import axis_logical_qubits, axis_physical_scaling
from qday_clock.extract.classifier import (
    _classify_evidence,
    classify_article_axis1,
    classify_article_axis2,
    classify_article_axis3,
    classify_article_axis5,
)

OBS = datetime(2026, 12, 7, tzinfo=UTC)

JACOBI_TITLE = "Improved quantum algorithm for factoring integers with Jacobi symbol"
JACOBI_SUMMARY = (
    "Building on earlier works we have designed an improved factoring algorithm with "
    "half as many qubits and half as many Toffoli gates. Based on a simple analysis of "
    "fault-tolerant superconducting architectures, we expect quantum advantage for "
    "factoring numbers with about 960 bits: quantum architectures need under an hour to "
    "under a day and about 1900 logical qubits."
)


def _art(title: str, summary: str, *, source: str = "arXiv Quantum Physics", topics=None):
    return CuratorArticleRef(
        post_id="p1",
        title=title,
        url="https://example.org",
        source=source,
        topics=topics or ["algorithms", "cryptography", "error_correction", "hardware"],
        published_at=OBS,
        relevance_score=1.0,
        summary=summary,
    )


def test_jacobi_paper_is_not_an_axis1_signal() -> None:
    assert axis_logical_qubits.extract(JACOBI_TITLE, JACOBI_SUMMARY) is None
    assert classify_article_axis1(_art(JACOBI_TITLE, JACOBI_SUMMARY), observed_at=OBS) is None


def test_jacobi_paper_is_theory_not_hardware() -> None:
    assert _classify_evidence(_art(JACOBI_TITLE, JACOBI_SUMMARY)) is EvidenceClass.THEORY


def test_four_digit_logical_count_is_read_whole() -> None:
    # Demonstration language present, so the guard does not apply; the
    # count itself must be 1900 (pre-fix regex read the trailing "900").
    res = axis_logical_qubits.extract(
        "Record logical memory",
        "We demonstrate 1900 logical qubits held below threshold on our processor.",
    )
    assert res is not None and res.n_logical == 1900


def test_rsa_resource_estimate_is_not_a_scaling_signal_but_still_axis3() -> None:
    title = "Alice & Bob Estimates 22,593 Qubits to Break RSA-2048"
    summary = (
        "The company's resource estimate finds that 22,593 cat qubits would be enough to "
        "factor RSA-2048 in under a week on its proposed architecture."
    )
    art = _art(title, summary, source="The Quantum Insider", topics=["hardware", "cryptography"])
    assert axis_physical_scaling.extract(title, summary) is None
    assert classify_article_axis2(art, observed_at=OBS) is None
    sig3 = classify_article_axis3(art, observed_at=OBS)
    assert sig3 is not None and sig3.normalized_value == pytest.approx(1.0)


def test_demonstrated_hardware_still_counts() -> None:
    title = "Google: surface code distance-7 logical qubit below threshold"
    summary = (
        "Google Quantum AI demonstrated a distance-7 surface code logical qubit operating "
        "below threshold on the Willow processor."
    )
    res = axis_logical_qubits.extract(title, summary)
    assert res is not None and res.distance == 7
    art = _art(title, summary, source="arXiv Quantum Physics", topics=["hardware"])
    assert _classify_evidence(art) is EvidenceClass.HARDWARE


def test_press_report_keeps_hardware_class_without_demo_verbs() -> None:
    art = _art(
        "IBM Condor 1,121 qubit processor",
        "Hardware and calibration in one release.",
        source="Quantum Computing Report",
        topics=["hardware"],
    )
    assert _classify_evidence(art) is EvidenceClass.HARDWARE


def test_axis5_tiered_phrase_still_signals_but_mention_does_not() -> None:
    tiered = _art(
        "Cloudflare piloting ML-KEM in TLS 1.3",
        "Pilot deployment of hybrid key exchange.",
        source="Cloudflare",
        topics=["cryptography"],
    )
    bare = _art(
        "Vendor comments on post-quantum readiness",
        "A statement about ML-KEM with no deployment action.",
        source="Vendor PR",
        topics=["cryptography"],
    )
    assert classify_article_axis5(tiered, observed_at=OBS) is not None
    assert classify_article_axis5(bare, observed_at=OBS) is None


def test_numerical_we_demonstrate_preprint_is_theory() -> None:
    """0.3.3: generic 'we demonstrate' no longer makes a preprint HARDWARE."""
    art = _art(
        "Real-time decoder for a MegaQuOp quantum computer",
        "We demonstrate numerically that our decoder sustains 20 logical qubits "
        "below threshold in simulation.",
        source="arXiv Quantum Physics",
        topics=["hardware", "error_correction"],
    )
    assert _classify_evidence(art) is EvidenceClass.THEORY


def test_named_processor_preprint_stays_hardware() -> None:
    art = _art(
        "Entangled logical qubits on a superconducting quantum processor",
        "We encode and entangle logical qubits on a 72-qubit superconducting processor "
        "and measure the logical error rate.",
        source="arXiv Quantum Physics",
        topics=["hardware", "error_correction"],
    )
    assert _classify_evidence(art) is EvidenceClass.HARDWARE
