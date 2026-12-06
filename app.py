import sys
import uuid
from copy import deepcopy
from pathlib import Path
from typing import Dict, Any
import streamlit as st

# 確保專案根目錄在 sys.path 中，以便正確匯入 core 與 UI
ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.contracts import TripRequest, PlanningResponse
from core.facade import plan_trip, revise_trip
from UI.UI import (
    render_sidebar,
    render_request_form,
    render_response_section,
)


def init_session_state() -> None:
    """
    初始化雙層歷史紀錄結構：
    history: 最多 3 個主旅程群組 (plan_trip)
      每個群組內 versions: [初始規劃] + 最多 3 次微調規劃 (revise_trip)
    """
    if "history" not in st.session_state:
        st.session_state.history = []
    if "current_trip_idx" not in st.session_state:
        st.session_state.current_trip_idx = None
    if "current_rev_idx" not in st.session_state:
        st.session_state.current_rev_idx = None


def _build_short_note(raw_req: Dict[str, Any]) -> str:
    """為側邊欄微調按鈕產生簡短摘要標籤。"""
    prefs = raw_req.get("preferences") or []
    pref_str = "、".join(prefs[:2]) if prefs else "一般"
    return f"NT${raw_req.get('budget_twd'):,}・{pref_str}"


def execute_new_trip_workflow(raw_request_dict: Dict[str, Any]) -> None:
    """執行 plan_trip()，建立一筆新的主旅程群組（最多保留近 3 筆主旅程）。"""
    trip_req_obj = TripRequest.model_validate(raw_request_dict)

    with st.spinner("正在開啟新旅程規劃 (plan_trip)..."):
        resp_obj: PlanningResponse = plan_trip(trip_req_obj)

    resp_dict = resp_obj.model_dump(mode="json")
    prefs = raw_request_dict.get("preferences") or []
    short_prefs = "、".join(prefs[:2]) if prefs else "無特定偏好"
    base_label = f"{raw_request_dict['days']}天{raw_request_dict['party_size']}人 | {short_prefs}"

    new_group = {
        "group_id": uuid.uuid4().hex[:6],
        "base_label": base_label,
        "versions": [
            {
                "short_note": "初始規劃",
                "request_dict": trip_req_obj.model_dump(mode="json"),
                "response_obj": resp_obj,
                "response_dict": resp_dict,
            }
        ],
    }

    st.session_state.history.append(new_group)
    if len(st.session_state.history) > 3:
        st.session_state.history.pop(0)

    st.session_state.current_trip_idx = len(st.session_state.history) - 1
    st.session_state.current_rev_idx = 0


def execute_revise_trip_workflow(
    raw_request_dict: Dict[str, Any],
    trip_idx: int,
    base_ver_idx: int,
) -> None:
    """
    基於當前成功 (`status == 'ok'`) 的版本執行 revise_trip()，
    並將結果存入同一個主旅程群組內（最多保留原始版 + 近 3 次微調）。
    """
    trip_req_obj = TripRequest.model_validate(raw_request_dict)
    trip_group = st.session_state.history[trip_idx]
    base_ver = trip_group["versions"][base_ver_idx]
    prev_resp_obj: PlanningResponse = base_ver["response_obj"]

    with st.spinner("正在微調當前旅程 (revise_trip)..."):
        resp_obj: PlanningResponse = revise_trip(
            prev_resp_obj, trip_req_obj,
            previous_request=TripRequest.model_validate(base_ver["request_dict"]),
        )

    resp_dict = resp_obj.model_dump(mode="json")

    new_ver = {
        "short_note": _build_short_note(raw_request_dict),
        # 只存直接基準，不遞迴保存歷史；被淘汰後仍可正確比較。
        "revision_base": deepcopy({
            "request_dict": base_ver["request_dict"],
            "response_dict": base_ver["response_dict"],
        }),
        "request_dict": trip_req_obj.model_dump(mode="json"),
        "response_obj": resp_obj,
        "response_dict": resp_dict,
    }

    trip_group["versions"].append(new_ver)

    # 保留 index 0（初始規劃）以及最近 3 次微調（總長度不超過 4）
    if len(trip_group["versions"]) > 4:
        trip_group["versions"].pop(1)

    st.session_state.current_rev_idx = len(trip_group["versions"]) - 1


def main() -> None:
    st.set_page_config(page_title="AgentG10 智慧旅遊規劃師", page_icon="✈️", layout="wide")
    init_session_state()

    # 1. 側邊欄感應式展開歷史紀錄與版本跳轉
    new_trip_idx, new_rev_idx = render_sidebar(
        history=st.session_state.history,
        current_trip_idx=st.session_state.current_trip_idx,
        current_rev_idx=st.session_state.current_rev_idx,
    )
    if (new_trip_idx != st.session_state.current_trip_idx) or (new_rev_idx != st.session_state.current_rev_idx):
        st.session_state.current_trip_idx = new_trip_idx
        st.session_state.current_rev_idx = new_rev_idx
        st.rerun()

    # 2. 取得當前檢視的旅程群組與版本，判斷是否允許微調 (僅 status == 'ok' 可微調)
    has_active = (
        st.session_state.current_trip_idx is not None
        and st.session_state.current_rev_idx is not None
        and len(st.session_state.history) > 0
    )
    current_group = st.session_state.history[st.session_state.current_trip_idx] if has_active else None
    current_ver = current_group["versions"][st.session_state.current_rev_idx] if current_group else None
    can_revise = bool(current_ver and current_ver["response_dict"].get("status") == "ok")

    # 3. 渲染輸入表單
    raw_request_dict, submit_new, submit_revise = render_request_form(
        can_revise=can_revise,
        current_trip_label=current_group["base_label"] if current_group else None,
    )

    # 4. 處理表單送出
    if submit_new or submit_revise:
        try:
            if submit_revise and can_revise and current_group is not None:
                execute_revise_trip_workflow(
                    raw_request_dict=raw_request_dict,
                    trip_idx=st.session_state.current_trip_idx,
                    base_ver_idx=st.session_state.current_rev_idx,
                )
            else:
                execute_new_trip_workflow(raw_request_dict=raw_request_dict)
            st.rerun()
        except Exception as e:
            st.error(f"請求格式驗證或執行失敗：{e}")

    # 5. 渲染結果展示區
    render_response_section(
        trip_group=current_group,
        current_rev_idx=st.session_state.current_rev_idx,
    )


if __name__ == "__main__":
    main()