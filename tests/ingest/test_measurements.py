"""Measurement archive: byte-identical, keyed by scan date, fail-closed.

Pins: a valid Pre-Q-Day Watch payload is stored verbatim with a provenance
sidecar; an identical re-fetch writes nothing; a different payload for a
held date becomes a variant and never overwrites the original; malformed
payloads are rejected with nothing written; the CLI returns non-zero on
rejection and appends GitHub-style outputs on success.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from qday_clock.ingest.measurements import (
    MeasurementError,
    _main,
    archive_pre_q_day_watch,
    validate_pre_q_day_watch,
)

FETCHED = datetime(2026, 12, 28, 11, 40, tzinfo=UTC)


def _payload(date: str = "2026-12-27", **extra) -> dict:
    body = {
        "updated": "2026-12-28 02:58 UTC",
        "date": date,
        "method_version": "1.3",
        "series": {
            "all": [
                {
                    "date": "2026-12-26",
                    "pq_lock": 0.688,
                    "leaf_p256": 0.365,
                    "ca_p256": 0.214,
                    "ok": 13103,
                },
                {
                    "date": date,
                    "pq_lock": 0.6879,
                    "leaf_p256": 0.358,
                    "ca_p256": 0.2067,
                    "ok": 13098,
                },
            ]
        },
        "groups": [{"group": "all", "ok": 13098, "pq_lock": 0.6879, "ca_p256": 0.2067}],
        "chrome_block_count": 2707,
    }
    body.update(extra)
    return body


def _raw(payload: dict) -> bytes:
    return json.dumps(payload).encode("utf-8")


def test_valid_payload_is_archived_verbatim_with_sidecar(tmp_path: Path) -> None:
    raw = _raw(_payload())
    res = archive_pre_q_day_watch(raw, tmp_path, fetched_at=FETCHED)
    assert res.outcome == "archived" and res.date == "2026-12-27"
    stored = tmp_path / "2026-12-27.json"
    assert stored.read_bytes() == raw  # byte-identical, not re-serialised
    meta = json.loads((tmp_path / "2026-12-27.meta.json").read_text())
    assert meta["sha256"] == hashlib.sha256(raw).hexdigest() == res.sha256
    assert meta["fetched_at"] == "2026-12-28T11:40:00+00:00"
    assert meta["scan_date"] == "2026-12-27" and meta["method_version"] == "1.3"
    assert "SPIES Lab" in meta["attribution"]


def test_identical_refetch_writes_nothing(tmp_path: Path) -> None:
    raw = _raw(_payload())
    archive_pre_q_day_watch(raw, tmp_path, fetched_at=FETCHED)
    before = sorted(p.name for p in tmp_path.iterdir())
    res = archive_pre_q_day_watch(raw, tmp_path, fetched_at=FETCHED.replace(hour=12))
    assert res.outcome == "unchanged"
    assert sorted(p.name for p in tmp_path.iterdir()) == before


def test_different_payload_for_held_date_becomes_variant(tmp_path: Path) -> None:
    first = _raw(_payload())
    archive_pre_q_day_watch(first, tmp_path, fetched_at=FETCHED)
    second = _raw(_payload(chrome_block_count=2700))
    res = archive_pre_q_day_watch(second, tmp_path, fetched_at=FETCHED.replace(hour=15, minute=0))
    assert res.outcome == "variant"
    assert (tmp_path / "2026-12-27.json").read_bytes() == first  # original untouched
    variant = tmp_path / "2026-12-27.variant-20261228T150000Z.json"
    assert variant.read_bytes() == second
    assert (tmp_path / "2026-12-27.variant-20261228T150000Z.meta.json").exists()


@pytest.mark.parametrize(
    "bad",
    [
        b"not json",
        _raw([1, 2, 3]),
        _raw({k: v for k, v in _payload().items() if k != "date"}),
        _raw(_payload(date="27/12/2026")),
        _raw({**_payload(), "series": {"all": []}}),
        _raw({**_payload(), "series": {"all": [{"date": "2026-12-27"}]}}),
        _raw({k: v for k, v in _payload().items() if k != "groups"}),
        _raw({k: v for k, v in _payload().items() if k != "method_version"}),
    ],
)
def test_malformed_payloads_are_rejected_and_nothing_written(tmp_path: Path, bad: bytes) -> None:
    with pytest.raises(MeasurementError):
        archive_pre_q_day_watch(bad, tmp_path, fetched_at=FETCHED)
    assert not any(tmp_path.iterdir()) if tmp_path.exists() else True


def test_validate_returns_scan_date() -> None:
    assert validate_pre_q_day_watch(_payload("2026-12-25")) == "2026-12-25"


def test_cli_rejects_with_nonzero_and_reports_outputs_on_success(tmp_path: Path, capsys) -> None:
    src = tmp_path / "data.json"
    src.write_bytes(b"{}")
    assert _main(["pre-q-day-watch", "--source", str(src), "--dest", str(tmp_path / "arch")]) == 2
    assert "REJECTED" in capsys.readouterr().err
    assert not (tmp_path / "arch").exists() or not any((tmp_path / "arch").iterdir())

    src.write_bytes(_raw(_payload()))
    out = tmp_path / "gh_output.txt"
    assert (
        _main(
            [
                "pre-q-day-watch",
                "--source",
                str(src),
                "--dest",
                str(tmp_path / "arch"),
                "--github-output",
                str(out),
            ]
        )
        == 0
    )
    assert "archived 2026-12-27" in capsys.readouterr().out
    lines = out.read_text().splitlines()
    assert lines[0] == "outcome=archived" and lines[1] == "date=2026-12-27"


def test_shipped_archive_files_validate_and_match_their_sidecars() -> None:
    """Every archived payload in the repo must still parse, validate, and
    hash to its sidecar — the archive is only worth keeping if it is exact."""
    root = Path(__file__).resolve().parents[2] / "data" / "measurements" / "pre_q_day_watch"
    payloads = sorted(p for p in root.glob("*.json") if not p.name.endswith(".meta.json"))
    assert payloads, "archive directory has no payloads"
    for p in payloads:
        raw = p.read_bytes()
        date = validate_pre_q_day_watch(json.loads(raw))
        meta = json.loads(p.with_suffix(".meta.json").read_text())
        assert meta["scan_date"] == date
        assert meta["sha256"] == hashlib.sha256(raw).hexdigest()
        assert p.name.startswith(date)
