# 離線整合回歸測試與核心審查

基準：已交付的 contracts、mock_tools、agent_core、course_api_patch 四批 ZIP 依序解壓；對應使用者回報的 feature/ai-agent d056163，但未直接存取私人 GitHub 驗證內容。

## 本次變更
- core/facade.py：分開 Runner 執行錯誤和候選 JSON/景點錯誤；候選失敗重試至多三次，回報最後一次驗證問題；驗證模組執行或格式錯誤不再誤判為模型候選問題；拒絕用失敗的舊行程重新規劃；資料模組初始化失敗回結構化錯誤；驗證 trace 記錄錯誤代碼。
- core/planning.py：天氣 unavailable 時在方案中增加行前確認提示。
- tests/test_offline_flow.py：用預先指定的模型輸出替換 Runner，以實際 facade、Evidence、費用組裝、Mock Validation、差異計算進行回歸。模擬的研究事件僅在測試中使用，不能用於展示真實 AI 協作。
- 公開函式簽名、共用模型、課程 API 位址限制、暫定成本規則及雨天硬性限制均未更動；不包含他人負責的正式資料與 UI 程式。

## 執行
在專案根目錄、已啟用 venv：
```powershell
python -m pytest tests/test_offline_flow.py -q
python -m pytest tests/test_contracts.py tests/test_mock_tools.py tests/test_agents.py tests/test_course_api.py tests/test_offline_flow.py -q
```
本階段新增 21 項測試，不呼叫外部模型、不需 VPN 或金鑰。測試日期以臺北當日往後三天為基準。

## 尚待正式驗收
1. 課程 API TCP 連線、模型清單、文字回應、auto tool calling、SDK 工具執行；Schema 可選，text 為當前預設。
2. 真實模型兩代理的工具使用、上下文容量、耗時、有限次修正成功率；目前 research 每次至多 18 輪、Planner 每次至多 6 輪，但上下文是否足夠未證實。
3. 組員的正式資料模組、成本計算、驗證與 Streamlit 尚未交付驗收。營業時間目前只有缺值提示，交通時間與地理可行性仍未證實。重規劃差異目前以全行程景點 ID 集合及費用為主，尚未單獨列出同一景點換日／換時段。
4. 本測試固定的合成候選不是使用真實模型執行的 10 組需求測試，也不能替代規格書 T01–T18 正式驗收。
5. 此補丁依先前交付的 ZIP 製作，不直接讀取使用者私有 repo 或寫入 GitHub。
