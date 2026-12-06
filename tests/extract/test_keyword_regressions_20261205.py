"""Regressions from the 2026-12-05 live-manifest audit.

On the Dec 5 2026 Curator manifest (2,820 articles) the per-axis keyword
gates produced these failures; each case below is a real title from
that manifest (summaries elided) and pins the corrected behaviour.
"""

from __future__ import annotations

import pytest

from qday_clock.extract import (
    axis_error_rate,
    axis_logical_qubits,
    axis_pqc_migration,
    axis_resource_estimate,
)

# --- Axis 5: "crystals" false positives ---------------------------------

PHYSICS_CRYSTAL_TITLES = [
    "Constructing mode-resolved quantum optical models for emitters in photonic crystals",
    "Release-free phononic crystal with strong microwave coupling",
    "Discrete time crystals in disordered anisotropic Heisenberg chains",
    "Diamond optomechanical crystals for high-frequency strain and comb generation",
    "Long-lived quantum memories with rare-earth ions doped in crystals",
]


@pytest.mark.parametrize("title", PHYSICS_CRYSTAL_TITLES)
def test_physics_crystal_papers_do_not_hit_pqc_axis(title: str) -> None:
    assert not axis_pqc_migration.matches(title, "")
    assert axis_pqc_migration.extract(title, "") is None


def test_crystals_kyber_still_matches_pqc_axis() -> None:
    assert axis_pqc_migration.matches("Cloudflare ships CRYSTALS-Kyber in TLS", "")


# --- Axis 5: binding timelines reach standardization tier ---------------


def test_nist_ir_8547_final_is_standardization_tier() -> None:
    title = (
        "NIST Releases Final IR 8547 Establishing Definitive Post-Quantum "
        "Cryptography Transition Timeline and Deprecation Schedules"
    )
    summary = (
        "Classical public-key algorithms will be deprecated after 2030 and disallowed after 2035."
    )
    res = axis_pqc_migration.extract(title, summary)
    assert res is not None
    assert res.severity == "standardization"
    assert res.normalized_value == pytest.approx(0.3)


def test_nsa_cnsa_advisory_is_standardization_tier() -> None:
    title = (
        "NSA Advises Immediate Acceleration of Post-Quantum Cryptography "
        "Transition Ahead of 2027 CNSA 2.0 Procurement Mandate"
    )
    res = axis_pqc_migration.extract(title, "")
    assert res is not None
    assert res.severity == "standardization"


# --- Axis 3: Toffoli-count and "qubits to break" phrasing ----------------


def test_toffoli_phrasing_passes_resource_gate() -> None:
    title = (
        "Reducing RSA-2048 Factoring Resources Below One Billion Toffolis "
        "via LLM-Driven Verifiable Quantum Compilation"
    )
    assert axis_resource_estimate.matches(title, "")


def test_qubits_to_break_phrasing_passes_resource_gate() -> None:
    assert axis_resource_estimate.matches(
        "Alice & Bob Estimates 22,593 Qubits to Break RSA-2048", ""
    )


# --- Axis 1 / Axis 4: logical-rate and code-family vocabulary -----------


def test_hyperbolic_codes_pass_logical_gate() -> None:
    assert axis_logical_qubits.matches(
        "Google Quantum AI & DeepMind Demonstrate Modular Hyperbolic Codes "
        "for Over 30x QEC Overhead Reduction",
        "",
    )


def test_magic_state_cultivation_passes_logical_gate() -> None:
    assert axis_logical_qubits.matches(
        "Efficient and Addressable Magic State Cultivation on High-Rate Codes", ""
    )


def test_logical_error_rate_phrasing_passes_error_gate() -> None:
    title = "Quantinuum Demonstrates 99.9995% Logical Memory Fidelity on Helios"
    summary = (
        "achieving a logical error rate of 5 \u00d7 10-6 per syndrome-extraction "
        "round on a distance-7 code, with a suppression factor of 12"
    )
    assert axis_error_rate.matches(title, summary)
