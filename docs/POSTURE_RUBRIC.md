# Posture reading — pre-registered rubric

**Rubric version:** `2026-12-06.2`
**Status:** FROZEN at the commit that adds this file. Any change to a
tier, weight, window, or label boundary requires a new rubric version,
a CHANGELOG entry with rationale, and a re-score of the event file under
the new version. The old version's readings stay in `history.jsonl`.

## 0. Honesty note on timing

This rubric was written on 2026-12-06, during the week of the NSA
post-quantum advisory (2026-12-02), the Chrome ECDSA P-256 CA distrust
announcement (2026-12-04), and the Anthropic/OpenAI cryptography
disclosure (2026-12-05). The author knew those events when writing it.
The pre-registration commitment is therefore narrower than a blind
one: the rubric is committed **before** any event is scored under it,
the event file is committed **after** this file, and the rubric cannot
be edited to fit later events without a visible version bump. Readers
should weigh the December 2026 readings with that in mind.

## 1. The question this reading answers

The capability clock (`clock_state.json`) answers: *how close is a
cryptographically relevant quantum computer, judged from demonstrated
public evidence?* It is blind, by design, to findings that are asserted
but not shown.

The posture reading answers a different question: *how urgently are
actors with privileged information behaving?* It scores only **costly,
dated, publicly verifiable actions**. The action is the evidence. The
private knowledge behind it is an inference, and the page says so.

The posture reading never feeds the capability clock. The two are
computed, signed, and published separately. The gap between them is
itself a published quantity.

## 2. What counts as an event

An event is one actor taking one action, with a public record (URL)
and a date. The record must be the actor's own publication or a
reputable secondary report of it. Statements, endorsements, opinions,
guest posts, analyst forecasts, and vendor marketing are **not** events
unless they contain a dated commitment the actor itself must bear the
cost of. Where several outlets report the same action, it is one event.
Where several actors sign one joint statement, the statement is one
event at tier 0 (statement); each actor's own separate commitment, if
any, is its own event.

Each event carries an `event_id` of the form `<actor-slug>:<action-slug>:<YYYY-MM-DD>`
and is counted once.

## 3. Action tiers (`action_score`)

| Tier | Score | Definition |
|---|---|---|
| statement | 0.0 | Support, endorsement, warning, or advisory with no dated commitment by the actor and no directive to systems under its remit. |
| commitment | 0.2 | Actor commits its own systems or products to a dated migration three or more years out, or funds a dated migration programme. |
| acceleration | 0.4 | Actor pulls an existing dated commitment forward by one year or more; **or** an authority issues an immediate-action directive to systems under its remit without a new hard deadline. |
| breaking_change | 0.7 | Actor ships or schedules a breaking change effective within 18 months (distrusting a key type, removing a primitive or protocol); **or** commits its own systems to full migration within 12 months; **or** issues a mandatory order with a compliance deadline of 24 months or less. |
| emergency | 1.0 | Immediate revocation or disabling of a primitive in production, or an emergency directive with compliance required within 90 days. |

When an action fits two tiers, the higher applies. Tier is judged on
what the actor committed to on the event date, not on later outcomes.

## 4. Actor tiers (`actor_weight`)

Weight reflects likely access to non-public information, not
importance.

| Actor class | Weight | Examples |
|---|---|---|
| signals_intelligence_or_national_cyber_authority | 1.0 | NSA, CISA, ONCD, NCSC (UK), BSI, ANSSI |
| frontier_ai_lab_with_cryptanalysis_programme | 0.8 | Anthropic, OpenAI, Google DeepMind |
| browser_root_program_ca_or_cdn_operator | 0.7 | Chrome Root Program, Apple, Microsoft, Mozilla, Cloudflare, Let's Encrypt |
| standards_body | 0.6 | NIST, ETSI, IETF, ISO |
| financial_regulator_or_central_bank | 0.5 | Bank of England, ECB, FS-ISAC |
| enterprise_vendor_or_integrator | 0.2 | IBM, Thales, SEALSQ, Keyfactor |
| commentator | 0.0 | Individuals, analysts, trade press (not an event) |

