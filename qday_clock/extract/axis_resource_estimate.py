"""Axis 3 — Algorithmic / resource-estimate extractor (weight 0.30).

Tracks the Shor-vulnerable public-key channel plus the AES/Grover
sub-channel against the threat-modelled primitives (per
``THREAT_MODEL.md``, which lists RSA-2048 **and** ECC-256 as *primary*
Shor targets tracked under this same axis):

* **Shor against RSA-2048 or ECC-256** — physical-qubit / time resource
  estimates for factoring RSA-2048 or solving the 256-bit elliptic-curve
  discrete-log problem (secp256k1 / P-256). Both primitives are
  Shor-vulnerable and, per THREAT_MODEL.md, carry *roughly comparable*
  leading-order resource estimates, so they share one anchor map.
  Anchored to Gidney-Ekera 2019 (~20M physical qubits, ~8 hours);
  successor estimates (Gidney 2025 RSA ~1M noisy qubits; Google Quantum
  AI 2026 ECDLP-256 <500k physical qubits) shift the reading upward.
* **Grover against AES-128** — sub-channel, folded with a 0.3
  sub-weight inside this axis so a "Grover weakens AES-128"
  announcement contributes at most ``0.3`` to the axis reading. This
  matches the framing of AES being *weakened* (effective security
  ~2⁶⁴) rather than broken outright.

Anchor map (Shor channel) from METHODOLOGY.md §3 Axis 3:

- ``0.0`` ← 20,000,000 qubits OR 8 hours (Gidney-Ekera baseline)
- ``0.5`` ← ≤ 1,000,000 qubits OR ≤ 1 hour
- ``1.0`` ← ≤ 100,000 qubits OR ≤ 1 minute

The qubit anchors are defined on **physical** qubit counts. Logical
qubit counts (e.g. the ECC-256 paper's "~1,450 logical qubits") are the
job of Axis 1, not this axis, and are deliberately *not* fed to the
physical anchor map — see :func:`_extract_qubits`.

Anchor map (AES sub-channel):

- ``0.0`` ← theoretical Grover-on-AES-128 baseline (2⁶⁴ queries,
  no practical advantage announced)
- ``0.5`` ← constant-factor or T-count improvement on Grover-on-AES-128
- ``1.0`` ← AES-128 practically broken

Per CLAUDE.md §10, fail-conservative: returns ``None`` when keywords
hit but no extractable numeric value or no sub-channel claim is found.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from qday_clock.extract.keywords import RESOURCE_ESTIMATE_KEYWORDS, keyword_hit

#: Sub-weight applied to AES-only signals — fold AES contribution to
#: at most 0.3 of the axis. See module docstring + METHODOLOGY.md §3.
AES_SUB_WEIGHT: float = 0.3

# Magnitude suffix → multiplier. Lower-cased before lookup.
_MAGNITUDE_SUFFIXES: dict[str, float] = {
    "k": 1e3,
    "thousand": 1e3,
    "m": 1e6,
    "million": 1e6,
    "b": 1e9,
    "billion": 1e9,
}

# "20 million qubits", "1.5 million qubits", "100,000 qubits",
# "100k qubits", "20M qubits", "100,000 physical qubits",
# "less than a million noisy qubits" (indefinite article → 1),
# "500,000 error-corrected qubits".
#
# The optional adjective group admits physical-class qualifiers
# (physical / noisy / error-corrected) but deliberately NOT "logical":
# logical-qubit counts are Axis 1's domain and are a different scale
# from the physical anchor map used here.
_QUBITS_TO_FACTOR_PATTERN = re.compile(
    r"(\d+(?:[\.,]\d+)?|an?)\s*"
    r"(million|billion|thousand|k|m|b)?\s*"
    r"(?:(?:physical|noisy|error[\s-]?corrected)\s+)?"
    r"qubits"
    r"(?:\s+(?:to\s+)?(?:factor|break|attack))?",
    re.IGNORECASE,
)

# Time-to-factor patterns.
#
# The number must not be glued to a preceding word character, hyphen or
# dot: on 2026-12-21 the hours pattern read the CPU model "Intel Core
# i5-10300H" (IACR ePrint 2026/3384, a classical ML-KEM benchmark that
# mentions RSA-2048 and Shor in passing) as 10,300 hours, which anchored
# to 0.0 and moved the clock by +1.06 h. The lookbehind rejects
# "i5-10300H", "v2.5h" and similar; "~8 hours", "(8 hours)" and "8 hours"
# still match. Known cost: in the range "2-3 hours" only the first
# number is now considered, and it fails because no unit follows it.
#
# The bare "h" abbreviation is accepted in lowercase only ("8h"); the
# upper-case "H" is a laptop-CPU suffix (Intel H-series) far more often
# than an hour mark, so it is matched by nothing. "hours"/"hrs" stay
# case-insensitive.
_TIME_NUMBER = r"(?<![\w.\-])(\d+(?:\.\d+)?)"

_HOURS_PATTERN = re.compile(
    _TIME_NUMBER + r"\s*(?:[Hh](?:ours?|rs?)\b|h\b)",
)

_MINUTES_PATTERN = re.compile(
    _TIME_NUMBER + r"\s*(?:minutes?|mins?)\b",
    re.IGNORECASE,
)

_DAYS_PATTERN = re.compile(
    _TIME_NUMBER + r"\s*days?\b",
    re.IGNORECASE,
)

_RSA_2048_MENTIONS: tuple[str, ...] = (
    "rsa-2048",
    "rsa 2048",
    "rsa2048",
    "factor rsa",
    "factoring rsa",
    "2048-bit rsa",
    "2048 bit rsa",
    "rsa integers",
    "rsa integer",
)

#: ECC-256 / ECDLP mentions. Per THREAT_MODEL.md, ECC-256 is a primary
#: Shor target with a leading-order resource estimate comparable to
#: RSA-2048, so ECC signals route through the same anchor map as RSA.
_ECC_256_MENTIONS: tuple[str, ...] = (
    "ecdlp",
    "secp256k1",
    "elliptic curve discrete log",
    "elliptic-curve discrete log",
    "elliptic curve cryptography",
    "elliptic-curve cryptography",
    "ecc-256",
    "ecc 256",
    "ecdsa",
    "p-256",
    "256-bit elliptic",
    "256 bit elliptic",
)

_AES_128_MENTIONS: tuple[str, ...] = (
    "aes-128",
    "aes 128",
    "aes128",
)

_GROVER_MENTIONS: tuple[str, ...] = ("grover",)


@dataclass(frozen=True)
class ResourceEstimateExtraction:
    """Result of running the axis-3 extractor on an article."""

    channel: str  # "shor_rsa", "shor_ecc", or "aes_grover"
    qubits_to_factor: int | None
    time_to_factor_minutes: float | None
    normalized_value: float
    rationale: str


def matches(title: str, summary: str) -> bool:
    """Return True if the article's text contains any axis-3 keyword."""
    blob = f"{title}\n{summary}".lower()
    return keyword_hit(blob, RESOURCE_ESTIMATE_KEYWORDS)


