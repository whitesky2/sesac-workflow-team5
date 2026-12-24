"""광진구 강좌 신청 달력을 Streamlit에서 표시한다."""

import json
import os
from base64 import b64encode
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

import streamlit as st


from chat_store import ChatStoreError, delete_conversation, load_history, save_turn
from course_app.notifications import (
    cancel_course_notification, due_course_notifications, register_course_notification,
    registered_course_notifications,
)
from nodes import guide_enrollment, load_service_settings
from tools import DEFAULT_SOURCE, get_today_kst, parse_course_file, search_course_documents

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "mockup"
CATEGORY_LABELS = {"건강/운동": "운동", "외국어": "어학"}

def run_chat(query: str, context: dict, records: list[dict[str, str]]) -> dict:
    """그래프를 실행하고 화면에 표시할 근거와 실행 경로를 반환한다."""
    from graph import graph

    available = {int(row["번호"]) for row in records}
    previous = context.get("last_course_ids", [])
    if not isinstance(previous, list):
        previous = []
    previous = list(dict.fromkeys(n for n in previous if type(n) is int and n in available))[:20]
    selected = context.get("selected_course_id")
    if type(selected) is not int or selected not in previous:
        selected = None
    raw_recent = context.get("recent_conversations", [])
    recent = []
    if isinstance(raw_recent, list):
        for conversation in raw_recent[:3]:
            if not isinstance(conversation, dict):
                continue
            messages = conversation.get("messages", [])
            course_ids = conversation.get("course_ids", [])
            if not isinstance(messages, list) or not isinstance(course_ids, list):
                continue
            safe_messages = []
            for message in messages[:60]:
                if (isinstance(message, dict) and message.get("role") in ("user", "assistant")
                        and isinstance(message.get("text"), str)):
                    safe_messages.append({"role": message["role"], "text": message["text"][:2000]})
            safe_ids = list(dict.fromkeys(
                n for n in course_ids if type(n) is int and n in available
            ))[:30]
            recent.append({"messages": safe_messages, "course_ids": safe_ids})
    pending = context.get("notification_pending") is True
    candidate_ids = context.get("notification_candidate_ids", [])
    if not isinstance(candidate_ids, list):
        candidate_ids = []
    candidate_ids = list(dict.fromkeys(
        n for n in candidate_ids if type(n) is int and n in available
    ))[:30]
    result = {
        "gender": "선택 안 함", "age_group": "선택 안 함",
        "city": "서울특별시", "district": "광진구", "question": query,
        "last_course_ids": previous, "selected_course_id": selected,
        "recent_conversations": recent,
        "notification_pending": pending,
        "notification_candidate_ids": candidate_ids,
    }
    visited = []
    for update in graph.stream(result.copy(), stream_mode="updates"):
        for node, changes in update.items():
            visited.append(node)
            result.update(changes)
    recommendations = result.get("recommendations", [])
    if "조건 비교·추천" in visited:
        ids = [int(item["course"]["번호"]) for item in recommendations]
        answer = result.get("recommendation_message", "")
    elif any(node in visited for node in ("강좌 결과 표시", "모집·신청 안내", "강좌 선택 요청", "이전 대화 확인")):
        ids = [int(course["번호"]) for course in result.get("courses", [])]
        answer = result.get("answer", "")
    else:
        ids = []
        answer = result.get("answer", "")
    if result.get("intent") == "강좌 문의":
        next_context = {"last_course_ids": ids, "selected_course_id": None}
    else:
        next_context = {"last_course_ids": previous, "selected_course_id": selected}
    next_context.update({
        "notification_pending": result.get("notification_pending", False),
        "notification_candidate_ids": result.get("notification_candidate_ids", []),
    })
    links = []
    for guide in result.get("enrollment_guides", []):
        details = [f"{guide['course_name']} {guide['source']}"]
        details.extend(f"{label} · {value}" for label, value in guide["details"].items())
        if guide.get("notice_source"):
            details.append("공식 모집 정보 출처 · " + guide["notice_source"])
        if guide["missing_fields"]:
            details.append(", ".join(guide["missing_fields"]) + " 정보는 자료에서 찾지 못했어요.")
        answer = (answer + "\n\n" + "\n".join(details)).strip()
        for label, field in (("신청 페이지", "application_url"), ("공식 모집 공고", "notice_url"),
                             ("광진구 프로그램 신청 목록", "programs_url")):
            if guide.get(field):
                links.append({"label": f"{guide['course_name']} {label}", "url": guide[field]})
    return {
        "answer": answer, "course_ids": ids, "visited_nodes": visited, "links": links,
        "called_tools": result.get("called_tools", []),
        "recommendations": [
            {"course_id": int(item["course"]["번호"]), "reason": item["reason"], "source": item["source"]}
            for item in recommendations
        ] if "조건 비교·추천" in visited else [],
        "context": next_context,
    }


