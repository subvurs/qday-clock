"""Tests for ``qday_clock.refresh`` (the daily refresh recipe as a module).

Pins the defect found 2026-12-05: the YAML recipe called
``compute_clock_state(signals)`` without ``previous_axes_readings``, so
the step-change observers never ran. ``run_refresh`` must (a) pass the
published state's readings through, (b) report per-axis deltas and gates
fired for the PR body, and (c) treat a missing previous state as a cold
start rather than an error.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from qday_clock import refresh
from qday_clock.core.errors import IngestError
from qday_clock.core.schemas import AxisId
from qday_clock.core.signing import SigningKey, sign_payload

ROOT = Path(__file__).resolve().parents[1]
SEEDS = ROOT / "data" / "seed_signals.json"
NOW = datetime(2026, 12, 5, 18, 0, tzinfo=UTC)


def _article(post_id: str, title: str, summary: str, topics: list[str], day: int) -> dict:
    return {
        "post_id": post_id,
        "title": title,
        "url": f"https://example.org/{post_id}",
        "source": "Quantum Computing Report",
        "topics": topics,
        "published_at": f"2026-11-{day:02d}T12:00:00+00:00",
        "relevance_score": 0.9,
        "summary": summary,
    }


def signed_manifest(tmp_path: Path) -> Path:
    """A small signed CuratorManifest with one article per live axis."""
    body = {
        "version": "1.0",
        "generated_at": "2026-12-05T11:00:00+00:00",
        "curator_commit": "c7feba04a2ba0ca25a2eef343854a68b35c91b9a",
        "db_row_counts": {"raw_articles": 6},
        "articles": [
            _article(
                "p1",
                "Quantinuum Demonstrates 99.9995% Logical Memory Fidelity on Helios",
                "logical error rate of 5e-6 per round on a distance-7 code, suppression factor 12",
                ["hardware", "error_correction"],
                1,
            ),
            _article(
                "p2",
                "Vendor announces 1,000 qubit processor",
                "a 1000 physical qubits superconducting processor",
                ["hardware"],
                2,
            ),
            _article(
                "p3",
                "Alice & Bob Estimates 22,593 Qubits to Break RSA-2048",
                "22,593 physical qubits could factor RSA-2048 in 3.14 days",
                ["cryptography"],
                3,
            ),
            _article(
                "p4",
                "Two-qubit gate error of 0.05 % reported on a transmon processor",
                "two-qubit gate error 0.05 % measured",
                ["hardware"],
                4,
            ),
            _article(
                "p5",
                "NIST Releases Final IR 8547 Post-Quantum Cryptography Transition Timeline",
                "classical algorithms deprecated after 2030 and disallowed after 2035",
                ["policy", "cryptography"],
                5,
            ),
            _article(
                "p6",
                "Photonic crystals host long-lived emitters",
                "a photonic crystal cavity with no cryptography content",
                ["hardware"],
                6,
            ),
        ],
    }
    sig, pub = sign_payload(body, SigningKey.generate())
    p = tmp_path / "curator_manifest.json"
    p.write_text(json.dumps({**body, "signature": sig, "signing_pubkey": pub}), encoding="utf-8")
    return p


def test_cold_start_reports_no_previous_and_no_step_gates() -> None:
    rep = refresh.run_refresh(
        seeds_path=SEEDS,
        manifest_path=None,
        previous_state_path=None,
        pinned_pubkey_b64=None,
        now=NOW,
    )
    assert rep.previous_axes is None
    assert rep.n_manifest_signals == 0
    deltas = rep.axis_deltas()
    assert set(deltas) == {a.value for a in AxisId}
    assert all(d is None for (_p, _c, d) in deltas.values())
    md = rep.to_markdown()
    assert "cold start" in md and "No previous clock_state.json" in md


def test_manifest_signals_land_on_expected_axes(tmp_path: Path) -> None:
    rep = refresh.run_refresh(
        seeds_path=SEEDS,
        manifest_path=signed_manifest(tmp_path),
        previous_state_path=None,
        pinned_pubkey_b64=None,
        now=NOW,
    )
    assert rep.n_manifest_articles == 6
    assert rep.n_manifest_signals >= 4
    # the photonic-crystals paper must not reach the PQC axis
    by = rep.signals_by_axis
    assert by.get("pqc_migration", 0) == 1
    assert by.get("resource_estimate", 0) >= 1 and by.get("error_rate", 0) >= 1


def test_previous_state_enables_step_gates(tmp_path: Path) -> None:
    manifest = signed_manifest(tmp_path)
    # First pass: produce a state and write it as the "published" baseline,
    # but with every axis reading forced far from what the refresh will
    # compute so the step observers have something to judge.
    base = refresh.run_refresh(
        seeds_path=SEEDS,
        manifest_path=manifest,
        previous_state_path=None,
        pinned_pubkey_b64=None,
        now=NOW,
    )
    payload = json.loads(base.state.model_dump_json())
    for axis in payload["axes"].values():
        axis["reading"] = 0.95 if axis["reading"] < 0.5 else 0.05
    prev = tmp_path / "clock_state.json"
    prev.write_text(json.dumps(payload))

    rep = refresh.run_refresh(
        seeds_path=SEEDS,
        manifest_path=manifest,
        previous_state_path=prev,
        pinned_pubkey_b64=None,
        now=NOW,
    )
    assert rep.previous_axes is not None
    deltas = rep.axis_deltas()
    assert any(
        d is not None and abs(d) >= refresh.AXIS_DELTA_FLAG for (_p, _c, d) in deltas.values()
    )
    assert rep.flagged_axes()
    names = {g.get("name") for g in rep.gates_fired()}
    # A forced ~0.9 swing must trip at least one step observer.
    assert names & {"MultiSourceConfirmationGate", "AntiStiffnessGate"}, names
    md = rep.to_markdown()
    assert "Gates fired:" in md and "**!**" in md


def test_malformed_previous_state_raises(tmp_path: Path) -> None:
    bad = tmp_path / "clock_state.json"
    bad.write_text("{not json")
    with pytest.raises(IngestError, match="not valid JSON"):
        refresh.run_refresh(
            seeds_path=SEEDS,
            manifest_path=None,
            previous_state_path=bad,
            pinned_pubkey_b64=None,
            now=NOW,
        )


def test_cli_writes_unsigned_state_and_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("QDAY_SIGNING_KEY_B64", raising=False)
    monkeypatch.delenv("QDAY_PINNED_PUBKEY_B64", raising=False)
    manifest = signed_manifest(tmp_path)
    out = tmp_path / "clock_state.json"
    summary = tmp_path / "summary.md"
    rc = refresh.main(
        [
            "--seeds",
            str(SEEDS),
            "--manifest",
            str(manifest),
            "--previous",
            str(tmp_path / "missing.json"),
            "--out",
            str(out),
            "--posture-out",
            str(tmp_path / "posture_state.json"),
            "--summary",
            str(summary),
            "--allow-unsigned",
        ]
    )
    assert rc == 0
    assert out.exists() and summary.exists()
    assert "Q-day Clock refresh" in summary.read_text()


def test_cli_refuses_unsigned_without_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QDAY_SIGNING_KEY_B64", raising=False)
    with pytest.raises(RuntimeError, match="QDAY_SIGNING_KEY_B64"):
        refresh.main(
            [
                "--seeds",
                str(SEEDS),
                "--manifest",
                str(tmp_path / "none.json"),
                "--previous",
                str(tmp_path / "none2.json"),
                "--out",
                str(tmp_path / "o.json"),
                "--posture-out",
                str(tmp_path / "p.json"),
            ]
        )


REPO_ROOT = Path(__file__).resolve().parent.parent
POSTURE_EVENTS = REPO_ROOT / "data" / "posture_events.json"


def test_refresh_computes_posture_and_auto_publishes_when_quiet(tmp_path: Path) -> None:
    manifest = signed_manifest(tmp_path)
    base = refresh.run_refresh(
        seeds_path=SEEDS,
        manifest_path=manifest,
        previous_state_path=None,
        pinned_pubkey_b64=None,
        now=NOW,
        posture_events_path=POSTURE_EVENTS,
        previous_posture_path=None,
    )
    assert base.posture is not None and base.posture.rubric_version
    mode, reasons = base.publish_decision()
    assert mode == "review" and any("cold start" in r for r in reasons)

    prev = tmp_path / "clock_state.json"
    prev.write_text(base.state.model_dump_json())
    prev_posture = tmp_path / "posture_state.json"
    prev_posture.write_text(base.posture.model_dump_json())
    again = refresh.run_refresh(
        seeds_path=SEEDS,
        manifest_path=manifest,
        previous_state_path=prev,
        pinned_pubkey_b64=None,
        now=NOW,
        posture_events_path=POSTURE_EVENTS,
        previous_posture_path=prev_posture,
    )
    mode, reasons = again.publish_decision()
    assert mode == "auto" and reasons == []
    md = again.to_markdown()
    assert "### Posture reading" in md and "### Publish: auto" in md
    assert "* events last reviewed: 2026-12-23 (" in md
    assert again.previous_posture_reading == pytest.approx(base.posture.posture_reading)


def test_refresh_holds_for_review_on_large_clock_step(tmp_path: Path) -> None:
    manifest = signed_manifest(tmp_path)
    base = refresh.run_refresh(
        seeds_path=SEEDS,
        manifest_path=manifest,
        previous_state_path=None,
        pinned_pubkey_b64=None,
        now=NOW,
    )
    payload = json.loads(base.state.model_dump_json())
    payload["clock_hours"] = max(0.0, payload["clock_hours"] - 5.0)
    prev = tmp_path / "clock_state.json"
    prev.write_text(json.dumps(payload))
    rep = refresh.run_refresh(
        seeds_path=SEEDS,
        manifest_path=manifest,
        previous_state_path=prev,
        pinned_pubkey_b64=None,
        now=NOW,
    )
    mode, reasons = rep.publish_decision()
    assert mode == "review"
    assert any("limit 2.0 h" in r for r in reasons)
    assert "### Publish: review" in rep.to_markdown()


def test_cli_writes_posture_state_and_outputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("QDAY_SIGNING_KEY_B64", raising=False)
    monkeypatch.delenv("QDAY_PINNED_PUBKEY_B64", raising=False)
    gh_out = tmp_path / "gh_output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh_out))
    manifest = signed_manifest(tmp_path)
    out = tmp_path / "clock_state.json"
    pout = tmp_path / "posture_state.json"
    rc = refresh.main(
        [
            "--seeds",
            str(SEEDS),
            "--manifest",
            str(manifest),
            "--previous",
            str(tmp_path / "missing.json"),
            "--out",
            str(out),
            "--posture-out",
            str(tmp_path / "posture_state.json"),
            "--posture-events",
            str(POSTURE_EVENTS),
            "--posture-out",
            str(pout),
            "--allow-unsigned",
        ]
    )
    assert rc == 0
    assert pout.exists()
    text = gh_out.read_text()
    assert "publish_mode=review" in text  # cold start
    assert "posture_label=" in text and "posture_reading=" in text


def test_manifest_staleness_canary(tmp_path: Path) -> None:
    manifest = signed_manifest(tmp_path)
    rep = refresh.run_refresh(
        seeds_path=SEEDS,
        manifest_path=manifest,
        previous_state_path=None,
        pinned_pubkey_b64=None,
        now=NOW,
    )
    assert rep.manifest_age_hours() is not None
    fresh = rep.manifest_stale()
    # Age the manifest artificially past the limit and the canary trips.
    old = rep.manifest_generated_at
    rep.manifest_generated_at = (
        datetime.fromisoformat(old) - timedelta(hours=refresh.MANIFEST_STALE_HOURS + 1)
    ).isoformat()
    assert rep.manifest_stale() is True
    assert "CURATOR STALE" in rep.to_markdown()
    rep.manifest_generated_at = old
    assert rep.manifest_stale() is fresh


def test_refresh_ages_manifest_signals_by_publication_date(tmp_path: Path) -> None:
    """End-to-end through ``run_refresh``: a manifest article published 30
    months before the reading must be decayed by StaleSignalGate even
    though the refresh ingests it today. Pins the 2026-12-27 fix — the
    gate previously aged ``observed_at``, which the refresh sets to
    ``now``, so it had never fired on a live reading."""
    old_pub = (NOW - timedelta(days=900)).isoformat()
    body = {
        "version": "1.0",
        "generated_at": NOW.isoformat(),
        "curator_commit": "c7feba04a2ba0ca25a2eef343854a68b35c91b9a",
        "db_row_counts": {"raw_articles": 1},
        "articles": [
            {
                "post_id": "old-1",
                "title": "Vendor announces 1,000 qubit processor",
                "url": "https://example.org/old-1",
                "source": "Vendor Wire",
                "topics": ["hardware"],
                "published_at": old_pub,
                "relevance_score": 0.9,
                "summary": "a 1000 physical qubits superconducting processor",
            }
        ],
    }
    sig, pub = sign_payload(body, SigningKey.generate())
    p = tmp_path / "curator_manifest.json"
    p.write_text(json.dumps({**body, "signature": sig, "signing_pubkey": pub}), encoding="utf-8")
    rep = refresh.run_refresh(
        seeds_path=SEEDS,
        manifest_path=p,
        previous_state_path=None,
        pinned_pubkey_b64=None,
        now=NOW,
    )
    assert rep.n_manifest_signals == 1
    stale = [g for g in rep.state.gates_fired if g["name"] == "StaleSignalGate" and g["fired"]]
    assert stale, f"StaleSignalGate did not fire: {rep.state.gates_fired}"
    expected = 1.0 - (900 - 18 * 30) / (36 * 30 - 18 * 30)
    assert any(abs(g["multiplier"] - expected) < 1e-9 for g in stale)
