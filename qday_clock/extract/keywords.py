"""Per-axis keyword catalogues.

These are the public, deterministic strings that each axis extractor
matches against article titles and summaries. Per plan §H, no LLM is
used at scoring time. Offline LLM pre-extraction with cached output is
permitted but not part of MVP.

The keyword lists are intentionally narrow and reviewed in
``docs/SIGNAL_CATALOG.md``; widening them is a CHANGELOG entry.

Matching is token-boundary, not naive substring (see :func:`keyword_hit`).
A keyword fires only when it is not flanked by additional ``[A-Za-z0-9]``
characters, so ``"shor"`` no longer matches ``"shorten"``, ``"ecc"`` no
longer matches ``"Rebecca"``, and ``"crystals"`` (since removed, see
PQC_MIGRATION_KEYWORDS) no longer matched ``"quasicrystals"``. Non-word
punctuation (hyphens, ``+``, spaces, commas) still counts as a boundary,
so ``"CRYSTALS-Kyber"``,
``"SPHINCS+"``, and ``"FIPS 203"`` continue to match.
"""

from __future__ import annotations

import re
from functools import lru_cache

# Axis 1 — Logical qubit progress
LOGICAL_QUBIT_KEYWORDS: tuple[str, ...] = (
    "logical qubit",
    "logical qubits",
    "surface code",
    "qldpc",
    "ldpc code",
    "bivariate bicycle",
    "bb code",
    "magic state",
    "below threshold",
    "below the threshold",
    "fault-tolerant",
    "fault tolerant",
    "code distance",
    # 2026-12-05 widening (CHANGELOG): families and phrases that carried
    # the Oct–Nov 2026 logical-qubit results but matched nothing above.
    "hyperbolic code",
    "hyperbolic codes",
    "magic state cultivation",
    "cultivation",
    "logical memory",
    "logical error rate",
    "logical error",
    "color code",
    "lattice surgery",
)

# Axis 2 — Physical qubit scaling (v0.2)
PHYSICAL_SCALING_KEYWORDS: tuple[str, ...] = (
    "qubit processor",
    "qubits announced",
    "condor",
    "flamingo",
    "kookaburra",
    "willow",
    "tempo",
    "helios",
    "atom computing",
    "psiquantum",
    "physical qubits",
)

# Axis 3 — Algorithmic / resource estimate (v0.2; ECC channel v0.3)
RESOURCE_ESTIMATE_KEYWORDS: tuple[str, ...] = (
    "shor",
    "factoring",
    "factor rsa",
    "rsa",
    "rsa-2048",
    "rsa 2048",
    "ecc",
    "ecdlp",
    "ecdsa",
    "secp256k1",
    "elliptic curve",
    "discrete logarithm",
    "discrete log",
    "grover",
    "aes-128",
    "aes 128",
    "t-count",
    "t-depth",
    "physical qubits to factor",
    "space-time tradeoff",
    # 2026-12-05 widening: the Oct–Nov 2026 estimate papers were phrased
    # in Toffoli counts and "qubits to break", not "to factor".
    "toffoli",
    "toffolis",
    "toffoli gates",
    "physical qubits to break",
    "qubits to break",
    "break rsa",
    "cryptanalytically relevant",
    "crqc",
)

# Axis 4 — Error rate floor (v0.2)
ERROR_RATE_KEYWORDS: tuple[str, ...] = (
    "gate error",
    "two-qubit error",
    "2q error",
    "t1",
    "t2",
    "coherence time",
    "measurement fidelity",
    "fidelity",
    "qubit loss",
    # 2026-12-05 widening: logical-rate phrasing (Quantinuum Helios
    # 5e-6 per round, Google Willow suppression factors) that the
    # physical-only list did not catch.
    "logical error rate",
    "error per round",
    "per syndrome-extraction round",
    "suppression factor",
    "error rate",
)

# Axis 5 — PQC migration (v0.2)
PQC_MIGRATION_KEYWORDS: tuple[str, ...] = (
    "kyber",
    "dilithium",
    "sphincs+",
    "ml-kem",
    "ml-dsa",
    # "crystals" REMOVED 2026-12-05. It was meant for CRYSTALS-Kyber /
    # CRYSTALS-Dilithium, which "kyber" and "dilithium" already cover
    # (hyphen is a token boundary). On the 2026-12-05 Curator manifest
    # it matched photonic crystals, phononic crystals, time crystals,
    # optomechanical crystals, rare-earth-doped crystals and 4H-SiC:
    # 15 of 39 axis-5 signals were physics papers with no PQC content,
    # moving the inverse axis. Token-boundary matching (the 2026-07
    # "quasicrystals" fix) cannot help when the word stands alone.
    "pqc",
    "post-quantum cryptography",
    "post-quantum crypto",
    "post-quantum transition",
    "pqc transition",
    "quantum-safe",
    "quantum safe",
    "quantum-resistant",
    "quantum resistant",
    "hybrid key exchange",
    "x25519mlkem768",
    "ir 8547",
    "nist ir 8547",
    "deprecated after 2030",
    "disallowed after 2035",
    "transition timeline",
    "pqc migration",
    "post-quantum migration",
    "crypto-agility",
    "crypto agility",
    "hybrid tls",
    "fips 203",
    "fips 204",
    "fips 205",
    "cnsa 2.0",
)


# ---------------------------------------------------------------------------
# Token-boundary matching
# ---------------------------------------------------------------------------


