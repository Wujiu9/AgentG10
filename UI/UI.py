from datetime import date, timedelta
from typing import Dict, Any, List, Optional, Tuple
import streamlit as st


def render_sidebar(
    history: List[Dict[str, Any]],
    current_index: Optional[int],
) -> Optional[int]:
    """
    Renders the last 3 search history jump buttons in the sidebar.
    Returns: updated_current_index
    """
    updated_index = current_index

    with st.sidebar:
        st.header("🕒 近三次搜尋紀錄")
        if not history:
            st.info("目前尚無搜尋紀錄，請在右側設定條件並送出規劃。")
        else:
            st.caption("點擊下方按鈕切換檢視該次規劃結果：")
            for idx in range(len(history) - 1, -1, -1):
                rec = history[idx]
                is_selected = idx == current_index
                resp_d = rec["response_dict"]
                req_id = resp_d.get("request_id", f"req-{idx}")
                status_val = resp_d.get("status", "error")
                status_badge = "✅" if status_val == "ok" else ("⚠️" if status_val == "partial" else "❌")

                btn_text = f"{'👉 ' if is_selected else ''}{status_badge} [{req_id}] {rec['label']}"
                if st.button(
                    btn_text,
                    key=f"nav_{req_id}_{idx}",
                    use_container_width=True,
                    type="primary" if is_selected else "secondary",
                ):
                    updated_index = idx

    return updated_index


