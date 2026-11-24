# G1 — 模擬工具與規則測試
本次為增量包，依賴已提交的共用契約（24d70e2），不覆寫 core/contracts.py、requirements.txt 或正式 tools/、validation/。不需 API Key。

- `tests/mocks/mock_tools.py`：20 個虛構候選、偏好排序、未知價格、無預報、可注入 API 失敗；函式簽名遵循共同契約。
- `tests/mocks/mock_validation.py`：測試用日期、雙方案、預算、餘額、重複、時間重疊、來源及雨天提醒。不是正式 Validation，不保證交通、營業時間、價格數量換算或真實地址。
- `tests/test_mock_tools.py`：12 項測試。既有契約測試 24 項不變。

所有候選景點均為虛構，無真實座標，票價為測試估算或未知；不能當作真實旅遊資訊或 20 個官方景點的驗收證據。天氣工具只回 unavailable；之後由規劃流程套用明確 scenario 覆寫。MockTools(fail_on=['search_attractions']) 可模擬工具失敗。

執行：`python -m pytest tests/test_contracts.py tests/test_mock_tools.py -q`。下一階段使用 travel_agents/ 避開 OpenAI Agents SDK 的 agents 匯入名稱；真正模型工具選擇、協作、規劃與重試尚未實作。
