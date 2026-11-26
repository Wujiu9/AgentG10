# G1 雙 Agent 核心：兩階段執行（Server 2 實測修正）
Travel Planner 第一階段以唯一的 research_trip 工具（auto）委派獨立 Data Researcher，工具完成即結束該次 Runner；第二階段以同一 Planner 角色開啟全新的無工具 Runner，從 Python Evidence 取得精簡候選資料，不傳研究代理的自由文字與工具對話歷史。Data Researcher 自主選擇三個工具；若候選不足或天氣、門票證據缺漏，Python Research Coordinator 有界補查，trace 明確分開標記。每份需求至多兩次委派嘗試（每次 2 輪），每次 Researcher 18 輪，總計 45 次資料工具執行；行程生成每次 1 輪、最多三次候選規劃，修正沿用證據。SDK 遠端 tracing 關閉，保留本機事件。輸出上限委派/研究 1200、行程 4000 tokens；Context 尚待實測。
模型只輸出景點 ID、時間、活動、方案說明；Python 使用實際工具證據組裝景點與價格，不接受模型自報總額。餐費暫定每人每日 200/350，交通 80（步行 0），住宿兩人一房每房每晚 800；這些只是待組員確認的估算，未接正式費用引擎。票價有多筆或單位不明時保持未知。營業時間尚未解析，交通時間無路由驗證；不能當作已查證可行性。雨天模擬優先室內，本階段以室內為硬限制，待組員確認。
公開接口保持 plan_trip / revise_trip；同步執行。預設 live，未安裝正式模組回 BACKEND_UNAVAILABLE；明確設定 mock 才能使用虛構資料。不得把 mock 當作展示真實資料。資料契約不變。正式工具、費用引擎及 UI 尚未整合。模型改採課程 API；模型實際相容性需測試。

## 本機驗收
`python -m pip install -r requirements.txt`
`python -m pytest tests/test_contracts.py tests/test_mock_tools.py tests/test_agents.py -q`
無 API Key 也可執行以上測試。SDK 建構測試不呼叫模型。
真實模型測試：依 docs/course_api.md 設定課程 API（不使用付費商業 API），先通過連線及工具探測，再執行 `python -m core.demo_agent`。請勿提交 .env。模型輸出具隨機性，不保證一次成功。正式驗收須檢視雙方案、trace、驗證及新舊差異。
