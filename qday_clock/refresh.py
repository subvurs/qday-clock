"""Daily refresh: seeds + Curator manifest → signed ``clock_state.json``.

This is the code the ``refresh.yml`` workflow runs. Until 2026-12-05 the
recipe lived inline in the YAML and called ``compute_clock_state(signals)``
with no ``previous_axes_readings``. That silently disabled the two
step-change observers (``MultiSourceConfirmationGate``,
``AntiStiffnessGate``): between the Jul 23 published state and the Dec 5
refresh, ``resource_estimate`` moved 0.58 → 0.75 and ``physical_scaling``
0.03 → 0.11 and no gate fired, while the PR body asked the reviewer
"Did any gate fire?". ``build.py`` had always passed the previous state;
the refresh path had not.

Moving the recipe into a module makes it testable and gives the PR body
a per-axis delta table and the list of gates that fired, which is what
the human gate actually needs to read.

Usage (from the repo root)::

    python -m qday_clock.refresh \
        --seeds data/seed_signals.json \
        --manifest _refresh/curator_manifest.json \
        --previous site/data/clock_state.json \
        --out site/data/clock_state.json \
        --summary _refresh/summary.md

Signing key comes from ``$QDAY_SIGNING_KEY_B64`` (refuses to write an
unsigned state, same as before). ``$QDAY_PINNED_PUBKEY_B64`` pins the
Curator manifest key; if unset the manifest's own key is trusted and
the summary says so.
"""

from __future__ import annotations

import argparse
import base64
import os
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from qday_clock.build import _load_previous_axes_readings
from qday_clock.core.schemas import AxisId, ClockState, Signal
from qday_clock.core.signing import SigningKey
from qday_clock.extract.classifier import classify_manifest
from qday_clock.ingest.curator_client import fetch_manifest
from qday_clock.ingest.seed_signals import load_seed_signals
from qday_clock.render.manifest import write_signed_manifest
from qday_clock.score.clock import compute_clock_state

# Axis moves at or above this size are called out in the summary. Matches
# the review question in refresh.yml ("Did any axis move > 0.05?").
AXIS_DELTA_FLAG = 0.05


@dataclass
class RefreshReport:
    """Everything the PR body / email / tests need from one refresh."""

    state: ClockState
    previous_axes: dict[str, float] | None
    n_seed_signals: int
    n_manifest_signals: int
    n_manifest_articles: int
    manifest_generated_at: str | None
    manifest_curator_commit: str | None
    pinned_pubkey: bool
    signals_by_axis: dict[str, int] = field(default_factory=dict)

    # --- derived ---------------------------------------------------------

    def axis_deltas(self) -> dict[str, tuple[float | None, float, float | None]]:
        """``{axis: (previous, current, delta)}``; delta is None on cold start."""
        out: dict[str, tuple[float | None, float, float | None]] = {}
        for axis in AxisId:
            key = axis.value
            cur = self.state.axes[key].reading
            prev = (self.previous_axes or {}).get(key)
            out[key] = (prev, cur, None if prev is None else cur - prev)
        return out

    def gates_fired(self) -> list[dict[str, Any]]:
        return [g for g in self.state.gates_fired if isinstance(g, dict) and g.get("fired")]

    def flagged_axes(self) -> list[str]:
        return [
            k
            for k, (_p, _c, d) in self.axis_deltas().items()
            if d is not None and abs(d) >= AXIS_DELTA_FLAG
        ]

    def to_markdown(self) -> str:
        s = self.state
        lines = [
            "## Q-day Clock refresh",
            "",
            f"* clock_hours: **{s.clock_hours:.2f}** h to midnight "
            f"(score {s.clock_score:.4f}, band "
            f"{s.confidence_band_hours_low:.1f}–{s.confidence_band_hours_high:.1f} h)",
            f"* signals: {self.n_seed_signals} seed + {self.n_manifest_signals} from "
            f"{self.n_manifest_articles} Curator articles"
            + (
                f" (manifest {self.manifest_generated_at}, curator commit "
                f"{(self.manifest_curator_commit or '')[:12]})"
                if self.manifest_generated_at
                else ""
            ),
            "* manifest key: "
            + ("pinned" if self.pinned_pubkey else "NOT pinned — trusted the manifest’s own key"),
            "",
            "| axis | previous | now | delta | signals |",
            "|---|---|---|---|---|",
        ]
        for key, (prev, cur, delta) in self.axis_deltas().items():
            flag = " **!**" if delta is not None and abs(delta) >= AXIS_DELTA_FLAG else ""
            lines.append(
                f"| {key} | {'—' if prev is None else f'{prev:.3f}'} | {cur:.3f} | "
                f"{'cold start' if delta is None else f'{delta:+.3f}'}{flag} | "
                f"{self.signals_by_axis.get(key, 0)} |"
            )
        fired = self.gates_fired()
        lines += ["", f"### Gates fired: {len(fired)}"]
        if fired:
            for g in fired:
                target = str(g.get("target", ""))[:16]
                lines.append(f"* `{g.get('name')}` on `{target}`: {g.get('reason', '')}")
        else:
            lines.append("* none")
        if self.previous_axes is None:
            lines += [
                "",
                "_No previous clock_state.json found: step-change gates "
                "(MultiSourceConfirmation, AntiStiffness) could not run._",
            ]
        return "\n".join(lines) + "\n"