def build_page(records: list[dict[str, str]], today: str) -> str:
    """강좌 레코드와 화면 자원을 담은 달력 HTML을 만든다."""
    guides = guide_enrollment({"recommendations": [
        {"course": row, "source": f"[문단 {number}]", "reason": ""}
        for number, row in enumerate(records, start=1)
    ]})["enrollment_guides"]
    courses = [
        {
            "id": int(row["번호"]),
            "paragraph": paragraph,
            "name": row["강좌명"],
            "district": "광진구",
            "area": row["지역"],
            "category": CATEGORY_LABELS.get(row["분류"], row["분류"]),
            "fee": int(row["수강료"]),
            "hours": row["운영시간"],
            "enrol": row["접수기간"],
            "term": row["교육기간"],
            "room": row["강의실"],
            "application_url": guide.get("application_url") or guide.get("notice_url") or guide.get("programs_url"),
            "application_label": "신청하기" if guide.get("application_url") else (
                "신청 안내" if guide.get("notice_url") else "신청처 확인"
            ),
        }
        for paragraph, (row, guide) in enumerate(zip(records, guides), start=1)
    ]
    # 강좌명에 HTML 태그가 들어 있어도 JSON 요소의 끝으로 해석되지 않게 한다.
    course_json = json.dumps(courses, ensure_ascii=False).replace("<", "\\u003c")
    page = (ASSETS / "index.html").read_text(encoding="utf-8")
    script = (ASSETS / "screen.js").read_text(encoding="utf-8")
    picture = b64encode((ASSETS / "clay.webp").read_bytes()).decode("ascii")
    page = page.replace('url("clay.webp")', f'url("data:image/webp;base64,{picture}")')
    page = page.replace('<script src="screen.js"></script>', f"<script>{script}</script>")
    page = page.replace('id="today-data">null', f'id="today-data">{json.dumps(today)}', 1)
    return page.replace('id="course-data">[]', f'id="course-data">{course_json}', 1)


def chat_error_message(error: Exception) -> str:
    """접속 정보 없이 상담 실패 원인을 화면에 안내한다."""
    if isinstance(error, ValueError):
        for key in ("TIMELY_APIKEY", "UPSTAGE_API_KEY"):
            if str(error) == f"{key} 환경 변수 또는 Streamlit Secrets 설정이 필요합니다.":
                return f"{key} 설정이 필요해요. 로컬 환경 변수 또는 Streamlit Secrets를 확인해 주세요."
    status = getattr(error, "status_code", None) or getattr(
        getattr(error, "response", None), "status_code", None
    )
    if status in (401, 403):
        if type(error).__name__.startswith("TypeSafe") or "typesafe" in type(error).__module__.lower():
            return "질문 분류 서비스 인증에 실패했어요. TIMELY_APIKEY에 유효한 TypeSafe API 키가 설정됐는지 확인해 주세요."
        return "모델 서비스 인증에 실패했어요. UPSTAGE_API_KEY 설정을 확인해 주세요."
    return "상담을 실행하지 못했어요. 모델 설정과 서비스 연결을 확인해 주세요."


