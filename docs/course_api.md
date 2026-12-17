# 課程 LLM API 串接（G1）

本更新以 48a73e7 的交付包為基礎，保留資料契約、Mock Tools、正式資料模組介面、兩個 Agent 與 plan_trip/revise_trip。只使用明確配置的課程 Chat Completions API；未設定或不符合課程網址時失敗，不會自動改用商業 API。內建遠端 tracing 關閉，本機 trace 保留。API 位址使用助教 11/25 的 Server 1 範例；Server 2/3 的 port 尚未確認，不會自動切換。程式限制課程公告三台 IP 或 localhost 的 8000/v1，若助教通知不同位址/port，需先修訂設定驗證。

## Windows 離線驗收
在 AgentG10 根目錄、已啟用 .venv 的 PowerShell 執行：

```powershell
python -m pytest tests/test_contracts.py tests/test_mock_tools.py tests/test_agents.py tests/test_course_api.py -q
```

預期 53 項通過（SDK 已安裝時）；不需要金鑰，不發出模型請求。製作環境沒有 OpenAI SDK / Agents SDK，實測 51 passed、2 skipped；兩項 SDK 建構測試需在 Windows 驗收。

## 網路恢復後才執行
使用校內 VPN，先確認助教提供的 API 網址可連線。

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
code .env
```

依照助教提供的值設定 LLM_API_KEY（不要傳截圖或提交 Git）；已有 .env 時，請手動補齊範例中的新欄位，不需覆蓋舊檔。先以 qwen3-14b 為待測模型，TRAVEL_DATA_MODE=mock、LLM_OUTPUT_MODE=text。用 `git check-ignore .env` 確認忽略。不要填商業 OpenAI 金鑰。課程 URL 是 HTTP，本身無傳輸加密，使用指定 VPN，勿放入其他服務的憑證。

```powershell
python -m core.probe_course_api connectivity
python -m core.probe_course_api capabilities
python -m core.probe_course_api sdk
```

第一項查詢模型列表並作一次短文字請求；第二項各作一次 auto tool call 與 json_schema 測試；第三項透過 SDK 實際執行一個簡單工具（最多三輪）。第一項失敗時停止，勿反覆重試。第二項若 JSON_SCHEMA 失敗但 TOOL_AUTO 通過，仍可使用 text 模式測 SDK；若 TOOL_AUTO 失敗，先查助教部署設定或測其他已列出的模型。這些探測通過不等同雙代理完整驗收。

Planner 預設 text 模式，以 JSON Schema 作提示，回傳 JSON 文字後由 Pydantic 驗證，再交 Python 費用與 Validation，不會因為 JSON 可解析就直接通過。原因：vLLM 的 tool calling 與 schema 同時使用需實測；只有確認相容後才改 LLM_OUTPUT_MODE=schema。Researcher 仍具有真正的工具呼叫；沒有 mock LLM 或假造工具紀錄。限制每輪 Planner 輸出 3000 tokens、Researcher 1200 tokens，壓縮重規劃時附帶的舊行程與候選資料；16,384 context 仍需實測是否足夠。原有重試與工具限制保留，HTTP 自動重試設 0。若模型或 SDK 失敗，trace 記錄例外類型與可能的 HTTP 狀態，不含金鑰及原始請求。

SDK 工具測試成功才執行 `python -m core.demo_agent`，目前仍用虛構景點，不是正式資料，也不代表已通過 T05/T06/T11/T12。尚未連接正式費用、Validation、Streamlit。正式資料契約仍待組員確認。

## 2026-11-26 Server 2 修正
已在 group10 的 Server 2 驗證內部 `http://127.0.0.1:8000/v1`、Qwen3-14B 文字/工具/簡單 schema 與 SDK 單工具執行；校方防火牆限制外部連線，勿依賴 Windows 直接呼叫。初次雙 Agent 真實測試失敗，診斷為 `Tool search_attractions not found in agent Travel Planner`。另一次研究代理成功結束卻無工具事件。採用兩階段執行，詳細見 agent_architecture.md 與 agent_stages_fix.md。此段覆蓋上方舊執行輪數與輸出上限說明。Server 端優先單獨驗收 A01，不直接執行全案例或重規劃。
