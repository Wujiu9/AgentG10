# G1 → G2 驗收準備與模組交接

狀態：預先定義的測試計畫，並非實際 LLM 或正式資料驗收結果。基準 Git commit `c7537ee`（使用者提供之本機截圖），本補丁只新增檔案，不修改共用契約或組員模組。規格書第 4、13–16 頁要求雙方案、降預算、雨天、異常、10 組獨立需求及真實執行紀錄。

## 不需網路的操作

```powershell
python -m pytest tests/test_acceptance.py -q
python -m core.acceptance --list
```

`--list` 不需要 `.env`，不呼叫 API。測試中的 trace 皆為合成測試事件，不能當成真實 Agent 證據。

## 等課程 API 確認可用後（現在不要執行）

先設定 `.env`（參考 `.env.example`，金鑰僅本機保存），以 `core.probe_course_api` 的 connectivity、capabilities、sdk 分別驗證。若 schema 失敗而 Tool Calling 正常，可以先維持 text 模式；若 Tool Calling 失敗，應先解決模型部署相容性。

```powershell
python -m core.acceptance --execute --mode mock --case A01 --out tests/results/acceptance_mock_01.json
```

`mock` 僅表示使用虛構資料工具，`--execute` 仍會呼叫真實課程模型。基準成功後才分別測試降預算及雨天（R01/R02 自動包含 A01）：

```powershell
python -m core.acceptance --execute --mode mock --case R01 R02 --out tests/results/acceptance_mock_revision_01.json
```

待正式 tools/validation 完成、整合並通過驗證，使用 `--mode live` 先測 A01，再分批測其他案例；不要在共享模型壅塞時一次呼叫大量需求。`--case all` 為 10 組獨立需求及兩個基準修訂案例的完整測試，並非現在的操作指令。日期預設臺北當地兩天後；可用 `--start-date YYYY-MM-DD` 指定且不得為過去日期。輸出檔不覆蓋舊結果。

結果記錄實際輸入、模型名稱、資料模式、耗時、工具呼叫次數、Planner 嘗試次數、回傳 JSON 及檢查結果；系統級錯誤停止後續案例。`pass` 為自動檢查通過，`fail` 為未通過，`review` 為需人工核對（例如降預算後無實質變更），`blocked` 為依賴未成功。`not_run` 為未執行。API 錯誤不可算作預算不足的成功測試。不要把 mock、合成測試、未執行案例混入正式 live 成功率。保存失敗結果；不應刪除失敗後只呈現成功。上傳紀錄前檢查有無敏感資料；不提交 `.env`。

## 手動驗收及交接清單（未完成）

| 項目 | 交付/驗收 |
|---|---|
| 資料工具 | `tools/attractions.py`, `weather.py`, `prices.py`；匯入 `core.contracts`，依介面傳 Pydantic 物件；附來源、單元測試、快取資訊 |
| Validation | `validation/rules.py` 的 `validate_request(request)` / `validate_plans(response,request)`；能拒絕超預算、時間重疊、重複及資料不足；未知票價非免費 |
| 正式費用 | 目前 `core/planning.py` 仍為暫定估算；組員交付費用工具後確認單位、房數/晚數、分類、公式並接入，不可僅以 Validator 取代計算 |
| UI | `app.py` / `ui/`；可直接呼叫同步 `core.facade.plan_trip` / `revise_trip`；用 `PlanningResponse.model_dump(mode='json')` 顯示；錯誤不得呈現為成功 |
| UI 離線開發 | 先使用 `tests/fixtures/` 三類 response 樣本，不將虛構景點顯示為真實行程 |
| 資料量 | 至少 20 個有效臺北候選、3 個有來源票價範例；正式資料與來源須人工核對 |
| 行程品質 | 人工確認景點地址、營業資訊、交通可行性、偏好及地圖；未確認要標示，不可把估算當即時價格 |
| 雨天/降預算 | 核對前後景點、時間、費用、原因；若原本已符合，不強行聲稱有變更；模擬天氣不得冒充預報 |
| 錄影 | 網頁組員在自己的電腦依 README 啟動、操作、錄影，6 分鐘內；確認 VPN/API 可用；不含金鑰 |

自動檢查不涵蓋所有 T01–T18：網頁、冷啟動、正式資料來源、交通可行性、營業時間、UI 及影片仍需獨立驗收。完整正式測試須在三人模組整合後進行。案例 A09 的可行性也是預期而非保證，若正式估算規則證實不可行應保留實測結果並註明，而非調整結果迎合預期。