def extract(title: str, summary: str) -> ResourceEstimateExtraction | None:
    """Extract a resource-estimate signal from ``title + summary``.

    Returns ``None`` when the keyword gate matches but no resource
    estimate can be extracted — fail-conservative per CLAUDE.md §10.
    """
    if not matches(title, summary):
        return None

    blob = f"{title}\n{summary}"
    lower = blob.lower()

    is_rsa = any(m in lower for m in _RSA_2048_MENTIONS)
    is_ecc = any(m in lower for m in _ECC_256_MENTIONS)
    is_aes = any(m in lower for m in _AES_128_MENTIONS)
    is_grover = any(m in lower for m in _GROVER_MENTIONS)

    # Shor channel: RSA-2048 or ECC-256 (both primary Shor targets, one
    # shared physical-qubit / time anchor map per THREAT_MODEL.md). RSA
    # is checked first so a paper naming both primitives is labelled by
    # its RSA framing; the numeric mapping is identical either way.
    if is_rsa or is_ecc:
        qubits = _extract_qubits(blob)
        minutes = _extract_minutes(blob)
        if qubits is None and minutes is None:
            return None
        shor_value, rationale = _map_shor(qubits, minutes)
        return ResourceEstimateExtraction(
            channel="shor_rsa" if is_rsa else "shor_ecc",
            qubits_to_factor=qubits,
            time_to_factor_minutes=minutes,
            normalized_value=shor_value,
            rationale=rationale,
        )

    # AES/Grover sub-channel: fold with 0.3 sub-weight.
    if is_aes and is_grover:
        severity, rationale = _map_aes_grover(blob)
        return ResourceEstimateExtraction(
            channel="aes_grover",
            qubits_to_factor=None,
            time_to_factor_minutes=None,
            normalized_value=severity * AES_SUB_WEIGHT,
            rationale=f"AES/Grover sub-channel × {AES_SUB_WEIGHT}: {rationale}",
        )

    return None


# ---------------------------------------------------------------------------
# Numeric extraction helpers
# ---------------------------------------------------------------------------


def _extract_qubits(blob: str) -> int | None:
    """Return the largest plausible qubit count appearing alongside
    a factoring/breaking/attacking verb or "qubits to factor"-style phrase.

    Plausibility window: ``[1_000, 1e10]`` — anything below 1k qubits is
    not a credible RSA-2048 attack claim and anything above 10⁹ is a
    typo.
    """
    candidates: list[int] = []
    for m in _QUBITS_TO_FACTOR_PATTERN.finditer(blob):
        raw_num = m.group(1).replace(",", "")
        suffix = (m.group(2) or "").lower()
        if raw_num.lower() in ("a", "an"):
            # Indefinite article as a magnitude head: "a million qubits"
            # → 1 × million. Only meaningful with a magnitude suffix; a
            # bare "a qubits" resolves to 1 and is dropped by the
            # plausibility window below.
            base = 1.0
        else:
            try:
                base = float(raw_num)
            except ValueError:
                # Explicitly handled: malformed decimal.
                continue
        multiplier = _MAGNITUDE_SUFFIXES.get(suffix, 1.0)
        n = int(round(base * multiplier))
        if 1_000 <= n <= 10_000_000_000:
            candidates.append(n)
    if not candidates:
        return None
    return max(candidates)


