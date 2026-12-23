"""광진구 강좌 신청 달력을 Streamlit에서 표시한다."""

import json
import os
from base64 import b64encode
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

import streamlit as st

from dotenv import load_dotenv

from chat_store import ChatStoreError, delete_conversation, load_history, save_turn
from course_app.notifications import due_course_notifications, register_course_notification
from tools import parse_course_file

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "mockup"
CATEGORY_LABELS = {"건강/운동": "운동", "외국어": "어학"}
PROMPT: str = """"""


def build_page(records: list[dict[str, str]]) -> str:
    """강좌 레코드와 화면 자원을 담은 달력 HTML을 만든다."""
    courses = [
        {
            "id": int(row["번호"]),
            "name": row["강좌명"],
            "district": "광진구",
            "area": row["지역"],
            "category": CATEGORY_LABELS.get(row["분류"], row["분류"]),
            "fee": int(row["수강료"]),
            "hours": row["운영시간"],
            "enrol": row["접수기간"],
            "term": row["교육기간"],
            "room": row["강의실"],
        }
        for row in records
    ]
    # 강좌명에 HTML 태그가 들어 있어도 JSON 요소의 끝으로 해석되지 않게 한다.
    course_json = json.dumps(courses, ensure_ascii=False).replace("<", "\\u003c")
    page = (ASSETS / "index.html").read_text(encoding="utf-8")
    script = (ASSETS / "screen.js").read_text(encoding="utf-8")
    picture = b64encode((ASSETS / "clay.webp").read_bytes()).decode("ascii")
    page = page.replace('url("clay.webp")', f'url("data:image/webp;base64,{picture}")')
    page = page.replace('<script src="screen.js"></script>', f"<script>{script}</script>")
    return page.replace('id="course-data">[]', f'id="course-data">{course_json}', 1)


def handle_history_request(db_url: str, request: dict, records: list[dict[str, str]]) -> dict:
    """화면에서 받은 대화 또는 신청 알림 요청을 처리한다."""
    reply = {"id": request.get("id")}
    try:
        entry = request["entry"]
        if entry["operation"] == "register_notification":
            record = next(row for row in records if int(row["번호"]) == int(entry["course_id"]))
            course = {
                "id": record["번호"],
                "name": record["강좌명"],
                "enrol": record["접수기간"],
            }
            added = register_course_notification(db_url, course)
            reply["toast"] = (
                f"{course['name']} 신청 시작 알림을 등록했어요."
                if added else f"{course['name']} 신청 시작 알림이 이미 등록되어 있어요."
            )
            return reply
        if entry["operation"] == "check_notifications":
            reply["notifications"] = [
                {
                    "course_name": item["course_name"],
                    "starts_at": item["starts_at"].isoformat(),
                }
                for item in due_course_notifications(db_url)
            ]
            return reply
        # 화면의 대화 번호를 DB 삭제 권한으로 쓰지 않도록 서버가 별도 번호를 발급한다.
        conversations = st.session_state.setdefault("conversation_ids", {})
        if entry["operation"] == "restore":
            rows = load_history(db_url)
            for row in rows:
                conversations[row["conversationId"]] = row.pop("db_id")
            reply["turns"] = rows
            return reply
        local_id = str(UUID(entry["conversationId"]))
        if entry["operation"] == "delete":
            if conversations.get(local_id):
                delete_conversation(db_url, conversations[local_id])
            conversations[local_id] = None
        elif entry["operation"] == "save":
            if local_id not in conversations:
                conversations[local_id] = uuid5(NAMESPACE_URL, "sesac/course-chat/" + local_id)
            if conversations[local_id] is not None:
                save_turn(db_url, conversations[local_id], entry)
        else:
            raise ValueError("지원하지 않는 대화 기록 요청입니다.")
    except ChatStoreError as error:
        reply["error"] = str(error)
    except (KeyError, TypeError, ValueError, AttributeError):
        reply["error"] = "대화 기록 형식을 확인해 주세요."
    return reply


def main() -> None:
    """Streamlit 앱을 설정하고 강좌 달력을 표시한다."""
    st.set_page_config(page_title="동네배움 | 서울 강좌 상담", layout="wide")
    st.html("""
    <style>
    [data-testid="stHeader"] {display: none}
    [data-testid="stMainBlockContainer"] {padding: 0; max-width: 100%}
    [data-testid="stMainBlockContainer"] iframe {display: block; height: 100dvh !important;}
    </style>
    """)
    if (ROOT / ".env").is_file():
        load_dotenv(ROOT / ".env", override=False)
    db_url = os.getenv("SUPABASE_DB_URL")
    records = parse_course_file()
    page = build_page(records)
    if not db_url:
        st.iframe(page, alt="동네배움 서울 강좌 상담")
        return

    component = st.components.v2.component(
        "course_chat", js=(ASSETS / "chat_bridge.js").read_text(encoding="utf-8")
    )
    reply = st.session_state.get("history_reply", {})
    result = component(
        key="course_chat", data={"page": page.replace("<body>", "<body data-log-turns>", 1), "reply": reply},
        on_request_change=lambda: None,
    )
    if reply.get("id") and st.session_state.get("shown_notification_reply") != reply["id"]:
        if reply.get("toast"):
            st.toast(reply["toast"], icon="🔔", duration="long")
        for item in reply.get("notifications", []):
            st.toast(
                f"{item['course_name']} 신청이 시작됐어요.",
                icon="🔔",
                duration="long",
            )
        if reply.get("toast") or reply.get("notifications"):
            st.session_state.shown_notification_reply = reply["id"]
    if result.request and result.request.get("id") != reply.get("id"):
        st.session_state.history_reply = handle_history_request(db_url, result.request, records)
        st.rerun()


if __name__ == "__main__":
    main()