def render_request_form(
    has_previous: bool,
) -> Tuple[Dict[str, Any], bool, bool]:
    """
    Renders the TripRequest input form and action buttons.
    Returns: (raw_request_dict, submit_new, submit_revise)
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
                    "public_transit_walking": "大眾運輸 + 步行 (public_transit_walking)",
                    "mrt": "捷運為主 (mrt)",
                    "bus": "公車為主 (bus)",
                    "walking": "純步行 (walking)",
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
            enable_rain_sim = st.checkbox("啟用情境模擬：指定日期下雨 (weather_override)")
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

        btn_col1, btn_col2, _ = st.columns([1.2, 1.5, 3])
        with btn_col1:
            submit_new = st.button(
                "🚀 生成新規劃 (plan_trip)",
                type="primary",
                use_container_width=True,
            )
        with btn_col2:
            submit_revise = st.button(
                "🔄 基於當前結果微調 (revise_trip)",
                disabled=not has_previous,
                use_container_width=True,
            )

    return raw_request_dict, submit_new, submit_revise


def build_flowchart_dot(option: Dict[str, Any]) -> str:
    """Builds Graphviz DOT syntax from a serialized PlanOption dictionary."""
    label = option.get("label", option.get("option_id", ""))
    total_cost = option.get("total_cost_twd")
    cost_str = f"NT${total_cost:,}" if total_cost is not None else "總額未知 (null)"

    nodes = [f'Start [label="出發：臺北市\\n({label} | {cost_str})", fillcolor="#DEF2F1"];']
    edges = []
    prev_node = "Start"

    for day_plan in option.get("days", []):
        day_date = day_plan.get("date", "")
        weather = day_plan.get("weather") or {}
        w_status = weather.get("status", "unavailable")
        w_prob = weather.get("precipitation_probability")
        w_str = f"降雨機率 {w_prob}%" if (w_status == "forecast" and w_prob is not None) else w_status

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


def render_option_details(selected_opt: Dict[str, Any]) -> None:
    """Renders the flowchart, daily text itinerary, and cost breakdown for a selected PlanOption."""
    if selected_opt.get("strategy_summary"):
        st.markdown(f"**策略摘要**：{selected_opt['strategy_summary']}")

    for w in selected_opt.get("warnings", []):
        st.warning(f"⚠️ {w}")

    # 1. Flowchart
    st.subheader(f"🗺️ 行程動線流程圖（{selected_opt.get('label', '')}）")
    st.graphviz_chart(build_flowchart_dot(selected_opt), use_container_width=True)

    # 2. Text Itinerary & Cost Breakdown
    st.subheader("📝 每日行程與費用拆解")
    col_itinerary, col_budget = st.columns([2, 1])

    with col_itinerary:
        with st.container(border=True):
            for day_plan in selected_opt.get("days", []):
                w_info = day_plan.get("weather") or {}
                w_badge = f"天氣：{w_info.get('status', 'unavailable')}"
                if w_info.get("status") == "forecast" and w_info.get("precipitation_probability") is not None:
                    w_badge += f"（降雨機率 {w_info['precipitation_probability']}%）"

                st.markdown(f"#### 📅 {day_plan.get('date')} ｜ {w_badge}")
                for stop in day_plan.get("stops", []):
                    attr = stop.get("attraction") or {}
                    attr_name = attr.get("name", stop.get("attraction_id"))
                    district = attr.get("district", "")
                    t_range = f"{str(stop.get('start_time', ''))[:5]}–{str(stop.get('end_time', ''))[:5]}"
                    st.markdown(
                        f"- **`{t_range}` {attr_name}**（{district}・{stop.get('duration_minutes', 0)} 分鐘）：{stop.get('activity', '')}"
                    )

    with col_budget:
        with st.container(border=True):
            st.markdown("#### 💰 分類費用 (TWD)")
            cb = selected_opt.get("cost_breakdown", {})
            cat_names = {
                "admission": "門票 (admission)",
                "transport": "交通 (transport)",
                "food": "餐飲 (food)",
                "lodging": "住宿 (lodging)",
                "other": "其他 (other)",
            }
            for cat_key, cat_label in cat_names.items():
                val = cb.get(cat_key)
                val_str = f"NT$ {val:,}" if val is not None else "未知 (null)"
                st.write(f"- {cat_label}：{val_str}")

            st.divider()
            tot_val = selected_opt.get("total_cost_twd")
            rem_val = selected_opt.get("remaining_budget_twd")
            st.markdown(f"**總計花費：{f'NT$ {tot_val:,}' if tot_val is not None else '未知 (null)'}**")
            st.markdown(f"**剩餘預算：{f'NT$ {rem_val:,}' if rem_val is not None else '未知 (null)'}**")

            with st.expander("查看逐項費用明細 (cost_items)"):
                for item in selected_opt.get("cost_items", []):
                    sub = item.get("subtotal_twd")
                    sub_s = f"NT${sub:,}" if sub is not None else "null"
                    st.caption(f"• [{item.get('id')}] {item.get('label')} × {item.get('quantity')} = {sub_s}")


def render_response_section(
    current_entry: Optional[Dict[str, Any]],
    live_request_draft: Dict[str, Any],
) -> None:
    """Renders the debug request line, status banners, option selector, and validation/trace JSON."""
    st.divider()

    if current_entry is None:
        st.code(f"DEBUG | Live Form TripRequest Draft: {live_request_draft}", language="json")
        st.markdown("👈 請在上方設定旅遊條件並點擊「**生成新規劃 (plan_trip)**」開始。")
        return

    req_d = current_entry["request_dict"]
    resp = current_entry["response_dict"]

    # Debug line for current request
    st.code(f"DEBUG | TripRequest: {req_d}", language="json")

    if resp.get("data_mode") == "mock":
        st.info("🧪 目前顯示為測試模擬資料 (`data_mode: mock`)，景點與價格僅供介面測試。")

    status = resp.get("status", "error")
    if status == "error":
        st.error(f"❌ 規劃失敗 [{resp.get('error_code', 'ERROR')}]：{resp.get('message', '未知錯誤')}")
    elif status == "partial":
        st.warning(f"⚠️ 部分規劃完成 [{resp.get('error_code', 'PARTIAL')}]：{resp.get('message', '')}")

    revision = resp.get("revision")
    if revision:
        with st.container(border=True):
            st.markdown(f"**🔄 修訂紀錄（源自 `{revision.get('previous_request_id')}`）**：{revision.get('summary', '')}")
            changes = revision.get("changes")
            if changes:
                st.json(changes, expanded=False)

    comparison = resp.get("comparison") or {}
    if comparison.get("summary"):
        diff_val = comparison.get("cost_difference_twd")
        diff_str = f"NT${diff_val:,}" if diff_val is not None else "未知 (null)"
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
            tot_s = f"NT${tot:,}" if tot is not None else "未知 (null)"
            rem_s = f"NT${rem:,}" if rem is not None else "未知 (null)"
            return f"{opt.get('label', opt.get('option_id'))}（總花費 {tot_s} / 餘額 {rem_s}）"

        selected_opt_idx = st.radio(
            "選擇檢視方案：",
            range(len(options)),
            format_func=format_opt_label,
            horizontal=True,
        )
        render_option_details(options[selected_opt_idx])

    val_res = resp.get("validation") or {}
    with st.expander(f"🔍 驗證結果 (passed={val_res.get('passed')}) / 執行軌跡 (trace) / 原始 JSON"):
        if val_res.get("issues"):
            st.markdown("**Validation Issues:**")
            for iss in val_res["issues"]:
                st.write(f"- `[{iss.get('severity')}] {iss.get('code')}` ({iss.get('option_id')}): {iss.get('message')}")
        st.json(resp)