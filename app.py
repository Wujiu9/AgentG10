import sys
from pathlib import Path
import streamlit as st

# Ensure root path is available for imports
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


def main() -> None:
    st.set_page_config(page_title="AgentG10 智慧旅遊規劃師", page_icon="✈️", layout="wide")

    if "history" not in st.session_state:
        st.session_state.history = []
    if "current_index" not in st.session_state:
        st.session_state.current_index = None

    # 1. Render Sidebar & handle history navigation
    new_index = render_sidebar(
        history=st.session_state.history,
        current_index=st.session_state.current_index,
    )
    if new_index != st.session_state.current_index:
        st.session_state.current_index = new_index
        st.rerun()

    # 2. Render Input Form
    has_previous = st.session_state.current_index is not None and len(st.session_state.history) > 0
    raw_request_dict, submit_new, submit_revise = render_request_form(
        has_previous=has_previous,
    )

    # 3. Process Form Submission
    if submit_new or submit_revise:
        try:
            trip_req_obj = TripRequest.model_validate(raw_request_dict)

            with st.spinner("正在呼叫核心規劃引擎..."):
                if submit_revise and has_previous:
                    prev_resp_obj: PlanningResponse = st.session_state.history[st.session_state.current_index]["response_obj"]
                    resp_obj: PlanningResponse = revise_trip(prev_resp_obj, trip_req_obj)
                else:
                    resp_obj: PlanningResponse = plan_trip(trip_req_obj)

            resp_dict = resp_obj.model_dump(mode="json")
            prefs = raw_request_dict["preferences"]
            short_prefs = "、".join(prefs[:2]) if prefs else "無特定偏好"
            record_label = f"{raw_request_dict['days']}天{raw_request_dict['party_size']}人 | {short_prefs}"

            st.session_state.history.append({
                "label": record_label,
                "request_dict": trip_req_obj.model_dump(mode="json"),
                "response_obj": resp_obj,
                "response_dict": resp_dict,
            })
            if len(st.session_state.history) > 3:
                st.session_state.history.pop(0)

            st.session_state.current_index = len(st.session_state.history) - 1
            st.rerun()

        except Exception as e:
            st.error(f"請求格式驗證或執行失敗：{e}")

    # 4. Render Response Display
    current_entry = (
        st.session_state.history[st.session_state.current_index]
        if (st.session_state.current_index is not None and len(st.session_state.history) > 0)
        else None
    )
    render_response_section(current_entry=current_entry, live_request_draft=raw_request_dict)


if __name__ == "__main__":
    main()