# Autonomous search retry (G2, after rain_v1)

The 2026-12-04 R02 rain_v1 result returned status ok and passed validation, but acceptance failed because all six data tool calls were performed by Research Coordinator. Data Researcher returned normally without a successful search_attractions event.

Keep automatic tool choice, the original acceptance criteria, and provenance. Strengthen the initial research task for revision requests. If an otherwise normally completed research run has no successful Data Researcher search_attractions event, allow one additional fresh Researcher run per request with a focused search task. Keep existing turn/round limits for each run and shared 45-call limit. Record started/success/partial retry events; a failed retry still permits the original deterministic completion path. No coordinator tool call is counted as autonomous.

The retry is an opportunity, not a guarantee. Real model verification is still required. It can add model latency. This change does not address venue opening hours, ticket correctness or travel times. It does not change the acceptance runner or final validation.

Scripted regression tests cover text-only research followed by actual search, bounded fallback when both runs omit search, and no extra retry when initial research succeeds. These tests do not call the classroom API.
