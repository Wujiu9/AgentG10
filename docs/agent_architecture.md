# G1 雙 Agent 核心（待 SDK 與真實模型驗收）
Travel Planner 以 research_trip 工具委派獨立 Data Researcher，後者自主選擇三個 Python 工具。Runner 限制每次 Planner 6 輪、Researcher 18 輪；每次規劃最多兩次委派（跨重試共用）、45 次資料工具執行及三次候選規劃。SDK 內建遠端 tracing 關閉；本地 trace 記錄實際事件，不記金鑰或私有推理。模型仍接收旅遊需求及工具資料。
模型只輸出景點 ID、時間、活動、方案說明；Python 使用實際工具證據組裝景點與價格，不接受模型自報總額。餐費暫定每人每日 200/350，交通 80（步行 0），住宿兩人一房每房每晚 800；這些只是待組員確認的估算，未接正式費用引擎。票價有多筆或單位不明時保持未知。營業時間尚未解析，交通時間無路由驗證；不能當作已查證可行性。雨天模擬優先室內，本階段以室內為硬限制，待組員確認。
公開接口保持 plan_trip / revise_trip；同步執行。預設 live，未安裝正式模組回 BACKEND_UNAVAILABLE；明確設定 mock 才能使用虛構資料。不得把 mock 當作展示真實資料。資料契約不變。正式工具、費用引擎及 UI 尚未整合。模型名稱、API 額度需另行確認。

## 本機驗收
`python -m pip install -r requirements.txt`
`python -m pytest tests/test_contracts.py tests/test_mock_tools.py tests/test_agents.py -q`
無 API Key 也可執行以上測試。SDK 建構測試不呼叫模型。
真實模型測試：複製 .env.example 為 .env，填入自己的 API Key 及可用模型名稱，保持 mock。執行 `python -m core.demo_agent`。此操作會使用 API 額度，結果保存在本機輸出；尚未進行。請勿提交 .env。模型輸出具隨機性，不保證一次成功。正式驗收須檢視雙方案、trace、驗證及新舊差異。
