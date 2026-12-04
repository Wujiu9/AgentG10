# Group 10 資料來源、票價查證與使用限制

最後更新日期：2026-11-27

## 1. 景點資料
- **來源**：臺北旅遊網 Open API（臺北市政府觀光傳播局）
- **API 網址**：`https://www.travel.taipei/open-api/zh-tw/Attractions/All`
- **技術文件**：`https://www.travel.taipei/open-api/`
- **處理與限制**：
  - 僅保留行政區明確屬於臺北市 12 行政區之景點，每次更新抓取前 5 頁以擴大候選池。
  - 缺漏之營業時間與經緯度保留為 `null`，不自動補造。
  - 本機快取儲存於 `data/attractions_cache.json`，保留實際擷取時間戳 `fetched_at`，連線失敗退回快取時不偽稱為即時資料。

## 2. 天氣預報資料
- **來源**：Open-Meteo Forecast API
- **API 網址**：`https://api.open-meteo.com/v1/forecast`
- **技術文件**：`https://open-meteo.com/en/docs`
- **處理與限制**：
  - 以臺北市中心座標（25.0330, 121.5654）與 `Asia/Taipei` 時區查詢 16 天內之預報。
  - 超出預報區間或連線異常時回傳 `status="unavailable"` 且 `precipitation_probability=null`。
  - 使用者切換模擬雨天時標註 `status="scenario"`，絕不冒充真實天氣預報。

## 3. 票價與費用分類規則
所有費用項目明確標註 `verified`（官方查證）、`estimated`（估算假設）或 `unknown`（未知，金額為 `null`，絕不當作 0 元計入）。`get_price_info(attraction_id)` 支援以官方對照 ID 或自動反查 `data/attractions_cache.json` 中的景點名稱進行比對。

| 景點名稱 / 類型 | 票價（TWD） | 計價單位 | 證據類別 | 官方來源網址 | 查閱日期 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 國立故宮博物院 | 150（國人優惠） | person | verified | https://www.npm.gov.tw/Articles.aspx?sno=03000060&l=1 | 2026-11-27 |
| 臺北市立動物園 | 100（全票） | person | verified | https://www.zoo.gov.taipei/cp.aspx?n=125620A24C217E2B | 2026-11-27 |
| 國立臺灣博物館（含古生物館 taipei_257） | 30（全票） | person | verified | https://www.ntm.gov.tw/content_150.html | 2026-11-27 |
| 臺北市立美術館 | 30（普通票） | person | verified | https://www.tfam.museum/Common/editor.aspx?id=26 | 2026-11-27 |
| 台北當代藝術館 | 100（普通票） | person | verified | https://www.moca.taipei/tw/Visit | 2026-11-27 |
| 國立臺灣科學教育館 | 100（常設展） | person | verified | https://www.ntsec.gov.tw/article/detail.aspx?a=37 | 2026-11-27 |
| 臺北市立天文科學教育館 | 40（展示場） | person | verified | https://tam.gov.taipei/cp.aspx?n=B64052C7930D4913 | 2026-11-27 |
| 國立中正紀念堂 / 國父紀念館 | 0（免費參觀） | person | verified | https://www.cksmh.gov.tw/content_83.html | 2026-11-27 |
| 台北探索館 / 北投溫泉博物館 / 北投圖書館 | 0（免費參觀） | person | verified | https://discovery.gov.taipei/ | 2026-11-27 |
| 華山1914 / 松山文創園區 / 剝皮寮 / 四四南村 | 0（免費入園） | person | verified | https://www.songshanculturalpark.org/ | 2026-11-27 |
| 臺北市孔廟 / 龍山寺 / 行天宮 / 保安宮 / 林安泰古厝 | 0（免費參觀） | person | verified | https://tctcc.taipei/ | 2026-11-27 |
| 臺北市公共公園、親山步道與觀光夜市 | 0（免費入場） | person | verified | https://pkl.gov.taipei/ | 2026-11-27 |

- **餐飲、交通與住宿（與 `core/planning.py` 統一標準）**：採明確揭露假設之估算值（`estimated`），餐飲為經濟型每人每日 NT$200、均衡型每人每日 NT$350（人數 × 天數）；交通為步行 NT$0、大眾運輸每人每日 NT$80（人數 × 天數）；住宿為每房每晚 NT$800（兩人一房，房間數 × 晚數）；不宣稱為特定商家或訂房網之即時報價。