def run_refresh(
    *,
    seeds_path: Path,
    manifest_path: Path | None,
    previous_state_path: Path | None,
    pinned_pubkey_b64: str | None,
    now: datetime | None = None,
) -> RefreshReport:
    """Compute a fresh ``ClockState`` (unsigned) and its report.

    ``previous_state_path`` is the currently published state; its per-axis
    readings are handed to ``compute_clock_state`` so the step-change
    gates run. A missing file is a cold start (reported, not an error); a
    malformed one raises, per CLAUDE.md §8.
    """
    observed_at = now or datetime.now(tz=UTC)
    signals: list[Signal] = list(load_seed_signals(seeds_path))
    n_seed = len(signals)

    n_articles = 0
    generated_at = None
    commit = None
    manifest_signals: list[Signal] = []
    if manifest_path is not None and manifest_path.exists():
        m = fetch_manifest(manifest_path, expected_pubkey=pinned_pubkey_b64 or None)
        manifest_signals = classify_manifest(m, observed_at=observed_at)
        n_articles = len(m.articles)
        generated_at = m.generated_at.isoformat()
        commit = m.curator_commit
    signals.extend(manifest_signals)

    previous = (
        _load_previous_axes_readings(previous_state_path)
        if previous_state_path is not None
        else None
    )

    state = compute_clock_state(
        signals,
        now=observed_at,
        previous_axes_readings=previous,
    )

    by_axis: dict[str, int] = {}
    for s in signals:
        by_axis[s.axis.value] = by_axis.get(s.axis.value, 0) + 1

    return RefreshReport(
        state=state,
        previous_axes=previous,
        n_seed_signals=n_seed,
        n_manifest_signals=len(manifest_signals),
        n_manifest_articles=n_articles,
        manifest_generated_at=generated_at,
        manifest_curator_commit=commit,
        pinned_pubkey=bool(pinned_pubkey_b64),
        signals_by_axis=by_axis,
    )


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Recompute and sign clock_state.json")
    p.add_argument("--seeds", type=Path, default=Path("data/seed_signals.json"))
    p.add_argument("--manifest", type=Path, default=Path("_refresh/curator_manifest.json"))
    p.add_argument(
        "--previous",
        type=Path,
        default=Path("site/data/clock_state.json"),
        help="Currently published state (step-change baseline)",
    )
    p.add_argument("--out", type=Path, default=Path("site/data/clock_state.json"))
    p.add_argument(
        "--summary",
        type=Path,
        default=None,
        help="Write a markdown report here (used as the PR body)",
    )
    p.add_argument(
        "--allow-unsigned",
        action="store_true",
        help="Dev only: write without a signature when no key is set",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    report = run_refresh(
        seeds_path=args.seeds,
        manifest_path=args.manifest,
        previous_state_path=args.previous,
        pinned_pubkey_b64=os.environ.get("QDAY_PINNED_PUBKEY_B64") or None,
    )

    key_b64 = os.environ.get("QDAY_SIGNING_KEY_B64")
    if key_b64:
        signing_key = SigningKey.from_bytes(base64.b64decode(key_b64))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        sha = write_signed_manifest(report.state, args.out, signing_key)
        print(f"refresh: wrote {args.out} canonical_sha={sha[:12]}")
    elif args.allow_unsigned:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report.state.model_dump_json(indent=2), encoding="utf-8")
        print(f"refresh: wrote UNSIGNED {args.out} (--allow-unsigned)")
    else:
        raise RuntimeError(
            "QDAY_SIGNING_KEY_B64 is not set; refusing to write an unsigned "
            "clock_state.json. See refresh.yml signing note."
        )

    if args.summary is not None:
        args.summary.parent.mkdir(parents=True, exist_ok=True)
        args.summary.write_text(report.to_markdown(), encoding="utf-8")

    s = report.state
    flagged = ",".join(report.flagged_axes()) or "-"
    print(
        f"refresh: clock_score={s.clock_score:.4f} clock_hours={s.clock_hours:.2f} "
        f"gates_fired={len(report.gates_fired())} flagged_axes={flagged}"
    )
    gh_output = os.environ.get("GITHUB_OUTPUT")
    if gh_output:
        with open(gh_output, "a", encoding="utf-8") as fh:
            fh.write(f"clock_score={s.clock_score:.4f}\n")
            fh.write(f"clock_hours={s.clock_hours:.2f}\n")
            fh.write(f"gates_fired={len(report.gates_fired())}\n")
            fh.write(f"flagged_axes={flagged}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
