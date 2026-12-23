from langgraph.graph import END, START, StateGraph

from nodes import (
    check_evidence,
    classify_question,
    compare_and_recommend,
    course_notification,
    extract_conditions,
    guide_enrollment,
    no_matching_evidence,
    outside_scope,
    search_courses,
)
from state import ChatState


# 1. 그래프가 공유할 State를 지정한다.
builder = StateGraph(ChatState)

# 2. 함수에 노드 이름을 붙여 등록한다.
builder.add_node("질문 분류", classify_question)
builder.add_node("course_notification", course_notification)
builder.add_node("조건 추출", extract_conditions)
builder.add_node("강좌 검색", search_courses)
builder.add_node("근거 확인", check_evidence)
builder.add_node("조건 비교·추천", compare_and_recommend)
builder.add_node("모집·신청 안내", guide_enrollment)
builder.add_node("근거 없음 안내", no_matching_evidence)
builder.add_node("문서 밖 질문 안내", outside_scope)

# 3. 분류 결과에 따라 다음 노드를 선택한다.
builder.add_edge(START, "질문 분류")
intent_routes = {
    "알림 등록": "course_notification",
    "강좌 문의": "조건 추출",
    "문서밖 질문 검색": "문서 밖 질문 안내",
}
builder.add_conditional_edges(
    "질문 분류",
    lambda state: state["intent"],
    intent_routes,
)
builder.add_edge("course_notification", END)
builder.add_edge("조건 추출", "강좌 검색")
search_routes = {
    "검색 완료": "근거 확인",
    "지역 자료 없음": END,
    "검색 실패": END,
}
builder.add_conditional_edges("강좌 검색", lambda state: state["search_status"], search_routes)

evidence_routes = {
    "근거 있음": "조건 비교·추천",
    "근거 없음": "근거 없음 안내",
}
builder.add_conditional_edges(
    "근거 확인",
    lambda state: "근거 있음" if state["has_evidence"] else "근거 없음",
    evidence_routes,
)
recommendation_routes = {
    "추천 강좌 있음": "모집·신청 안내",
    "추천 강좌 없음": END,
}
builder.add_conditional_edges(
    "조건 비교·추천",
    lambda state: "추천 강좌 있음" if state.get("recommendations") else "추천 강좌 없음",
    recommendation_routes,
)
builder.add_edge("모집·신청 안내", END)
builder.add_edge("근거 없음 안내", END)
builder.add_edge("문서 밖 질문 안내", END)

# 4. 연결을 검사하고 실행 가능한 그래프로 만든다.
graph = builder.compile()
