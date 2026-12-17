from datetime import date, datetime, timedelta
from typing import Dict, Any, List, Optional, Tuple
import plotly.graph_objects as go
import streamlit as st


def inject_custom_css() -> None:
    """注入側邊欄感應式（Hover）展開樣式與箭頭差異對照樣式。"""
    st.markdown(
        """
        <style>
        /* 側邊欄主旅程群組卡片 */
        [data-testid="stSidebar"] div[data-testid="stVerticalBlockBorderWrapper"] {
            transition: all 0.25s ease-in-out;
            border-radius: 10px;
            margin-bottom: 6px;
        }
        [data-testid="stSidebar"] div[data-testid="stVerticalBlockBorderWrapper"]:hover {
            border-color: #2B7A78 !important;
            box-shadow: 0 4px 12px rgba(43, 122, 120, 0.15);
        }
        /* 預設將非選中主旅程的子微調區塊收合，滑鼠懸停 (hover) 時感應展開 */
        [data-testid="stSidebar"] div[data-testid="stVerticalBlockBorderWrapper"] .rev-sublist {
            max-height: 0;
            opacity: 0;
            overflow: hidden;
            transition: max-height 0.3s ease, opacity 0.25s ease;
        }
        [data-testid="stSidebar"] div[data-testid="stVerticalBlockBorderWrapper"]:hover .rev-sublist,
        [data-testid="stSidebar"] div[data-testid="stVerticalBlockBorderWrapper"].is-active .rev-sublist {
            max-height: 500px;
            opacity: 1;
        }
        /* 微調前後箭頭對照卡片 */
        .diff-arrow-box {
            background-color: #F8FAFC;
            border: 1px solid #CBD5E1;
            border-radius: 8px;
            padding: 12px 16px;
            margin-bottom: 8px;
        }
        .arrow-badge {
            display: inline-block;
            background: #2B7A78;
            color: #FFFFFF;
            font-weight: bold;
            padding: 2px 10px;
            border-radius: 12px;
            margin: 0 8px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_sidebar(
    history: List[Dict[str, Any]],
    current_trip_idx: Optional[int],
    current_rev_idx: Optional[int],
) -> Tuple[Optional[int], Optional[int]]:
    """
    渲染側邊欄：外層為近三次不同旅程（不同開頭），
    滑鼠懸停在某個旅程上時，會感應浮現並展開該旅程的原始版與近三次微調歷史。
    Returns: (updated_trip_idx, updated_rev_idx)
    """
    inject_custom_css()
    new_trip_idx = current_trip_idx
    new_rev_idx = current_rev_idx

    with st.sidebar:
        st.header("🕒 近三次旅程與微調紀錄")
        if not history:
            st.info("目前尚無搜尋紀錄，請在右側設定條件並送出規劃。")
            return new_trip_idx, new_rev_idx

        st.caption("💡 將滑鼠移至下方旅程項目上，即可展開該行程的**近三次微調紀錄**並點擊跳轉：")

        for t_idx in range(len(history) - 1, -1, -1):
            trip_group = history[t_idx]
            is_trip_selected = (t_idx == current_trip_idx)
            versions: List[Dict[str, Any]] = trip_group["versions"]
            latest_ver = versions[-1]
            latest_status = latest_ver["response_dict"].get("status", "error")
            status_badge = "✅" if latest_status == "ok" else ("⚠️" if latest_status == "partial" else "❌")

            with st.container(border=True):
                main_prefix = "👉 " if is_trip_selected else ""
                rev_count = len(versions) - 1
                rev_tag = f"（含 {rev_count} 次微調）" if rev_count > 0 else "（原始規劃）"
                main_btn_label = f"{main_prefix}{status_badge} {trip_group['base_label']} {rev_tag}"

                if st.button(
                    main_btn_label,
                    key=f"trip_main_{trip_group['group_id']}_{t_idx}",
                    use_container_width=True,
                    type="primary" if (is_trip_selected and current_rev_idx == len(versions) - 1) else "secondary",
                ):
                    new_trip_idx = t_idx
                    new_rev_idx = len(versions) - 1

                # 感應式展開區域：顯示原始版本 + 最多近三次微調紀錄（不顯示版本號）
                st.markdown('<div class="rev-sublist">', unsafe_allow_html=True)
                st.caption("↳ 滑鼠感應展開・紀錄切換：")
                for v_idx, ver in enumerate(versions):
                    is_ver_active = is_trip_selected and (v_idx == current_rev_idx)
                    v_req_id = ver["response_dict"].get("request_id", "")
                    v_status = ver["response_dict"].get("status", "error")
                    v_icon = "✅" if v_status == "ok" else ("⚠️" if v_status == "partial" else "❌")

                    if v_idx == 0:
                        v_title = f"🌱 初始規劃 [{v_req_id}]"
                    else:
                        note_txt = ver.get("short_note", "")
                        v_title = f"🔄 微調 [{v_req_id}] ({note_txt})" if note_txt else f"🔄 微調 [{v_req_id}]"

                    if st.button(
                        f"{'▶ ' if is_ver_active else ' '}{v_icon} {v_title}",
                        key=f"ver_btn_{trip_group['group_id']}_{t_idx}_{v_idx}",
                        use_container_width=True,
                        type="primary" if is_ver_active else "secondary",
                    ):
                        new_trip_idx = t_idx
                        new_rev_idx = v_idx
                st.markdown("</div>", unsafe_allow_html=True)

    return new_trip_idx, new_rev_idx


def render_request_form(
    can_revise: bool,
    current_trip_label: Optional[str] = None,
) -> Tuple[Dict[str, Any], bool, bool]:
    """
    渲染 TripRequest 輸入表單與操作按鈕。
    can_revise: 僅當目前檢視的行程狀態為 'ok' 時為 True。
    """
    st.title("✈️ 臺北市智慧旅遊規劃助手 (AgentG10)")

    with st.container(border=True):
        col1, col2, col3, col4 = st.columns([1.2, 1, 1, 1.2])
        with col1:
            destination = st.selectbox("1. 目的地 (固定)", ["臺北市"], disabled=True)
        with col2:
            start_date = st.date_input("2. 出發日期", value=date.today() + timedelta(days=1))
        with col3:
            days = st.selectbox("3. 旅遊天數", [1, 2, 3], index=1)
        with col4:
            party_size = st.number_input("4. 旅遊人數 (1–6人)", min_value=1, max_value=6, value=2, step=1)

        col5, col6, col7 = st.columns([1.2, 1.2, 1.2])
        with col5:
            budget_twd = st.number_input("5. 全團總預算 (TWD)", min_value=500, max_value=500000, value=6000, step=500)
        with col6:
            transport_mode = st.selectbox(
                "6. 主要交通方式",
                ["public_transit_walking", "mrt", "bus", "walking"],
                format_func=lambda x: {
                    "public_transit_walking": "大眾運輸 + 步行 ",
                    "mrt": "捷運為主 ",
                    "bus": "公車為主 ",
                    "walking": "純步行",
                }[x],
            )
        with col7:
            pace = st.selectbox(
                "7. 行程節奏",
                ["normal", "relaxed"],
                format_func=lambda x: "適中 (normal)" if x == "normal" else "悠閒 (relaxed)",
            )

        col8, col9 = st.columns([2, 1.5])
        with col8:
            selected_prefs = st.multiselect(
                "8. 旅遊偏好 (可複選)",
                ["美食", "歷史", "自然", "親子", "室內", "文創", "夜市", "博物館"],
                default=["美食", "歷史"],
            )
            custom_pref = st.text_input("額外自由輸入偏好 (選填，將併入 preferences)", placeholder="例如：咖啡廳、看夜景...")
        with col9:
            enable_rain_sim = st.checkbox("啟用情境模擬：指定日期下雨")
            weather_override: Optional[Dict[str, Any]] = None
            if enable_rain_sim:
                sim_date = st.date_input(
                    "模擬下雨日期",
                    value=start_date,
                    min_value=start_date,
                    max_value=start_date + timedelta(days=days - 1),
                )
                weather_override = {
                    "date": sim_date.isoformat(),
                    "condition": "rain",
                    "mode": "scenario",
                }

        preferences = list(selected_prefs)
        if custom_pref.strip():
            preferences.append(custom_pref.strip())

        raw_request_dict: Dict[str, Any] = {
            "destination": destination,
            "start_date": start_date.isoformat(),
            "days": days,
            "party_size": party_size,
            "budget_twd": int(budget_twd),
            "preferences": preferences,
            "transport_mode": transport_mode,
            "pace": pace,
            "weather_override": weather_override,
        }

        btn_col1, btn_col2, msg_col = st.columns([1.3, 1.7, 2.6])
        with btn_col1:
            submit_new = st.button(
                "🚀 開啟新旅程規劃 ",
                type="primary",
                use_container_width=True,
            )
        with btn_col2:
            submit_revise = st.button(
                "🔄 微調當前旅程  ",
                disabled=not can_revise,
                use_container_width=True,
                help="僅當目前檢視的規劃狀態為成功 (ok) 時，才可作為微調基準。",
            )
        with msg_col:
            if can_revise and current_trip_label:
                st.caption(f"📌 微調將歸入目前旅程群組：**{current_trip_label}**")
            else:
                st.caption("ℹ️ 需先產生狀態為成功 (`ok`) 的規劃，方可啟用微調功能。")

    return raw_request_dict, submit_new, submit_revise


def _weather_label(weather: Dict[str, Any]) -> str:
    status = weather.get("status", "unavailable")
    probability = weather.get("precipitation_probability")
    if status == "scenario":
        return "模擬雨天" if weather.get("condition") == "rain" else "情境模擬"
    if status == "forecast":
        return f"天氣預報（降雨機率 {probability}%）" if probability is not None else "天氣預報"
    return "天氣資料未取得"


def build_flowchart_dot(option: Dict[str, Any]) -> str:
    """將 PlanOption 轉換為 Graphviz DOT 流程圖語法。"""
    label = option.get("label", option.get("option_id", ""))
    total_cost = option.get("total_cost_twd")
    cost_str = f"NT${total_cost:,}" if isinstance(total_cost, (int, float)) else "總額未知 (null)"

    nodes = [f'Start [label="出發：臺北市\\n({label} | {cost_str})", fillcolor="#DEF2F1"];']
    edges = []
    prev_node = "Start"

    for day_plan in option.get("days", []):
        day_date = day_plan.get("date", "")
        weather = day_plan.get("weather") or {}
        w_str = _weather_label(weather)

        day_node_id = f"Day_{day_date.replace('-', '_')}"
        stops = day_plan.get("stops", [])

        stop_lines = []
        for s in stops:
            attr_name = (s.get("attraction") or {}).get("name") or s.get("attraction_id", "未命名景點")
            t_start = str(s.get("start_time", ""))[:5]
            t_end = str(s.get("end_time", ""))[:5]
            act = s.get("activity", "")
            stop_lines.append(f"[{t_start}-{t_end}] {attr_name} ({act})")

        stops_text = "\\n".join(stop_lines) if stop_lines else "無排定行程"
        node_label = f"📅 {day_date} ({w_str})\\n{stops_text}"
        nodes.append(f'{day_node_id} [label="{node_label}"];')
        edges.append(f"{prev_node} -> {day_node_id};")
        prev_node = day_node_id

    nodes.append('End [label="旅程結束 / 返程", fillcolor="#DEF2F1"];')
    edges.append(f"{prev_node} -> End;")

    return f"""
    digraph G {{
        rankdir=LR;
        node [shape=box, style="rounded,filled", fillcolor="#E8F4F8", color="#2B7A78", fontname="Sans-Serif"];
        edge [color="#3AAFA9", penwidth=2];
        {' '.join(nodes)}
        {' '.join(edges)}
    }}
    """


def render_geographic_map(option: Dict[str, Any]) -> None:
    """使用 Plotly Scattermap (OpenStreetMap 底圖) 繪製真實地理地圖與每日景點動線。"""
    day_colors = ["#E74C3C", "#2980B9", "#27AE60"]

    fig = go.Figure()
    all_lats: List[float] = []
    all_lons: List[float] = []
    missing_coords: List[str] = []

    for d_idx, day_plan in enumerate(option.get("days", [])):
        day_date = day_plan.get("date", f"Day {d_idx + 1}")
        color = day_colors[d_idx % len(day_colors)]

        day_lats: List[float] = []
        day_lons: List[float] = []
        day_texts: List[str] = []
        day_hovers: List[str] = []

        for s_idx, stop in enumerate(day_plan.get("stops", [])):
            attr = stop.get("attraction") or {}
            name = attr.get("name") or stop.get("attraction_id", "未命名景點")
            lat = attr.get("latitude")
            lon = attr.get("longitude")
            t_range = f"{str(stop.get('start_time', ''))[:5]}–{str(stop.get('end_time', ''))[:5]}"

            if lat is not None and lon is not None:
                f_lat, f_lon = float(lat), float(lon)
                order_tag = f"D{d_idx + 1}-{s_idx + 1}"
                day_lats.append(f_lat)
                day_lons.append(f_lon)
                day_texts.append(order_tag)
                day_hovers.append(
                    f"<b>[{order_tag}] {name}</b><br>"
                    f"📅 Day {d_idx + 1} ({day_date}) {t_range}<br>"
                    f"📍 {attr.get('district', '')}・{attr.get('address', '無地址資料')}"
                )
                all_lats.append(f_lat)
                all_lons.append(f_lon)
            else:
                missing_coords.append(f"Day {d_idx + 1}：{name}")

        if day_lats:
            fig.add_trace(
                go.Scattermap(
                    lat=day_lats,
                    lon=day_lons,
                    mode="markers+lines+text",
                    name=f"Day {d_idx + 1} ({day_date})",
                    marker=dict(size=14, color=color),
                    line=dict(width=3, color=color),
                    text=day_texts,
                    textposition="top center",
                    hovertext=day_hovers,
                    hoverinfo="text",
                )
            )

    if missing_coords:
        st.caption(f"⚠️ 以下景點缺少經緯度座標，未標記於地圖上：{'、'.join(missing_coords)}")

    if not all_lats:
        st.info("📍 目前方案中的景點皆無經緯度資料，無法繪製地理地圖。")
        return

    center_lat = sum(all_lats) / len(all_lats)
    center_lon = sum(all_lons) / len(all_lons)

    fig.update_layout(
        map=dict(
            style="open-street-map",
            center=dict(lat=center_lat, lon=center_lon),
            zoom=11.8,
        ),
        margin=dict(l=0, r=0, t=10, b=0),
        height=420,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
    )

    st.plotly_chart(fig, use_container_width=True)
    st.caption("圖例：🔴 Day 1 ｜ 🔵 Day 2 ｜ 🟢 Day 3（滑鼠移至標記點可檢視時間與地址）")


def _format_evidence_badge(evidence: Optional[str]) -> str:
    """將 PriceItem.evidence 轉為易讀的中文標籤。"""
    mapping = {
        "verified": "✅ 已查證 ",
        "estimated": "📊 估算值 ",
        "unknown": "❓ 未知價格 ",
    }
    return mapping.get(evidence or "", f"ℹ️ {evidence or '未標示'}")


def _collect_price_metadata(option: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """從 Stop.attraction.admission (PriceItem) 收集每個 cost_ref 的證據類型、來源與說明。"""
    meta_map: Dict[str, Dict[str, Any]] = {}
    for day_plan in option.get("days", []):
        for stop in day_plan.get("stops", []):
            attr = stop.get("attraction") or {}
            admission = attr.get("admission")
            if isinstance(admission, dict):
                info = {
                    "evidence": admission.get("evidence"),
                    "source": admission.get("source") or admission.get("source_url") or attr.get("source_url"),
                    "fetched_at": admission.get("fetched_at") or attr.get("fetched_at"),
                    "note": admission.get("note"),
                    "unit": admission.get("unit"),
                }
                for ref_id in stop.get("cost_refs", []):
                    meta_map[ref_id] = info
    return meta_map


def _extract_price_details(item: Dict[str, Any], meta_fallback: Dict[str, Any]) -> Dict[str, Any]:
    """相容 CostLine.price 為 int/float、None 或嵌套 PriceItem dict 的情況。"""
    raw_price = item.get("price")
    price_obj: Dict[str, Any] = raw_price if isinstance(raw_price, dict) else {}
    # 正式 CostLine.price 是 PriceItem；不可將其他景點的證據補進未知價格。
    if isinstance(raw_price, dict):
        return {
            "numeric_price": price_obj.get("amount_twd"),
            "evidence": price_obj.get("evidence"),
            "source": price_obj.get("source_url"),
            "fetched_at": price_obj.get("checked_at"),
            "note": price_obj.get("note"),
            "unit": price_obj.get("unit"),
        }
    numeric_price = raw_price

    return {
        "numeric_price": numeric_price,
        "evidence": (
            item.get("evidence")
            or price_obj.get("evidence")
            or meta_fallback.get("evidence")
            or ("unknown" if numeric_price is None else "estimated")
        ),
        "source": (
            item.get("source")
            or item.get("source_url")
            or price_obj.get("source")
            or price_obj.get("source_url")
            or meta_fallback.get("source")
        ),
        "fetched_at": item.get("fetched_at") or price_obj.get("fetched_at") or meta_fallback.get("fetched_at"),
        "note": item.get("note") or price_obj.get("note") or meta_fallback.get("note"),
        "unit": item.get("unit") or meta_fallback.get("unit"),
    }


def render_option_details(selected_opt: Dict[str, Any]) -> None:
    """渲染單一方案的 Graphviz 流程圖、真實地理地圖、每日行程與含證據來源的費用明細。"""
    if selected_opt.get("strategy_summary"):
        st.markdown(f"**策略摘要**：{selected_opt['strategy_summary']}")

    for w in selected_opt.get("warnings", []):
        st.warning(f"⚠️ {w}")

    # 1. 動線視覺化：Graphviz 流程圖 + 真實地理地圖
    st.subheader(f"🗺️ 行程動線與地理分布（{selected_opt.get('label', '')}）")
    vis_col1, vis_col2 = st.columns([1.1, 1])
    with vis_col1:
        st.markdown("**📌 時序動線流程圖**")
        st.graphviz_chart(build_flowchart_dot(selected_opt), use_container_width=True)
    with vis_col2:
        st.markdown("**🌍 景點真實地理地圖**")
        render_geographic_map(selected_opt)

    # 2. 每日文字行程 & 含證據來源的費用明細
    st.subheader("📝 每日行程與費用證據明細")
    col_itinerary, col_budget = st.columns([1.5, 1.3])

    with col_itinerary:
        with st.container(border=True):
            for day_plan in selected_opt.get("days", []):
                w_info = day_plan.get("weather") or {}
                w_badge = f"天氣：{_weather_label(w_info)}"

                st.markdown(f"#### 📅 {day_plan.get('date')} ｜ {w_badge}")
                for stop in day_plan.get("stops", []):
                    attr = stop.get("attraction") or {}
                    attr_name = attr.get("name", stop.get("attraction_id"))
                    district = attr.get("district", "")
                    t_range = f"{str(stop.get('start_time', ''))[:5]}–{str(stop.get('end_time', ''))[:5]}"

                    adm = attr.get("admission")
                    adm_tag = ""
                    if isinstance(adm, dict):
                        ev_badge = _format_evidence_badge(adm.get("evidence"))
                        adm_p = adm.get("amount_twd")
                        price_txt = f"NT${adm_p:,}" if isinstance(adm_p, (int, float)) else "未知"
                        adm_tag = f"｜門票：{price_txt}（{ev_badge}）"

                    st.markdown(
                        f"- **`{t_range}` {attr_name}**（{district}・{stop.get('duration_minutes', 0)} 分鐘）：{stop.get('activity', '')}{adm_tag}"
                    )

    with col_budget:
        with st.container(border=True):
            st.markdown("#### 💰 分類費用總覽 (TWD)")
            cb = selected_opt.get("cost_breakdown", {})
            cat_names = {
                "admission": "門票 ",
                "transport": "交通 ",
                "food": "餐飲 ",
                "lodging": "住宿 ",
                "other": "其他 ",
            }
            for cat_key, cat_label in cat_names.items():
                val = cb.get(cat_key)
                val_str = f"NT$ {val:,}" if isinstance(val, (int, float)) else "未知 (null)"
                st.write(f"- {cat_label}：{val_str}")

            st.divider()
            tot_val = selected_opt.get("total_cost_twd")
            rem_val = selected_opt.get("remaining_budget_twd")
            st.markdown(f"**總計花費：{f'NT$ {tot_val:,}' if isinstance(tot_val, (int, float)) else '未知 (null)'}**")
            st.markdown(f"**剩餘預算：{f'NT$ {rem_val:,}' if isinstance(rem_val, (int, float)) else '未知 (null)'}**")

        with st.container(border=True):
            st.markdown("#### 🧾 逐項價格證據與資料來源")
            price_meta_map = _collect_price_metadata(selected_opt)
            cost_items = selected_opt.get("cost_items", [])

            if not cost_items:
                st.caption("無逐項費用明細。")
            else:
                for item in cost_items:
                    item_id = item.get("id", "")
                    sub = item.get("subtotal_twd")
                    sub_s = f"NT$ {sub:,}" if isinstance(sub, (int, float)) else "未知 (null)"
                    qty = item.get("quantity", 1)

                    details = _extract_price_details(item, price_meta_map.get(item_id, {}))
                    unit_price = details["numeric_price"]
                    badge = _format_evidence_badge(details["evidence"])

                    if isinstance(unit_price, (int, float)):
                        unit = {"person": "人", "group": "團", "night": "晚", "item": "項"}.get(details.get("unit"), "")
                        unit_suffix = f"/{unit}" if unit else ""
                        price_detail = f"單價 NT${unit_price:,}{unit_suffix} × {qty}"
                    else:
                        price_detail = f"單價未知 × {qty}"

                    st.markdown(f"**{item.get('label', item_id)}**：`{sub_s}`（{price_detail}）")
                    st.caption(f"證據等級：{badge}")

                    if details["source"]:
                        st.caption(f"🔗 資料來源：{details['source']}")
                    if details["fetched_at"]:
                        st.caption(f"🕒 查閱時間：{details['fetched_at']}")
                    if details["note"]:
                        st.caption(f"📝 備註/假設：{details['note']}")
                    st.markdown("---")


def _extract_option_attractions(resp: Optional[Dict[str, Any]], option_id: str) -> List[str]:
    """依序提取指定方案的景點名稱清單（供前後路線箭頭比對）。"""
    if not resp:
        return []
    for opt in resp.get("options", []):
        if opt.get("option_id") == option_id:
            names: List[str] = []
            for d in opt.get("days", []):
                for s in d.get("stops", []):
                    attr = s.get("attraction") or {}
                    names.append(attr.get("name") or s.get("attraction_id", "未命名"))
            return names
    return []


def _build_attraction_lookup(
    current_resp: Dict[str, Any],
    previous_resp: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """建立 attraction_id -> 景點名稱 對照表。"""
    lookup: Dict[str, str] = {}
    for resp in (previous_resp, current_resp):
        if not resp:
            continue
        for opt in resp.get("options", []):
            for day_plan in opt.get("days", []):
                for stop in day_plan.get("stops", []):
                    attr_id = stop.get("attraction_id")
                    attr = stop.get("attraction") or {}
                    attr_name = attr.get("name")
                    if attr_id and attr_name:
                        lookup[attr_id] = attr_name
    return lookup


def render_revision_arrow_comparison(
    current_ver: Dict[str, Any],
    previous_ver: Dict[str, Any],
    is_latest_revision: bool = False,
) -> None:
    """
    使用明確的箭頭 (➔) 連接「微調前」與「微調後」的條件、總費用與景點變化。
    """
    curr_resp = current_ver["response_dict"]
    prev_resp = previous_ver["response_dict"]
    curr_req = current_ver["request_dict"]
    prev_req = previous_ver["request_dict"]
    revision = curr_resp.get("revision") or {}

    header_badge = "🏆 最新微調結果對照" if is_latest_revision else "🔄 微調前後對照"
    with st.container(border=True):
        st.markdown(
            f"### {header_badge}：`{prev_resp.get('request_id')}` "
            f"<span class='arrow-badge'>➔</span> `{curr_resp.get('request_id')}`",
            unsafe_allow_html=True,
        )
        if revision.get("summary"):
            st.info(revision["summary"])

        cond_diffs = []
        if prev_req.get("budget_twd") != curr_req.get("budget_twd"):
            cond_diffs.append(f"預算：NT${prev_req.get('budget_twd'):,} ➔ NT${curr_req.get('budget_twd'):,}")
        if prev_req.get("days") != curr_req.get("days"):
            cond_diffs.append(f"天數：{prev_req.get('days')} 天 ➔ {curr_req.get('days')} 天")
        if prev_req.get("party_size") != curr_req.get("party_size"):
            cond_diffs.append(f"人數：{prev_req.get('party_size')} 人 ➔ {curr_req.get('party_size')} 人")
        if prev_req.get("pace") != curr_req.get("pace"):
            cond_diffs.append(f"節奏：{prev_req.get('pace')} ➔ {curr_req.get('pace')}")
        if prev_req.get("transport_mode") != curr_req.get("transport_mode"):
            cond_diffs.append(f"交通：{prev_req.get('transport_mode')} ➔ {curr_req.get('transport_mode')}")
        if prev_req.get("preferences") != curr_req.get("preferences"):
            cond_diffs.append(f"偏好：{', '.join(prev_req.get('preferences', []))} ➔ {', '.join(curr_req.get('preferences', []))}")

        if prev_req.get("start_date") != curr_req.get("start_date"):
            cond_diffs.append(f"出發日期：{prev_req.get('start_date')} ➔ {curr_req.get('start_date')}")
        if prev_req.get("weather_override") != curr_req.get("weather_override"):
            def describe_override(req):
                override = req.get("weather_override") or {}
                return f"{override.get('date')} {_weather_label({'status': override.get('mode'), 'condition': override.get('condition')})}" if override else "無情境模擬"
            cond_diffs.append(f"天氣情境：{describe_override(prev_req)} ➔ {describe_override(curr_req)}")
        if cond_diffs:
            st.markdown("**⚙️ 條件調整：** " + " ｜ ".join(cond_diffs))

        attr_lookup = _build_attraction_lookup(curr_resp, prev_resp)
        changes = revision.get("changes") or {}

        opt_ids = [o.get("option_id") for o in curr_resp.get("options", [])] or ["economy", "balanced"]
        opt_label_map = {"economy": "經濟型 (economy)", "balanced": "均衡型 (balanced)"}

        cols = st.columns(len(opt_ids))
        for col, opt_id in zip(cols, opt_ids):
            with col:
                st.markdown(f"#### {opt_label_map.get(opt_id, opt_id)}")

                chg: Dict[str, Any] = {}
                if isinstance(changes, dict) and isinstance(changes.get(opt_id), dict):
                    chg = changes[opt_id]
                elif isinstance(changes, list):
                    for item in changes:
                        if isinstance(item, dict) and item.get("option_id") == opt_id:
                            chg = item
                            break

                prev_opt = next((o for o in prev_resp.get("options", []) if o.get("option_id") == opt_id), {})
                curr_opt = next((o for o in curr_resp.get("options", []) if o.get("option_id") == opt_id), {})

                old_tot = chg.get("old_total_cost_twd") if chg.get("old_total_cost_twd") is not None else prev_opt.get("total_cost_twd")
                new_tot = chg.get("new_total_cost_twd") if chg.get("new_total_cost_twd") is not None else curr_opt.get("total_cost_twd")
                diff_tot = chg.get("cost_delta_twd")
                if diff_tot is None and isinstance(old_tot, (int, float)) and isinstance(new_tot, (int, float)):
                    diff_tot = new_tot - old_tot

                old_s = f"NT${old_tot:,}" if isinstance(old_tot, (int, float)) else "未知"
                new_s = f"NT${new_tot:,}" if isinstance(new_tot, (int, float)) else "未知"
                diff_s = f"（差額 {diff_tot:+,} TWD）" if isinstance(diff_tot, (int, float)) else ""

                st.markdown(
                    f"""
                    <div class="diff-arrow-box">
                        <div><b>💰 總花費變化：</b></div>
                        <div style="font-size: 1.05rem; margin-top: 4px;">
                            <span>{old_s}</span>
                            <span class="arrow-badge">➔</span>
                            <span><b>{new_s}</b> {diff_s}</span>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                added_ids = chg.get("added_attraction_ids") or chg.get("added_attractions") or []
                removed_ids = chg.get("removed_attraction_ids") or chg.get("removed_attractions") or []

                prev_names = _extract_option_attractions(prev_resp, opt_id)
                curr_names = _extract_option_attractions(curr_resp, opt_id)

                if added_ids or removed_ids:
                    removed_display = "、".join([attr_lookup.get(rid, rid) for rid in removed_ids]) or "無移除"
                    added_display = "、".join([attr_lookup.get(aid, aid) for aid in added_ids]) or "無新增"
                    st.markdown(f"**📍 景點替換：** :red[{removed_display}] **➔** :green[{added_display}]")
                else:
                    prev_route = " → ".join(prev_names) if prev_names else "無"
                    curr_route = " → ".join(curr_names) if curr_names else "無"
                    st.markdown(f"**📍 路線變化：**\n- 調整前：{prev_route}\n- **➔ 調整後：{curr_route}**")


def _parse_iso_timestamp(ts_str: Optional[str]) -> Optional[datetime]:
    """安全解析 ISO 8601 時間戳字串。"""
    if not ts_str or not isinstance(ts_str, str):
        return None
    try:
        return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
    except ValueError:
        return None


def _trace_counts(trace_events: List[Dict[str, Any]]) -> Dict[str, int]:
    counts = {"success": 0, "error": 0, "partial": 0, "started": 0, "unknown": 0, "tool_calls": 0, "delegations": 0}
    for event in trace_events:
        status = event.get("status")
        counts[status if status in ("success", "error", "partial", "started") else "unknown"] += 1
        # 每次實際嘗試只有一筆 started，不能把 success/error 再算一次。
        if status == "started" and event.get("tool"):
            if event.get("action") == "tool_call":
                counts["tool_calls"] += 1
            elif event.get("action") == "delegate":
                counts["delegations"] += 1
    return counts


def render_agent_trace_summary(trace_events: List[Dict[str, Any]]) -> None:
    """
    將 PlanningResponse.trace (list[TraceEvent]) 轉化為易讀的執行摘要與時間軸。
    """
    st.subheader("🤖 Agent 執行摘要 (Execution Trace)")

    if not trace_events:
        st.caption("ℹ️ 本次規劃未產生執行軌跡紀錄 (`trace` 為空)。")
        return

    total_steps = len(trace_events)
    counts = _trace_counts(trace_events)

    involved_agents = list(dict.fromkeys([e.get("agent") for e in trace_events if e.get("agent")]))
    used_tools = list(dict.fromkeys([e.get("tool") for e in trace_events if e.get("tool")]))

    parsed_times = [_parse_iso_timestamp(e.get("timestamp")) for e in trace_events]
    valid_times = [t for t in parsed_times if t is not None]
    duration_str = "未知"
    if len(valid_times) >= 2:
        elapsed_sec = (max(valid_times) - min(valid_times)).total_seconds()
        duration_str = f"{elapsed_sec:.2f} 秒"
    elif len(valid_times) == 1:
        duration_str = "< 0.1 秒"

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("執行事件數", f"{total_steps} 筆")
    m2.metric("參與節點數", f"{len(involved_agents)} 個")
    m3.metric("資料工具呼叫", f"{counts['tool_calls']} 次")
    m4.metric("執行軌跡耗時", duration_str)
    st.caption(f"成功 {counts['success']}｜失敗 {counts['error']}｜部分完成 {counts['partial']}｜開始 {counts['started']}｜未知 {counts['unknown']}｜代理委派 {counts['delegations']} 次（事件統計，非最終驗證結果）")

    if involved_agents or used_tools:
        st.caption(
            f"**參與節點**：`{' → '.join(involved_agents) if involved_agents else '無'}` ｜ "
            f"**使用工具**：`{', '.join(used_tools) if used_tools else '無'}`"
        )

    with st.container(border=True):
        for idx, ev in enumerate(trace_events, start=1):
            ev_status = str(ev.get("status", "unknown")).lower()
            status_icon, status_label = {
                "success": ("✅", "成功"),
                "error": ("❌", "失敗"),
                "started": ("▶️", "開始"),
                "partial": ("⚠️", "部分完成"),
            }.get(ev_status, ("⚪", "未知"))

            ts_dt = _parse_iso_timestamp(ev.get("timestamp"))
            time_display = ts_dt.strftime("%H:%M:%S") if ts_dt else str(ev.get("timestamp", ""))[:19]

            agent_name = ev.get("agent") or "System"
            action_name = ev.get("action") or "執行步驟"
            tool_name = ev.get("tool")
            message = ev.get("message") or ""

            tool_badge = f" ｜ 🔧 工具：`{tool_name}`" if tool_name else ""
            st.markdown(
                f"**`Step {idx}`** `{time_display}` {status_icon} **[{agent_name}]** `{action_name}`（{status_label}）{tool_badge}"
            )
            if message:
                st.caption(f" ↳ {message}（狀態：{status_label}）")
            if idx < total_steps:
                st.markdown("<hr style='margin: 6px 0; border-top: 1px dashed #E2E8F0;'>", unsafe_allow_html=True)


def _find_revision_base(versions: List[Dict[str, Any]], current_ver: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    revision = current_ver["response_dict"].get("revision") or {}
    parent_id = revision.get("previous_request_id")
    if not parent_id:
        return None
    for ver in versions:
        if ver["response_dict"].get("request_id") == parent_id:
            return ver
    snapshot = current_ver.get("revision_base") or {}
    if snapshot.get("response_dict", {}).get("request_id") == parent_id:
        return snapshot
    return None


def render_response_section(
    trip_group: Optional[Dict[str, Any]],
    current_rev_idx: Optional[int],
) -> None:
    """
    渲染規劃結果、微調前後箭頭對照、方案切換、Agent 執行摘要與驗證檢視器。
    """
    st.divider()

    if trip_group is None or current_rev_idx is None:
        st.markdown("👈 請在上方設定旅遊條件並點擊「**開啟新旅程規劃 (plan_trip)**」開始。")
        return

    versions = trip_group["versions"]
    current_ver = versions[current_rev_idx]
    resp = current_ver["response_dict"]

    if resp.get("data_mode") == "mock":
        st.info("🧪 目前顯示為測試模擬資料 (`data_mode: mock`)，景點與價格僅供介面測試。")

    status = resp.get("status", "error")
    if status == "error":
        st.error(f"❌ 規劃失敗 [{resp.get('error_code', 'ERROR')}]：{resp.get('message', '未知錯誤')}")
    elif status == "partial":
        st.warning(f"⚠️ 部分規劃完成 [{resp.get('error_code', 'PARTIAL')}]：{resp.get('message', '')}")

    if resp.get("revision"):
        previous_ver = _find_revision_base(versions, current_ver)
        if previous_ver is not None:
            render_revision_arrow_comparison(
                current_ver=current_ver,
                previous_ver=previous_ver,
                is_latest_revision=(current_rev_idx == len(versions) - 1),
            )
        else:
            st.warning("原始微調基準已不在紀錄中，無法可靠比較前後行程。")

    comparison = resp.get("comparison") or {}
    if comparison.get("summary"):
        diff_val = comparison.get("cost_difference_twd")
        diff_str = f"NT${diff_val:,}" if isinstance(diff_val, (int, float)) else "未知 (null)"
        st.caption(
            f"Request ID: `{resp.get('request_id')}` | Status: `{status}` | "
            f"雙方案差額 (均衡−經濟): {diff_str} | {comparison.get('summary')}"
        )

    options = resp.get("options", [])
    if options:
        def format_opt_label(i: int) -> str:
            opt = options[i]
            tot = opt.get("total_cost_twd")
            rem = opt.get("remaining_budget_twd")
            tot_s = f"NT${tot:,}" if isinstance(tot, (int, float)) else "未知 (null)"
            rem_s = f"NT${rem:,}" if isinstance(rem, (int, float)) else "未知 (null)"
            return f"{opt.get('label', opt.get('option_id'))}（總花費 {tot_s} / 餘額 {rem_s}）"

        selected_opt_idx = st.radio(
            "選擇檢視方案：",
            range(len(options)),
            format_func=format_opt_label,
            horizontal=True,
        )
        render_option_details(options[selected_opt_idx])

    # 易讀版 Agent Trace 執行摘要
    trace_events = resp.get("trace") or []
    render_agent_trace_summary(trace_events)

    # 驗證結果細節與原始 JSON 檢視器
    val_res = resp.get("validation") or {}
    with st.expander(f"🔍 驗證結果細節 (passed={val_res.get('passed')}) / 原始 PlanningResponse JSON"):
        if val_res.get("issues"):
            st.markdown("**Validation Issues:**")
            for iss in val_res["issues"]:
                st.write(f"- `[{iss.get('severity')}] {iss.get('code')}` ({iss.get('option_id')}): {iss.get('message')}")
        st.json(resp)