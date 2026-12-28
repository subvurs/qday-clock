"""Daily archive of external measurement series the clock may later read.

First series: **Pre-Q-Day Watch** (SPIES Lab, Texas A&M; arXiv:2612.25886),
a daily TLS scan of ~15,000 sites for post-quantum key exchange and for
P-256 CA chains Chrome will distrust on 2027-03-15. Its published
``data.json`` carries the whole series to date, but the repository that
serves it holds a single commit replaced every day, so the file is the
only history and a missed day is gone. We fetch it once a day from the
refresh workflow and keep it here, byte-identical, with a provenance
sidecar.

Nothing in the clock reads these files yet. Using them as a signal is a
methodology change (a measured-series signal class with its own anchor
map) and gets its own pre-registration before any reading depends on it.

Layout under ``data/measurements/pre_q_day_watch/``::

    2026-12-27.json          exact bytes as served (keyed by the payload's
                             own ``date`` = the scan date)
    2026-12-27.meta.json     fetched_at, source_url, sha256, size
    2026-12-27.variant-<utc>.json / .meta.json
                             only if the tracker later re-serves a
                             different payload for a date we already hold

Fail-closed: a payload that is not the expected shape is rejected and
nothing is written. The caller (the workflow step) is soft-fail: an
outage never blocks the clock.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

PRE_Q_DAY_WATCH_URL = "https://spies-at-tamu.github.io/pre-q-day-watch/data.json"
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class MeasurementError(ValueError):
    """The payload is not the series we expect (nothing is written)."""


@dataclass(frozen=True)
class ArchiveResult:
    outcome: str  # "archived" | "unchanged" | "variant"
    date: str
    path: str
    sha256: str
    size: int

    def to_dict(self) -> dict:
        return asdict(self)


def validate_pre_q_day_watch(payload: object) -> str:
    """Return the payload's scan date after checking the shape we rely on.

    Required: top-level object with ``date`` (YYYY-MM-DD), ``updated``,
    ``method_version``, ``series.all`` (non-empty list of rows carrying
    ``date``, ``pq_lock`` and ``ca_p256``) and ``groups`` (list). Anything
    else raises :class:`MeasurementError`.
    """
    if not isinstance(payload, dict):
        raise MeasurementError("payload is not a JSON object")
    date = payload.get("date")
    if not isinstance(date, str) or not _DATE_RE.match(date):
        raise MeasurementError(f"missing or malformed 'date': {date!r}")
    for key in ("updated", "method_version"):
        if not payload.get(key):
            raise MeasurementError(f"missing '{key}'")
    series = payload.get("series")
    if not isinstance(series, dict) or not isinstance(series.get("all"), list) or not series["all"]:
        raise MeasurementError("missing or empty 'series.all'")
    for row in series["all"]:
        if not isinstance(row, dict) or not all(k in row for k in ("date", "pq_lock", "ca_p256")):
            raise MeasurementError("a 'series.all' row lacks date/pq_lock/ca_p256")
    if not isinstance(payload.get("groups"), list):
        raise MeasurementError("missing 'groups'")
    return date


def archive_pre_q_day_watch(
    raw: bytes,
    dest: Path,
    *,
    fetched_at: datetime,
    source_url: str = PRE_Q_DAY_WATCH_URL,
) -> ArchiveResult:
    """Store ``raw`` (the served bytes) under ``dest`` keyed by its scan date.

    * new date → ``<date>.json`` + ``<date>.meta.json`` → ``archived``
    * same date, identical bytes → nothing written → ``unchanged``
    * same date, different bytes → ``<date>.variant-<utc>.json`` (+meta),
      the original is never overwritten → ``variant``
    """
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MeasurementError(f"payload is not UTF-8 JSON: {exc}") from exc
    date = validate_pre_q_day_watch(payload)
    digest = hashlib.sha256(raw).hexdigest()
    dest.mkdir(parents=True, exist_ok=True)
    primary = dest / f"{date}.json"
    if primary.exists():
        if hashlib.sha256(primary.read_bytes()).hexdigest() == digest:
            return ArchiveResult("unchanged", date, str(primary), digest, len(raw))
        stamp = fetched_at.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
        target = dest / f"{date}.variant-{stamp}.json"
        outcome = "variant"
    else:
        target = primary
        outcome = "archived"
    target.write_bytes(raw)
    meta = {
        "series": "pre_q_day_watch",
        "scan_date": date,
        "fetched_at": fetched_at.astimezone(UTC).isoformat(timespec="seconds"),
        "source_url": source_url,
        "sha256": digest,
        "size_bytes": len(raw),
        "method_version": payload.get("method_version"),
        "updated": payload.get("updated"),
        "attribution": (
            "Pre-Q-Day Watch, SPIES Lab, Texas A&M University "
            "(Wang & Saxena, arXiv:2612.25886, CC BY 4.0)"
        ),
    }
    target.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return ArchiveResult(outcome, date, str(target), digest, len(raw))


def _main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Archive an external measurement payload (fail-closed)."
    )
    sub = ap.add_subparsers(dest="series", required=True)
    p = sub.add_parser("pre-q-day-watch", help="Archive a downloaded Pre-Q-Day Watch data.json")
    p.add_argument("--source", type=Path, required=True, help="Downloaded data.json")
    p.add_argument("--dest", type=Path, default=Path("data/measurements/pre_q_day_watch"))
    p.add_argument("--source-url", default=PRE_Q_DAY_WATCH_URL)
    p.add_argument(
        "--github-output", type=Path, default=None, help="Append outcome/date/path lines here"
    )
    args = ap.parse_args(argv)
    try:
        result = archive_pre_q_day_watch(
            args.source.read_bytes(),
            args.dest,
            fetched_at=datetime.now(tz=UTC),
            source_url=args.source_url,
        )
    except (OSError, MeasurementError) as exc:
        print(f"measurements: REJECTED ({exc}); nothing written", file=sys.stderr)
        return 2
    print(
        f"measurements: {result.outcome} {result.date} -> {result.path} "
        f"({result.size} bytes, sha256 {result.sha256[:12]})"
    )
    if args.github_output is not None:
        with args.github_output.open("a", encoding="utf-8") as fh:
            fh.write(f"outcome={result.outcome}\ndate={result.date}\npath={result.path}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
