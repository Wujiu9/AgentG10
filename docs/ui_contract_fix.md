# UI contract integration fix (base 94c0f9a)

- Record the existing Server 2 Streamlit version and a Plotly version supporting Scattermap in requirements.txt.
- Read actual PriceItem.amount_twd, checked_at, unit and source_url; preserve unknown prices and avoid borrowing unrelated evidence for a structured PriceItem. Use the same amount field for each attraction's admission badge.
- Count TraceEvent.status values separately. A started event is not an error. Count data tool attempts and agent delegation attempts separately using started records, not the number of unique tool names. Participants include deterministic coordinators, not only LLM agents.
- Compare revisions to revision.previous_request_id rather than the adjacent history entry. Keep a direct base snapshot in session state for comparisons after old entries are evicted; no persistent history or recursive snapshots. Read cost_delta_twd and display changed date/weather settings.
- Translate weather display labels without changing the API values.

Scope: only app.py, UI/UI.py, requirements.txt and this document plus regression tests. No changes to the AI core, data tools or validation rules. The map remains a sequence of straight-line connections, not a verified transport route. The existing opening-hours and ticket-source issues are not solved here.

Validation: syntax compilation and 10 isolated UI contract tests, using real Pydantic/Plotly and a temporary Streamlit stand-in in the review environment. The real Streamlit runtime, full regression suite, map tiles and browser interaction must be verified on the user's environment before release.
