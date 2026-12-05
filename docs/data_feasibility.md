# G2：資料可行性預檢

基準：integration/g2（6ee1c73）＋票價證據修正 ce38eb6。

## 行為

- Planner 仍自主委派 Researcher；Research Coordinator 在獨立行程生成階段前檢查目前的證據。補查屬於程式控制，不計為 AI 自主工具呼叫。
- 以既有 `admission_price()` / `group_admission()` / `budget_limits()` 計算可用候選及整團費用，未更改任何費用估算。0 元是已知價格；null 不視為免費；合法的估算價格仍可用且保留原證據類型。
- 每套方案至少需要與旅遊天數相同數量的不重複景點，兩套方案可共用景點。指定模擬雨天時，至少一個有價格且 `indoor=True` 的景點。最低門票費用為滿足上述必要條件的最便宜組合（若有雨天，先取最低價室內景點，再取其餘最低價景點）。
- 固定費用已超預算，不再進行補查或行程生成。其餘不足時，正常情況至多補查一次一般遊覽，雨天情況至多補查一次室內及一次一般遊覽，每次最多 40 筆；保留原有 45 次資料工具呼叫總上限。補查後仍不足則中止，不進行三次無效的行程生成重試。
- `feasibility_check` trace 記錄候選數、已知價格數、室內數、最低費用和預算限制；`supplement_evidence` 記錄補查；`feasibility_block` 記錄中止原因。
- `OVER_BUDGET`：現行固定費用本身就超出預算。`DATA_INSUFFICIENT`：已知價格或確認室內景點不足。`CANDIDATE_BUDGET_INSUFFICIENT`：現有可用景點最低費用仍超預算，不代表全臺北市無可行解。三者皆以正常 `PlanningResponse(status='error')` 回傳，不混同 SDK 錯誤。
- 通過預檢只是必要條件，仍需 AI 生成及正式 Validation，不能證明實際營業時間、交通、偏好、雙方案差異或天氣預報的可行性。雨天檢查目前僅針對既有 weather_override；尚未擴充真實天氣政策。補查次數及門票覆蓋率有限，不是全域搜尋。固定費用仍為暫定估算。

## 測試

`python -m pytest tests/test_feasibility.py -q`；`python -m pytest -q`。

離線測試固定資料或假 SDK，不會連線。另以 c63edda 原始快取模擬景點 API 失敗、天氣 unavailable：A01 取得 41 個候選（1 個已知票價，0 個確認室內且已知票價），雨天類似 R02 取得 51 個候選（1/0），兩者均 DATA_INSUFFICIENT；呼叫分別 44/45 次。此為舊資料的離線檢查，不是即時 API 或真實模型驗收。
