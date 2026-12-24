import re

from langgraph.graph import END, START, StateGraph

from nodes import (
    check_evidence,
    cancel_notification_selection,
    classify_question,
    compare_and_recommend,
    course_notification,
    extract_conditions,
    guide_enrollment,
    inspect_recent_conversations,
    no_matching_evidence,
    notification_in_chat,
    outside_scope,
    recruitment_guide,
    request_course_selection,
    resolve_notification_selection,
    search_courses,
    show_course_results,
)
from state import ChatState


# 1. 그래프가 공유할 State를 지정한다.
builder = StateGraph(ChatState)

# 2. 함수에 노드 이름을 붙여 등록한다.
builder.add_node("질문 분류", classify_question)
builder.add_node("조건 추출", extract_conditions)
builder.add_node("강좌 검색", search_courses)
builder.add_node("근거 확인", check_evidence)
builder.add_node("조건 비교·추천", compare_and_recommend)
builder.add_node("근거 없음 안내", no_matching_evidence)
builder.add_node("문서 밖 질문 안내", outside_scope)
builder.add_node("강좌 결과 표시", show_course_results)
builder.add_node("모집·신청 안내", recruitment_guide)
builder.add_node("추천 강좌 모집 안내", guide_enrollment)
builder.add_node("강좌 선택 요청", request_course_selection)
builder.add_node("채팅 알림 안내", notification_in_chat)
builder.add_node("이전 대화 확인", inspect_recent_conversations)
builder.add_node("알림 대상 선택", resolve_notification_selection)
builder.add_node("알림 선택 취소", cancel_notification_selection)
builder.add_node("course_notification", course_notification)

# 3. 분류 결과에 따라 다음 노드를 선택한다.
builder.add_edge(START, "질문 분류")
intent_routes = {
    "강좌 문의": "조건 추출",
    "알림 등록": "이전 대화 확인",
    "알림 선택": "알림 대상 선택",
    "알림 취소": "알림 선택 취소",
    "문서밖 질문 검색": "문서 밖 질문 안내",
}
builder.add_conditional_edges(
    "질문 분류",
    lambda state: state["intent"],
    intent_routes,
)
builder.add_conditional_edges(
    "이전 대화 확인",
    lambda state: "등록" if state.get("selected_course") else "선택 요청",
    {"등록": "course_notification", "선택 요청": "강좌 선택 요청"},
)
builder.add_conditional_edges(
    "알림 대상 선택",
    lambda state: "등록" if state.get("selected_course") else "대기",
    {"등록": "course_notification", "대기": "강좌 선택 요청"},
)
builder.add_edge("조건 추출", "강좌 검색")
search_routes = {
    "검색 완료": "근거 확인",
    "선택 필요": "강좌 선택 요청",
}
builder.add_conditional_edges("강좌 검색", lambda state: state["search_status"], search_routes)

evidence_routes = {"비교·추천": "조건 비교·추천", "모집 안내": "모집·신청 안내",
                   "검색 안내": "강좌 결과 표시", "근거 없음": "근거 없음 안내"}


def route_after_evidence(state: ChatState) -> str:
    """근거가 확인되면 질문 목적에 맞는 결과 안내로 보낸다."""
    if not state["has_evidence"]:
        return "근거 없음"
    question = state["question"]
    conditions = state.get("conditions", {})
    if any(conditions.get(key) for key in ("days", "time", "budget")) or re.search(r"추천|비교|저렴|싼|평일|주말|이하|미만|이상|초과", question):
        return "비교·추천"
    if re.search(r"모집|접수|신청|마감", question):
        return "모집 안내"
    return "검색 안내"


builder.add_conditional_edges(
    "근거 확인",
    route_after_evidence,
    evidence_routes,
)
recommendation_routes = {"추천 강좌 있음": "추천 강좌 모집 안내", "추천 강좌 없음": END}
builder.add_conditional_edges(
    "조건 비교·추천",
    lambda state: "추천 강좌 있음" if state.get("recommendations") else "추천 강좌 없음",
    recommendation_routes,
)
builder.add_edge("추천 강좌 모집 안내", END)
builder.add_edge("근거 없음 안내", END)
builder.add_edge("문서 밖 질문 안내", END)
builder.add_edge("강좌 결과 표시", END)
builder.add_edge("모집·신청 안내", END)
builder.add_edge("강좌 선택 요청", END)
builder.add_edge("채팅 알림 안내", END)
builder.add_edge("course_notification", END)
builder.add_edge("알림 선택 취소", END)

# 4. 연결을 검사하고 실행 가능한 그래프로 만든다.
graph = builder.compile()
