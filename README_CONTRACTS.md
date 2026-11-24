# 第一階段：共用資料契約
在 AgentG10 根目錄且已啟用 .venv 執行：
```
python -m pip install -r requirements.txt
python -m pytest tests/test_contracts.py -q
```
此包不會建立 Agent、不會呼叫網路或模型、不需 API Key。測試通過只代表資料契約測試通過。
請先檢查 git status，僅將本包指定檔案加入暫存區並推送 feature/ai-agent。通知組員審閱 docs/interface_contract.md 與 tests/fixtures；確認後才凍結契約。原本 README.md 不覆蓋。
