# Step 54.7 — bounded research loop

Prerequisite: AgentG10_agent_stages_patch.zip already installed (88 tests).
A01 from 2026-11-26: 214.232 seconds, 18 successful research tool calls (1 search, 2 weather, 15 price), Data Researcher MaxTurnsExceeded, then delegation failure and outer RuntimeError. Trace has no draft event. The log does not include arguments, so repeated price tool names do not prove identical attraction IDs.

This patch keeps autonomous auto tool selection and the two-stage planner. A custom SDK tool_use_behavior callback ends research after enough candidates (max(6, 3*days)) and a weather record for every date (including unavailable), or after 6 tool-result rounds. SDK max_turns=8 per delegation is a separate safety guard. The callback returns a controller status, not model text. It records research_stop under Research Coordinator. A fresh Researcher instance resets its counter for each delegation. The preexisting coordinator fills missing weather or ticket evidence, subject to the preexisting 45-call backend cap; unknown amounts remain unknown. Existing acceptance still requires genuine autonomous search and delegation success. A run with no autonomous search cannot pass merely because the coordinator fills in data. This stop threshold is a design choice; 6 rounds is not a teacher requirement. A model may still choose no tools, call an invalid tool, or fail to generate a valid itinerary. No claims of live validation yet.

Files changed: travel_agents/research_agent.py, travel_agents/planner_agent.py, tests/test_research_limits.py (new), docs/research_limits_fix.md (new). No contract, facade, dependency, or teammate interface changes.

Server 2: run python -m pytest -q (95 expected with SDK installed), then single A01:
```
export LLM_MODEL=qwen3-14b LLM_OUTPUT_MODE=text TRAVEL_DATA_MODE=mock
python -u -m core.acceptance --execute --mode mock --case A01 --out acceptance_A01_bounded.json
```
Keep previous JSON. Look for research_stop (EVIDENCE_READY or RESEARCH_TOOL_ROUND_LIMIT), researcher and delegate success, draft started/success, and actual validation. Do not execute additional cases until A01 is checked. The local tests use synthetic runners; no live API access here.
