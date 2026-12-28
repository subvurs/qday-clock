"""Scoring + gate behaviour for the posture reading (rubric §6–§8)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from qday_clock.core.errors import IngestError
from qday_clock.posture import (
    compute_posture_state,
    load_posture_events,
    load_posture_events_file,
)
from qday_clock.posture.schemas import ActionKind, ActorClass, PostureEvent, SourceKind

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
REPO = Path(__file__).resolve().parents[2]


def _ev(
    actor: str,
    kind: ActionKind,
    *,
    cls: ActorClass = ActorClass.SIGINT_OR_NATIONAL_CYBER_AUTHORITY,
    days_ago: int = 1,
    src: SourceKind = SourceKind.PRIMARY,
    slug: str = "act",
    superseded_by: str | None = None,
) -> PostureEvent:
    when = NOW - timedelta(days=days_ago)
    return PostureEvent(
        event_id=f"{actor}:{slug}:{when.strftime('%Y-%m-%d')}",
        actor=actor,
        actor_class=cls,
        action_kind=kind,
        title=f"{actor} {kind.value}",
        summary="s",
        justification="j",
        url="https://example.org/x",
        published_at=when,
        source_kind=src,
        superseded_by=superseded_by,
    )


def test_single_event_cannot_exceed_one_fifth() -> None:
    st = compute_posture_state([_ev("nsa", ActionKind.EMERGENCY)], now=NOW)
    assert st.posture_reading == pytest.approx(0.2)
    assert st.posture_label == "elevated"
    assert not st.label_capped  # 0.2 is elevated on its own; no cap needed


def test_statement_scores_zero_and_gate_recorded() -> None:
    st = compute_posture_state([_ev("nsa", ActionKind.STATEMENT)], now=NOW)
    assert st.posture_reading == 0.0
    assert st.posture_label == "routine"
    assert any(g["name"] == "StatementZeroGate" for g in st.gates_fired)


def test_dedupe_and_superseded() -> None:
    e = _ev("nsa", ActionKind.ACCELERATION)
    newer = _ev("nsa", ActionKind.BREAKING_CHANGE, slug="act2", superseded_by=e.event_id)
    st = compute_posture_state([e, e, newer], now=NOW)
    names = [g["name"] for g in st.gates_fired]
    assert names.count("EventDedupeGate") == 2  # one duplicate, one superseded
    assert st.n_events_in_window == 1
    assert st.top_contributions[0].event_id == newer.event_id


def test_single_actor_cap() -> None:
    evs = [_ev("nsa", ActionKind.BREAKING_CHANGE, slug=f"a{i}") for i in range(4)]
    evs.append(_ev("ibm", ActionKind.COMMITMENT, cls=ActorClass.ENTERPRISE_VENDOR, slug="rm"))
    st = compute_posture_state(evs, now=NOW)
    cap = [g for g in st.gates_fired if g["name"] == "SingleActorCapGate"]
    assert cap and cap[0]["target"] == "nsa"
    nsa_total = sum(s.contribution for s in st.top_contributions if s.actor == "nsa")
    other = sum(s.contribution for s in st.top_contributions if s.actor != "nsa")
    assert nsa_total == pytest.approx(other, rel=1e-6)  # exactly the 0.5 share


def test_multi_actor_label_cap() -> None:
    # Two actors at breaking_change → reading 0.28 would be 'elevated' anyway;
    # push with emergency so the raw label is 'urgent' and the cap bites.
    evs = [
        _ev("nsa", ActionKind.EMERGENCY, slug="a"),
        _ev("ncsc", ActionKind.EMERGENCY, slug="b"),
        _ev("nsa", ActionKind.STATEMENT, slug="c"),
    ]
    st = compute_posture_state(evs, now=NOW)
    assert st.posture_reading == pytest.approx(0.4)
    assert st.label_capped and st.posture_label == "elevated"
    assert any(g["name"] == "MultiActorLabelGate" for g in st.gates_fired)


def test_decay_and_window() -> None:
    fresh = _ev("nsa", ActionKind.BREAKING_CHANGE, days_ago=10, slug="f")
    half = _ev("ncsc", ActionKind.BREAKING_CHANGE, days_ago=272, slug="h")
    gone = _ev("bsi", ActionKind.BREAKING_CHANGE, days_ago=400, slug="g")
    st = compute_posture_state([fresh, half, gone], now=NOW)
    assert st.n_events_in_window == 2
    by = {s.actor: s for s in st.top_contributions}
    assert by["nsa"].decay == 1.0
    assert by["ncsc"].decay == pytest.approx(0.5027, abs=2e-3)


def test_anti_stiffness_halves_step() -> None:
    evs = [_ev(a, ActionKind.EMERGENCY, slug="x") for a in ("nsa", "ncsc", "bsi", "anssi", "cisa")]
    st = compute_posture_state(evs, now=NOW, previous_reading=0.1)
    # raw would be 1.0; step 0.9 > 0.3 → halved to 0.55
    assert st.posture_reading == pytest.approx(0.55)
    assert any(g["name"] == "AntiStiffnessGate" for g in st.gates_fired)


def test_confidence_band_brackets_reading() -> None:
    evs = [
        _ev("nsa", ActionKind.ACCELERATION, slug="a"),
        _ev(
            "google",
            ActionKind.BREAKING_CHANGE,
            cls=ActorClass.BROWSER_ROOT_PROGRAM_CA_OR_CDN,
            slug="b",
        ),
    ]
    st = compute_posture_state(evs, now=NOW)
    assert st.confidence_band_low <= st.posture_reading <= st.confidence_band_high
    # low = reading minus the largest contribution (google 0.49) / 5
    assert st.confidence_band_low == pytest.approx((0.4) / 5)


#: Reading date for the shipped-file test. Later than every event in the
#: file (the Microsoft record is dated 2026-12-18) and inside the flat
#: 180-day decay plateau for all of them, so no FutureDatedEventGate fires
#: and decay is 1.0 throughout. NOW (2026-12-06) predates the Microsoft
#: record and is kept for the synthetic tests above.
SHIPPED_FILE_NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


def test_shipped_events_file_scores_as_recorded() -> None:
    """The reviewed December 2026 event file under the frozen rubric.

    These numbers are the published reading; they are pinned so a silent
    rubric or data edit is visible. Changing them requires a CHANGELOG
    entry (rubric §10). History: 8 events at the first reading
    (2026-12-06); the Microsoft acceleration record (2026-12-18, added
    2026-12-23) makes 9. Its contribution (0.4 × 0.7 × 1.0 = 0.28) ties
    Cloudflare's and loses the event_id tiebreak, so it is sixth and the
    reading, band and top five are unchanged.
    """
    events = load_posture_events(REPO / "data" / "posture_events.json")
    st = compute_posture_state(events, now=SHIPPED_FILE_NOW)
    assert st.n_events_in_window == 9
    assert st.n_independent_actors == 9
    assert st.posture_reading == pytest.approx(0.458, abs=1e-3)
    assert st.posture_label == "urgent" and not st.label_capped
    assert st.confidence_band_low == pytest.approx(0.346, abs=1e-3)
    assert st.confidence_band_high == pytest.approx(0.698, abs=1e-3)
    fired = {g["name"] for g in st.gates_fired}
    assert fired == {"StatementZeroGate"}
    top_actors = [s.actor for s in st.top_contributions]
    assert set(top_actors) == {
        "Anthropic",
        "OpenAI",
        "Google Chrome Root Program",
        "NSA",
        "Cloudflare",
    }
    assert "Microsoft" not in top_actors


def test_shipped_events_file_carries_review_date() -> None:
    f = load_posture_events_file(REPO / "data" / "posture_events.json")
    assert f.rubric_version == "2026-12-06.2"
    assert f.events_reviewed_at == datetime(2026, 12, 23, tzinfo=UTC)
    assert len(f.events) == 9
    st = compute_posture_state(
        f.events, now=SHIPPED_FILE_NOW, events_reviewed_at=f.events_reviewed_at
    )
    assert st.events_reviewed_at == f.events_reviewed_at


def test_review_date_is_not_a_scoring_input() -> None:
    evs = [_ev("nsa", ActionKind.EMERGENCY), _ev("cisa", ActionKind.ACCELERATION)]
    a = compute_posture_state(evs, now=NOW)
    b = compute_posture_state(evs, now=NOW, events_reviewed_at=NOW - timedelta(days=200))
    assert a.events_reviewed_at is None
    assert b.events_reviewed_at == NOW - timedelta(days=200)
    assert a.posture_reading == b.posture_reading
    assert a.gates_fired == b.gates_fired
    assert a.top_contributions == b.top_contributions


def _events_file(tmp_path: Path, header: dict[str, object]) -> Path:
    body: dict[str, object] = {"version": "1.0", "events": []}
    body.update(header)
    path = tmp_path / "events.json"
    path.write_text(json.dumps(body))
    return path


def test_loader_review_date_absent_is_none(tmp_path: Path) -> None:
    f = load_posture_events_file(_events_file(tmp_path, {}))
    assert f.events_reviewed_at is None and f.events == []


def test_loader_review_date_accepts_date_and_datetime(tmp_path: Path) -> None:
    f = load_posture_events_file(_events_file(tmp_path, {"events_reviewed_at": "2026-12-23"}))
    assert f.events_reviewed_at == datetime(2026, 12, 23, tzinfo=UTC)
    f = load_posture_events_file(
        _events_file(tmp_path, {"events_reviewed_at": "2026-12-23T09:30:00Z"})
    )
    assert f.events_reviewed_at == datetime(2026, 12, 23, 9, 30, tzinfo=UTC)


@pytest.mark.parametrize("raw", ["yesterday", "2026-13-01", 20261223, True])
def test_loader_review_date_malformed_fails_closed(tmp_path: Path, raw: object) -> None:
    with pytest.raises(IngestError):
        load_posture_events_file(_events_file(tmp_path, {"events_reviewed_at": raw}))


def test_loader_rejects_bad_shape(tmp_path: Path) -> None:
    bad = tmp_path / "e.json"
    bad.write_text('{"events": "nope"}')
    with pytest.raises(IngestError):
        load_posture_events(bad)
    with pytest.raises(IngestError):
        load_posture_events(tmp_path / "missing.json")
