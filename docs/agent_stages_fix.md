# Step 54 真實模型除錯修正（基準 17c64da）

實測兩次完整規劃均失敗。診斷紀錄明確顯示 `ModelBehaviorError: Tool search_attractions not found in agent Travel Planner`，原始 run 有 Researcher 景點工具成功事件，診斷 run 沒有任何資料工具事件。不能從兩份紀錄斷言 vLLM 或 SDK 的底層原因，也不能假設只調整提示詞即可根治。

修正：Planner 第一階段只具 research_trip 工具，保留 auto，使用 SDK 的 stop_on_first_tool 結束委派階段；第二階段使用同角色的獨立 Agent instance，無工具、tool_choice=none、單輪生成。Python 從 Evidence 轉送候選 ID、標籤、室內性、價格、天氣等欄位，不轉送研究代理自由文字。若研究結果不完整，Research Coordinator 在原有 45 次工具總上限內補查，不偽裝為模型自主呼叫。修正迴圈重用證據。驗收工具要求真實委派事件與 Data Researcher 自己的景點工具成功事件；只靠補查的成功行程不得宣稱通過代理自主性驗收。

不改 contracts.py、正式資料模組介面、plan_trip/revise_trip、API 設定或 requirements。未修改費用估算、交通與營業時間的既有限制。text 模式保留，schema 模式只作用於無工具的行程生成階段。此為針對已觀察錯誤的設計修正，不代表真實模型已通過。模型仍可能未選擇委派、輸出錯誤或截斷 JSON；Context 及部署相容性需驗收。

## 測試
```
python -m pytest -q
```
預期在已安裝 SDK 的 Server 2 為 88 passed（原 80 + 新 8）；開發容器未安裝 SDK，3 項 SDK 建構測試跳過，其他測試使用腳本 runner/真實 Python 證據，不呼叫課程模型。

## 單次真實驗收（Server 2，已啟用 agentg10）
```
export LLM_MODEL=qwen3-14b LLM_OUTPUT_MODE=text TRAVEL_DATA_MODE=mock
python -u -m core.acceptance --execute --mode mock --case A01 --out acceptance_A01_stages.json
```
確認 summary、response_status、validation、delegate、Data Researcher 的 tool_call、draft 事件與雙方案。若 A01 失敗，保留 JSON 再分析；若成功才繼續 R01/R02。此仍是真實模型搭配模擬景點，並非正式資料驗收。輸出檔不得直接提交 Git，先檢查是否有敏感資訊。不要覆蓋原始失敗紀錄。