@lru_cache(maxsize=512)
def _compile_keyword(kw: str) -> re.Pattern[str]:
    """Compile a keyword into a token-boundary regex.

    A match requires that the keyword is not directly adjacent to another
    ``[A-Za-z0-9]`` character on either side. Internal punctuation in the
    keyword (``-``, ``+``, spaces) is matched literally via ``re.escape``;
    such punctuation also serves as a boundary, so multi-word keywords like
    ``"fips 203"`` and suffix-punctuated keywords like ``"sphincs+"`` match
    as written.
    """
    return re.compile(
        rf"(?<![A-Za-z0-9]){re.escape(kw)}(?![A-Za-z0-9])",
        re.IGNORECASE,
    )


def keyword_hit(text: str, keywords: tuple[str, ...]) -> bool:
    """Return True if any keyword token-matches ``text``.

    Replaces the previous ``any(kw in text for kw in keywords)`` substring
    test, which produced false positives where a keyword was a substring of
    an unrelated word (``"shor"`` in ``"shorten"``, ``"ecc"`` in
    ``"Rebecca"``, ``"crystals"`` in ``"quasicrystals"``). ``text`` is
    expected to be already lower-cased by the caller; matching is
    case-insensitive regardless.
    """
    return any(_compile_keyword(kw).search(text) for kw in keywords)


# ---------------------------------------------------------------------------
# Context detectors (2026-12-07)
# ---------------------------------------------------------------------------

#: Phrases that mark a qubit count as a *requirement or estimate* rather
#: than a demonstrated capability. Axis 1 (logical qubits) and axis 2
#: (physical scaling) refuse to emit a signal when one of these is present
#: and no demonstration language is, because the number describes what a
#: future machine would need, not what any machine has done. Axis 3 owns
#: resource estimates. Trigger case: arXiv 2026-12-03 "Improved quantum
#: algorithm for factoring integers with Jacobi symbol" ("about 1900
#: logical qubits" for a 960-bit structured factoring estimate) read as a
#: hardware-class 0.7 on axis 1.
RESOURCE_ESTIMATE_CONTEXT_PHRASES: tuple[str, ...] = (
    "resource estimate",
    "resource estimates",
    "resource estimation",
    "resource reduction",
    "resource count",
    "resource counts",
    "resource analysis",
    "would require",
    "would need",
    "requires about",
    "requires roughly",
    "requires approximately",
    "require about",
    "require roughly",
    "needs about",
    "need about",
    "qubits needed",
    "qubits required",
    "qubits to break",
    "qubits to factor",
    "to factor",
    "factoring",
    "factorization",
    "break rsa",
    "rsa-2048",
    "rsa 2048",
    "quantum advantage for",
    "expect quantum advantage",
    "toffoli",
    "t-count",
    "t count",
    "gate count",
    "gate-count",
    "space-time",
    "spacetime volume",
    "runtime estimate",
    "cost estimate",
    "overhead estimate",
    "architecture would",
    "estimates that",
    "we estimate",
)

#: Phrases that mark a text as reporting something *done on a device*.
#: Their presence overrides the resource-estimate guard above and is what
#: lets a preprint keep the ``hardware`` evidence class (see
#: ``classifier._classify_evidence``). Tightened 2026-12-07 (0.3.3): the
#: generic "we demonstrate" / "demonstrated" / "we report" / "we observe"
#: were removed because decoder, compiler and simulation preprints use
#: them for numerical results. What remains names an experiment, a
#: processor, a vendor machine, or a measurement.
DEMONSTRATION_PHRASES: tuple[str, ...] = (
    "experimentally",
    "experimental demonstration",
    "experimental realization",
    "experimental realisation",
    "experiment on",
    "experiments on",
    "in experiment",
    "hardware demonstration",
    "hardware experiment",
    "hardware experiments",
    "on hardware",
    "on real hardware",
    "on quantum hardware",
    "on a superconducting",
    "on a trapped-ion",
    "on a trapped ion",
    "on a neutral-atom",
    "on a neutral atom",
    "on a photonic",
    "on ibm",
    "on google",
    "on quantinuum",
    "on ionq",
    "on quera",
    "on pasqal",
    "on rigetti",
    "on iqm",
    "on the device",
    "on a device",
    "on-device",
    "we measure",
    "measured",
    "fabricated",
    "realized on",
    "realised on",
    "implemented on",
    "executed on",
    "running on",
    "commissioned",
    "unveils",
    "launches",
    "ships",
)


def is_resource_estimate_context(text: str) -> bool:
    """True when ``text`` reads as a resource estimate / requirement."""
    return keyword_hit(text.lower(), RESOURCE_ESTIMATE_CONTEXT_PHRASES)


#: "on a 256-qubit processor", "on our device", "on the Willow chip",
#: "on an IBM machine". The bare word "processor" was tried first and kept
#: architecture and compiler papers in the hardware class; a device noun
#: has to sit inside an "on <article> ... <noun>" phrase to count.
_DEVICE_CONTEXT_RE = re.compile(
    r"\bon (?:a|an|the|our|its|their) [\w\-]*(?:[\w\- ]{0,40}?)?"
    r"(?:processor|device|chip|machine|computer|qpu|testbed)s?\b",
    re.IGNORECASE,
)


def has_demonstration_language(text: str) -> bool:
    """True when ``text`` reports a result obtained on a device."""
    lower = text.lower()
    return keyword_hit(lower, DEMONSTRATION_PHRASES) or bool(_DEVICE_CONTEXT_RE.search(lower))
