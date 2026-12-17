# Group 10 資料來源、票價查證與使用限制

最後更新日期：2026-12-06

## 1. 景點資料
- **來源**：臺北旅遊網 Open API（臺北市政府觀光傳播局）
- **API 網址**：`https://www.travel.taipei/open-api/zh-tw/Attractions/All`
- **技術文件**：`https://www.travel.taipei/open-api/`
- **處理與限制**：
  - 僅保留行政區明確屬於臺北市 12 行政區之景點，每次更新抓取前 5 頁（約 150 筆）以擴大候選池。
  - 缺漏之經緯度保留為 `null`；缺漏之營業時間僅針對已查證官方公告之臺北市場館、公園與夜市補入標準格式，其餘未查證場館保留 `null` 不猜測。
  - 室內／戶外屬性（`indoor`）採場館名稱優先規則判定（如博物館、地下街、大巨蛋、劇院為 `true`；公園、夜市、步道、植物園為 `false`；複合型場域或不明者維持 `null`）。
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
| 國立故宮博物院 | 150（國人優惠） | person | verified | https://www.npm.gov.tw/Articles.aspx?sno=03000060&l=1 | 2026-12-06 |
| 臺北市立動物園（taipei_211） | 100（全票） | person | verified | https://www.zoo.gov.taipei/cp.aspx?n=125620A24C217E2B | 2026-12-06 |
| 國立臺灣博物館鐵道部園區（taipei_2576） | 100（全票） | person | verified | https://www.ntm.gov.tw/content_150.html | 2026-12-06 |
| 國立臺灣博物館本館暨古生物館（taipei_257） | 30（全票） | person | verified | https://www.ntm.gov.tw/content_150.html | 2026-12-06 |
| 國立臺灣博物館南門館 | 20（全票） | person | verified | https://www.ntm.gov.tw/content_150.html | 2026-12-06 |
| 台北偶戲館（taipei_40） | 80（全票） | person | verified | https://www.pact.taipei/ | 2026-12-06 |
| 關渡自然公園（taipei_191） | 60（全票） | person | verified | https://gd-park.org.tw/visit/ticket | 2026-12-06 |
| 台灣設計館（taipei_2274） | 50（全票） | person | verified | https://www.songyancourt.com/tdm | 2026-12-06 |
| 臺北市立天文科學教育館（taipei_41） | 40（展示場） | person | verified | https://tam.gov.taipei/cp.aspx?n=B64052C7930D4913 | 2026-12-06 |
| 臺北市立美術館 / 郵政博物館（taipei_58） | 30（全票） | person | verified | https://museum.post.gov.tw/ | 2026-12-06 |
| 台北當代藝術館 / 國立臺灣科學教育館 | 100（全票） | person | verified | https://www.ntsec.gov.tw/article/detail.aspx?a=37 | 2026-12-06 |
| 二二八國家紀念館（taipei_1980）/ 國家兩廳院（taipei_203） | 0（免費參觀） | person | verified | https://www.228.org.tw/ | 2026-12-06 |
| 臺灣文學基地 / 臺北記憶倉庫 / 新芳春茶行 / 大稻埕戲苑 | 0（免費參觀） | person | verified | https://tlb.nmtl.gov.tw/ | 2026-12-06 |
| 臺北大巨蛋 / 台北車站K區地下街 / CITYLINK南港店 | 0（公共空間免費） | person | verified | https://www.travel.taipei/zh-tw/attraction/details/3812 | 2026-12-06 |
| 中正紀念堂 / 國父紀念館 / 華山1914 / 松山文創園區 / 剝皮寮 | 0（免費參觀） | person | verified | https://www.songshanculturalpark.org/ | 2026-12-06 |
| 臺北市孔廟 / 龍山寺 / 行天宮 / 保安宮 / 慈聖宮 / 臺北植物園 | 0（免費參觀） | person | verified | https://tpbg.tfri.gov.tw/ | 2026-12-06 |
| 臺北市免費公共公園、親山步道與觀光夜市 | 0（免費入場） | person | verified | https://pkl.gov.taipei/ | 2026-12-06 |

- **餐飲、交通與住宿（與 `core/planning.py` 統一標準）**：採明確揭露假設之估算值（`estimated`），餐飲為經濟型每人每日 NT$200、均衡型每人每日 NT$350（人數 × 天數）；交通為步行 NT$0、大眾運輸每人每日 NT$80（人數 × 天數）；住宿為每房每晚 NT$800（兩人一房，房間數 × 晚數）；不宣稱為特定商家或訂房網之即時報價。

## 4. 規則驗證項目（`validation/rules.py`）
- 輸入檢核（`validate_request`）：目的地、臺北當地過去日期、天數（1–3）、人數（1–6）、正整數預算、偏好非空與模擬天氣日期區間。
- 行程檢核（`validate_plans`）：雙方案完整度、每日至少一處景點、整團預算與分類費用重算、未知價格阻擋（`UNKNOWN_PRICE`）、時間重疊（`TIME_OVERLAP`）、重複景點（`DUPLICATE_ATTRACTION`）、休館日檢查（`CLOSED_DAY`）、營業時間檢查（`OUTSIDE_OPENING_HOURS`，支援中文上午／下午／時分與附屬設施區塊過濾）、資料來源與經緯度告警。