## 5. Confidence

| Confidence | Condition |
|---|---|
| 1.0 | Actor's own primary publication is linked. |
| 0.7 | Two or more independent reputable secondary reports, no primary link. |
| 0.4 | A single secondary report. |

## 6. Scoring

Per event: `contribution = action_score × actor_weight × confidence × decay(age_days)`.

Decay: 1.0 for `age_days ≤ 180`, linear to 0.0 at `age_days = 365`,
excluded beyond 365 days. Age is measured from the event date to the
reading's `generated_at`.

Reading: `posture_reading = (sum of the five largest contributions) / 5`.

Rationale. A plain mean is diluted by chatter, which is the axis-5
failure mode documented in CHANGELOG 2026-12-05. A maximum lets one
event set the reading. Top-five-over-five rewards breadth of costly
action while a single event, however large, cannot exceed 0.2 alone.
Fewer than five events in the window divide by five regardless
(fail-conservative).

### 6a. Confidence band

Added in rubric version `2026-12-06.2`, still before any event was
scored (the `.1` text omitted it). The band brackets two ways the
reading could be wrong:

- **Low** = the reading with the single largest contribution removed
  (one misjudged or later-retracted event).
- **High** = the reading recomputed with every top-five event moved up
  one action tier (every event under-tiered by one step), capped at 1.0.

## 7. Gates

| Gate | Fires when | Effect |
|---|---|---|
| `EventDedupeGate` | Two events share an `event_id` | Second is dropped; recorded. |
| `StatementZeroGate` | `action_kind == statement` | Contribution forced to 0.0 regardless of actor; recorded. |
| `SingleActorCapGate` | One actor supplies more than 0.5 of total contribution | That actor's contributions scaled so its share is 0.5; recorded. When that actor is the only one in the window no scaling can change its share, so the fire is recorded with multiplier 1.0 and `MultiActorLabelGate` governs (clarified in `.2`, before any scoring). |
| `MultiActorLabelGate` | Fewer than three distinct actors have contribution ≥ 0.2 | Label capped at `elevated`; reading unchanged; recorded. |
| `AntiStiffnessGate` (posture) | Reading moves more than 0.3 versus the previously published posture state | Step halved; recorded. Mirrors the capability clock's gate. |

Every gate fire is written to `posture_state.json` and surfaces in the
daily summary.

## 8. Labels

| Label | Range | Meaning |
|---|---|---|
| routine | [0.00, 0.15) | No costly actions by informed actors in the window. |
| elevated | [0.15, 0.40) | Some informed actors have pulled timelines forward. |
| urgent | [0.40, 0.70) | Several informed actors have shipped breaking changes or issued directives. |
| emergency | [0.70, 1.00] | Emergency revocations or directives with compliance inside 90 days. |

Labels are posture words. They are not probabilities, dates, or
forecasts, and the forbidden-language lint applies to this reading's
pages and data files exactly as it does to the capability clock.

## 9. What this reading is not

- It is not evidence that a quantum computer exists or is near. Costly
  action can be driven by regulation, liability, procurement cycles,
  and marketing as well as by private knowledge. The page states this
  confound every time the reading is shown.
- It does not read statements. A warning with no commitment scores 0.
- It does not read classified material. Only the public record of the
  action is scored.
- It does not change the capability clock. Ever.

## 10. Change control

- Rubric edits: new `rubric_version`, CHANGELOG entry, re-score.
- Event additions: each event is a reviewed JSON record in
  `data/posture_events.json` with a URL, date, actor class, action
  kind, and a one-line justification for the tier chosen.
- Event corrections: append a superseding record and mark the old one
  `superseded_by`; never delete.
