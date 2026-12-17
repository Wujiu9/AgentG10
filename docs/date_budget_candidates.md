# Date and option-specific candidate constraints (G3)

Base: integration/g2 at ed2be51 (reconstructed from the corresponding archived UI/data sources and patches).

Observed 2026-12-07 acceptance: reducing the total budget from TWD 5,000 to 2,550 produced CLOSED_DAY, DUPLICATE_ATTRACTION and OVER_BUDGET/COST_INVALID across three model attempts. Initial and rain revision succeeded.

- Reuse `validation.rules.check_opening_hours` to exclude only `CLOSED_DAY` before drafting. The probe time is not a proposed visit; `OUTSIDE_OPENING_HOURS` does not exclude a venue from the entire day. Unknown hours retain their existing warning behavior.
- `allowed_ids_by_day` reflects known prices, known closures and the explicit rain scenario. `allowed_ids_by_option_day` additionally excludes any single group ticket cost above the relevant option's admission allowance. The draft prompt uses the latter, asks for one distinct eligible stop per day first, then optional stops, and preserves the aggregate budget limit.
- The lower bound is a bitmask DP over distinct attractions and eligible dates, at most three days. It is a necessary condition only: it does not prove a full route, exact visit times, all preferences, or two different plans. Existing bounded evidence supplementation remains available.
- Retry feedback requests simultaneous correction of every validation error. All final validation, tool/retry limits and existing optional-stop repair remain unchanged. No new model calls or prewritten travel plans are introduced.
- Regression covers date eligibility, evening venues, per-option cap and group vs person costs, unknown hours, explicit rain, distinct date assignment, and cached examples. These are offline tests, not live model acceptance. Model output may still fail or time out; retain the real validation result and do not relax the hard constraints.
