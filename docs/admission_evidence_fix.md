# G2: 門票證據整合

- 基準：AI Agent f8792af、data-validation c63edda、UI 7457d7b。
- 問題：景點資料已附 verified 門票，但以景點 ID 再查價可能得到 unknown，原本會覆蓋既有價格。
- 修正：核心 `admission_price()` 共用票價選擇規則，規劃輸入、費用組裝及預算修正均使用它。
  - 未執行查價：維持原本合法的景點票價。
  - 查價未回傳門票，或僅回傳 unknown/estimated：保留既有合法 verified 門票及來源、查閱時間、計價單位。
  - 查價回傳唯一合法 verified 門票：維持原本的查價優先策略。
  - 多筆門票或不支援的計價單位：維持 unknown，不任意擇一。
  - 缺乏 verified 證據時，不用估算值覆蓋明確的 unknown 查價結果；unknown 不視為免費。
- 不修改資料工具的原始回傳、不新增或查證真實票價、不更動固定費用估算、共用契約或前端。
- 本修正不能解決正式景點票價覆蓋率低，也不代表票價仍有效；後續須由資料模組補齊及維護證據。本次未加入票價有效期限或多種 verified 票價衝突的辨識。
- 測試：`python -m pytest tests/test_admission_evidence.py -q`，再執行 `python -m pytest -q`。
