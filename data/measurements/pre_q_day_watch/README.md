# Pre-Q-Day Watch — daily `data.json` archive

Byte-identical daily copies of
<https://spies-at-tamu.github.io/pre-q-day-watch/data.json>, the published
series of **Pre-Q-Day Watch** (Mengxiao Wang and Nitesh Saxena, SPIES Lab,
Texas A&M University; arXiv:2612.25886, CC BY 4.0). The tracker scans
~15,000 sites (Tranco top 10k plus every .edu/.gov/.mil in the top 1M) each
day for post-quantum key exchange and for P-256 CA chains that Chrome will
distrust on 2027-03-15. The repository that serves the file holds a single
commit replaced every day, so the file is the only history; this directory
keeps it.

- `YYYY-MM-DD.json` — exact bytes as served, keyed by the payload's own
  `date` (the scan date; the tracker publishes each day's scan the next
  morning).
- `YYYY-MM-DD.meta.json` — when we fetched it, from where, sha256, size,
  the tracker's `method_version` and `updated` stamp.
- `YYYY-MM-DD.variant-<utc>.json` — only if the tracker later serves a
  different payload for a date already held; the first copy is never
  overwritten.

Fetched by `.github/workflows/refresh.yml` once a day (soft-fail: an outage
never blocks the clock) and placed by `qday_clock/ingest/measurements.py`,
which rejects any payload that is not the expected shape.

**Nothing in the clock reads these files yet.** Using the series as a
signal is a methodology change (a measured-series signal class with its own
anchor map) and gets its own pre-registration first. Attribution per the
authors' request: "Pre-Q-Day Watch, SPIES Lab, Texas A&M University".
