# Budget-only revision repair

R01 budget-guidance test: research completed, first two drafts failed
`COST_INVALID, OVER_BUDGET`, third draft timed out (~120 s). The failed
draft totals were not retained in that report, so their exact overages are unknown.

Policy: retain LLM selection and scheduling, then run existing validation.
When revising a previously successful trip whose prior plan exceeds the new
budget, and the candidate's only error codes are OVER_BUDGET/COST_INVALID,
attempt a deterministic deletion-only repair of the candidate. All costs
must be known; remove the highest-cost optional stop first, keeping at
least one stop per day, preserving all other stops and times. Ties use
reverse day/stop list order. Never invent prices or change fixed estimates.
If deletions cannot solve the budget, continue normal LLM retries.
The repaired plan must pass the same full validator and safeguards.
This heuristic does not optimize preferences or travel time; live validation
must still verify the remaining itinerary. No claim of universal feasibility.

Trace `Budget Coordinator / budget_diagnostics` stores exact rejected
candidate totals and stop IDs/costs, even if a later SDK call times out.
Trace `trim_optional_stops` and option warnings identify Python edits, not
autonomous model tool calls. `planner_attempts` still counts model attempts.
Existing shared data contracts and public facade unchanged.
No timeout change, no new package. Test with the saved A01 baseline in mock
mode, then rerun full acceptance after integration.