def _extract_minutes(blob: str) -> float | None:
    """Return the smallest plausible factoring time, in minutes.

    Smallest because faster = worse (closer to Q-day). Accepts minutes,
    hours, and days.
    """
    candidates: list[float] = []
    for m in _MINUTES_PATTERN.finditer(blob):
        try:
            candidates.append(float(m.group(1)))
        except ValueError:
            continue
    for m in _HOURS_PATTERN.finditer(blob):
        try:
            candidates.append(float(m.group(1)) * 60.0)
        except ValueError:
            continue
    for m in _DAYS_PATTERN.finditer(blob):
        try:
            candidates.append(float(m.group(1)) * 60.0 * 24.0)
        except ValueError:
            continue
    if not candidates:
        return None
    return min(candidates)


# ---------------------------------------------------------------------------
# Anchor maps
# ---------------------------------------------------------------------------

# Qubits-to-factor anchors in log10 space:
#   20M qubits → 0.0  (Gidney-Ekera baseline)
#   1M qubits  → 0.5
#   100k qubits→ 1.0
_QUBIT_ANCHORS: tuple[tuple[float, float], ...] = (
    (math.log10(100_000.0), 1.0),
    (math.log10(1_000_000.0), 0.5),
    (math.log10(20_000_000.0), 0.0),
)

# Time-to-factor anchors in log10(minutes) space:
#   1 minute   → 1.0
#   60 minutes → 0.5
#   480 minutes → 0.0  (8h Gidney-Ekera)
_TIME_ANCHORS: tuple[tuple[float, float], ...] = (
    (math.log10(1.0), 1.0),
    (math.log10(60.0), 0.5),
    (math.log10(480.0), 0.0),
)


def _interp_descending(x: float, anchors: tuple[tuple[float, float], ...]) -> float:
    """Piecewise-linear interp; clamps below first anchor to its value
    and above last anchor to last value."""
    # Anchors here are ordered ascending in x (severity decreasing).
    if x <= anchors[0][0]:
        return anchors[0][1]
    if x >= anchors[-1][0]:
        return anchors[-1][1]
    for (x0, y0), (x1, y1) in zip(anchors, anchors[1:], strict=False):
        if x0 <= x <= x1:
            frac = (x - x0) / (x1 - x0)
            y = y0 + frac * (y1 - y0)
            return max(0.0, min(1.0, y))
    return 0.0  # unreachable given the clamps above


def _map_shor(qubits: int | None, minutes: float | None) -> tuple[float, str]:
    """Combine the qubits and/or time channels into one ``[0, 1]`` reading.

    When both are present, take the MAX (whichever is closer to Q-day).
    """
    qubit_value: float | None = None
    time_value: float | None = None
    rationales: list[str] = []

    if qubits is not None:
        qubit_value = _interp_descending(math.log10(float(qubits)), _QUBIT_ANCHORS)
        rationales.append(f"{qubits:,} qubits → {qubit_value:.2f}")

    if minutes is not None:
        time_value = _interp_descending(math.log10(float(minutes)), _TIME_ANCHORS)
        rationales.append(f"{minutes:g} min → {time_value:.2f}")

    if qubit_value is None and time_value is None:
        # Defensive: the caller already ensured at least one is set.
        return 0.0, "no extractable resource estimate"
    if qubit_value is None:
        return time_value or 0.0, "; ".join(rationales)
    if time_value is None:
        return qubit_value, "; ".join(rationales)
    return max(qubit_value, time_value), "; ".join(rationales)


def _map_aes_grover(blob: str) -> tuple[float, str]:
    """Score the AES/Grover sub-channel before the 0.3 fold-in.

    Conservative defaults: an article that just mentions "Grover on
    AES-128" with no quantitative improvement claim earns 0.5 (Grover
    is the theoretical baseline; the article saying so is informational
    but not new information).
    """
    lower = blob.lower()
    if "broken" in lower or "practical break" in lower:
        return 1.0, "claims AES-128 practical break"
    if (
        "improved" in lower
        or "constant factor" in lower
        or "t-count" in lower
        or "t-depth" in lower
        or "speedup" in lower
        or "speed-up" in lower
    ):
        return 0.5, "constant-factor / T-count improvement claim"
    # Bare Grover-on-AES-128 mention with no improvement framing.
    return 0.3, "Grover-on-AES-128 mention without quantitative improvement"
