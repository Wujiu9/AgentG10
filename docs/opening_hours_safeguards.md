# G3 targeted opening-hours and rain safeguards

Base: integration/g2 merge 0ec07f7 (UI bb2cc3f + data-validation 99e1fe3).

- Treat Baoan Temple as a mixed/uncertain indoor venue (`indoor=null`), not a confirmed indoor venue for a strict simulated-rain day. Apply on the tracked cache, older cache reads, and API normalization. Do not change ticket prices, source URLs or opening hours.
- Keep the existing weekly closure and time-window validation. A full-day expression applies only to its segment, not all other days or facilities; correct the substring overlap between 非假日 and 假日. For the observation-deck description, ignore the separate airport opening-hours clause.
- Missing/unparseable hours and selected complex seasonal or multi-area descriptions emit `OPENING_HOURS_UNCONFIRMED` warnings. Display the warning in the affected successful option as well as Validation; an unknown schedule is not proven open. Existing hard errors still trigger the existing retry loop.
- Give the itinerary Agent explicit opening-hours/closure and night-market timing instructions. No change to Agent roles, call budget, price rules, or UI structure.

Limits: this is not a complete calendar or natural-language parser. In particular, holiday exceptions, last admission, overnight opening, arbitrary multi-facility descriptions and special events may require manual verification; weekday/non-holiday interpretation is a weekday/weekend approximation. The indoor change is limited to Baoan Temple and is a conservative planning choice, not an exhaustive classification audit. No new official price or opening-hour claims are made.

Tests: 17 targeted offline cases. In the authoring environment, 171 passed and 4 skipped with UI tests excluded (missing Streamlit; SDK-specific tests also skip). Run the complete suite on Windows and Server 2, then repeat live planning and rain/budget acceptance before freezing.