def handle_screen_request(db_url: str | None, request: dict, records: list[dict[str, str]]) -> dict:
    """화면의 강좌 검색, 대화 기록, 신청 알림 요청을 처리한다."""
    reply = {"id": request.get("id")}
    try:
        entry = request["entry"]
        if entry["operation"] == "chat":
            query = entry["query"].strip()
            if not query or len(query) > 1000:
                reply["error"] = "질문을 1~1000자로 입력해 주세요."
                return reply
            context = entry.get("context") or {}
            if not isinstance(context, dict):
                context = {}
            try:
                reply.update(run_chat(query, context, records))
            except Exception as error:
                # 모델과 DB 오류에 들어 있을 수 있는 접속 정보는 화면에 보내지 않는다.
                reply["error"] = chat_error_message(error)
            return reply
        if entry["operation"] == "search_courses":
            query = entry["query"].strip()
            if not query or len(query) > 300:
                reply["error"] = "검색어를 1~300자로 입력해 주세요."
                return reply
            def local_search() -> list[int]:
                words = query.casefold().split()
                return [
                    int(row["번호"]) for row in records
                    if all(word in (row["강좌명"] + " " + row["지역"] + " " + row["분류"]).casefold()
                           for word in words)
                ]

            if not db_url:
                reply["course_ids"] = local_search()
                reply["search_notice"] = "DB 연결이 없어 파일의 강좌명·지역·분류에서 검색했어요."
                reply["search_tools"] = ["강좌 파일 읽기"]
                return reply
            try:
                documents = search_course_documents(query, limit=10)
            except Exception:
                # 외부 서비스 오류에는 접속 정보가 들어갈 수 있어 화면에 그대로 보내지 않는다.
                reply["course_ids"] = local_search()
                reply["search_notice"] = "유사 검색에 연결하지 못해 파일에서 검색했어요."
                reply["search_tools"] = ["강좌 유사도 검색", "강좌 파일 읽기"]
                return reply
            available = {row["번호"] for row in records}
            numbers = []
            for document in documents:
                metadata = document.metadata
                number = str(metadata.get("course_number", ""))
                if metadata.get("source") == DEFAULT_SOURCE.name and number in available and number not in numbers:
                    numbers.append(number)
            reply["course_ids"] = [int(number) for number in numbers]
            reply["search_tools"] = ["강좌 유사도 검색"]
            return reply
        if not db_url:
            reply["error"] = "대화 기록과 신청 알림에 필요한 DB가 연결되지 않았어요."
            return reply
        if entry["operation"] == "notification_status":
            courses = [{"id": row["번호"], "enrol": row["접수기간"]} for row in records]
            reply["registered_ids"] = registered_course_notifications(db_url, courses)
            return reply
        if entry["operation"] in ("register_notification", "cancel_notification"):
            record = next((row for row in records if int(row["번호"]) == int(entry["course_id"])), None)
            if record is None:
                reply["error"] = "해당 강좌를 자료에서 찾지 못했어요."
                return reply
            course = {
                "id": record["번호"],
                "name": record["강좌명"],
                "enrol": record["접수기간"],
            }
            if entry["operation"] == "cancel_notification":
                cancelled = cancel_course_notification(db_url, course)
                reply["toast"] = (
                    f"{course['name']} 신청 알림을 취소했어요."
                    if cancelled else f"{course['name']} 신청 알림은 이미 취소됐어요."
                )
                return reply
            if record["접수기간"].split("~")[-1] < get_today_kst.invoke({}):
                reply["error"] = "접수 기간이 끝난 강좌는 신청 알림을 등록할 수 없어요."
                return reply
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
            keys = {str(UUID(key)) for key in entry.get("keys", [])}
            rows = [row for row in load_history(db_url) if row["conversationId"] in keys] if keys else []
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
    st.set_page_config(page_title="동네한수", layout="wide")
    st.html("""
    <style>
    [data-testid="stHeader"] {display: none}
    [data-testid="stMainBlockContainer"] {padding: 0; max-width: 100%}
    [data-testid="stMainBlockContainer"] iframe {display: block; height: 100dvh !important;}
    </style>
    """)
    load_service_settings()
    db_url = os.getenv("SUPABASE_DB_URL")
    records = parse_course_file()
    page = build_page(records, get_today_kst.invoke({}))

    component = st.components.v2.component(
        "course_chat", js=(ASSETS / "chat_bridge.js").read_text(encoding="utf-8")
    )
    reply = st.session_state.get("history_reply", {})
    result = component(
        key="course_chat", data={
            "page": page.replace("<body>", "<body data-log-turns>", 1) if db_url else page,
            "reply": reply,
            "historyEnabled": bool(db_url),
        },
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
        st.session_state.history_reply = handle_screen_request(db_url, result.request, records)
        st.rerun()


if __name__ == "__main__":
    main()
