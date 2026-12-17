# Budget-only revision recovery (G3 V3)

V2 live revision to NT$2,550 failed three model drafts: the generated stops still
violated ticket caps, opening hours and/or uniqueness. V2 candidate lists were
model instructions, not a hard constraint on generated JSON. Do not relax the
validator or claim that model generation passed.

For a confirmed pure budget decrease, the Streamlit workflow passes the exact
selected history version's request to `revise_trip(..., previous_request=...)`.
Other callers may continue to use the original two-argument API, without this
new recovery path. The prior successful response must have consistent budget
arithmetic and all non-budget request fields must match exactly.

After at least two failed AI draft attempts (only eligible constraint errors),
try once to retain a subset of the original AI-selected stops. Use current
request evidence, current prices and opening-hour checks, retain original dates,
times and activities, reserve one affordable distinct stop per date, and add
other eligible original stops as budget permits. No new attraction, schedule,
price or weather is fabricated. Reassemble costs and weather from current
evidence and run the same full validator and independent facade safeguards.
If recovery is impossible or validation rejects it, do not return it as a
successful plan. The normal bounded model retry remains available. No SDK or
transport failure is handled as a successful recovery.

The trace identifies `Budget Coordinator / recover_previous_budget`; `success`
on that event means candidate construction only, not final validation. The UI
shows a warning that deterministic recovery retained parts of the original AI
itinerary, rather than a successful autonomous replan. Revision comparison uses
the original response. The patch is intentionally deletion-only, so it cannot
recover every possible baseline, and it is not a new general-purpose itinerary
solver. Unconfirmed opening hours retain the existing warning policy.

Offline regression reconstructs the V2 baseline from the supplied PDF and local
cache, not the actual LLM output JSON. Under those fixtures, the economy plan
remains NT$1,920, and balanced drops from NT$2,780 to NT$2,520 by removing the
NT$60 and NT$200 admission stops while preserving one stop per date. This is
not a live-model acceptance result.
