# R02 live revision constraint fix

Base: integration/g2 8d331c1. The 2026-12-04 R02 trace showed
UNKNOWN_PRICE/COST_INVALID, RAIN_OUTDOOR, UNKNOWN_PRICE/COST_INVALID on
three consecutive planner attempts. The first and third drafts included
taipei_2261 in both options with unknown group admission.

Changes:
- The itinerary generation payload omits candidates with unknown group
  admission, and supplies allowed IDs for each day. On scenario rain days,
  only confirmed indoor candidates are listed. The scenario is clearly
  labeled, without overwriting the collected forecast evidence.
- On rain revisions only, a deterministic constraint coordinator may remove
  unknown-price or rain-ineligible stops if every day remains nonempty and
  there are no unrelated error codes. It never creates a replacement
  attraction, never makes unknown prices free, and never bypasses validation.
  The response includes a warning and trace of removed IDs.
- If deletion would leave an empty day or other errors exist, the normal
  bounded model retry remains. Retry feedback names rain-ineligible stops.
- Research/delegation, shared tool limit, public contracts, price and weather
  tools, and team UI/validation source files are unchanged.

Offline regression: tests/test_rain_constraints.py. Seven scripted/pure-Python
tests; no provider calls. The full suite in the authoring environment had
144 passes and 4 SDK-dependent skips. Server verification still required.
The original R02 candidate was not retained in full, so the offline
reconstruction used logged attraction IDs, teammate cache, and synthetic
times; it is not a replay of actual model output.

Limitations: no weekday opening-hours or travel-time check is added. Indoor
flags and prices are trusted input data; a confirmed indoor site may still
be closed. R01's unchanged itinerary is valid under its new budget but does
not demonstrate actual savings. Do not use these diagnostic results as a
final travel-quality acceptance. Retest with corrected data before recording.
