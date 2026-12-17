# Budget-aware planning and revision retry

The real mock-data run on 2026-11-26 passed A01 and R02, but R01 failed three times with OVER_BUDGET and COST_INVALID. The prior successful A01 balanced plan cost NT$3,920, versus the revised limit NT$3,500. This does not establish the precise totals of the rejected candidates, which were not retained.

Changes:
- Share the existing estimated fixed-cost and admission-price rules between assembly and the Planner's input. The two-day, two-person, NT$3,500 case leaves NT$1,580 (economy) or NT$980 (balanced) for group admissions.
- Supply group admission amounts for every candidate, sorted by known cost, with unknown prices left null. Model selects the itinerary; no automatic replacement or hardcoded itinerary. Retain independent validation and the three-attempt limit.
- Include exact Python-calculated candidate totals, required reduction and per-stop admissions in retry feedback when costs fail.
- Optional `--baseline-report` reuses a previously passed mock-data baseline with matching model, output mode, request and validation. It rejects past dates and records baseline provenance without counting the old result as a new test. It does not rerun the baseline. It is not intended for live data.

Server command (existing report, if still dated in the future or today):

```bash
python -u -m core.acceptance --execute --mode mock --case R01 --baseline-report acceptance_revision_v1.json --out acceptance_R01_budget_v2.json
```

Offline tests use scripted data/model outputs. Real-model reliability is not guaranteed. A01 and R02 should be rerun on the final integrated version; this focused retry tests R01 against the exact previously observed baseline. No change to public contracts, model configuration, package requirements or backend interface. Pricing estimates must still be reviewed when integrating the real backend.
