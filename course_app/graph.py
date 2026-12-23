"""대화 상태와 LangGraph 워크플로의 연결 지점 초안."""

from typing import Literal, TypedDict

from course_app.courses import Course


class ConversationState(TypedDict):
    """같은 대화에서 유지할 값과 현재 입력의 실행 기록."""

    question: str
    question_type: Literal["검색", "비교·추천", "모집·신청", "알림", "문서 밖"] | None
    last_courses: list[Course]
    selected_course: Course | None
    notification_pending: bool
    answer: str
    visited_nodes: list[str]
    called_tools: list[str]


def initial_state() -> ConversationState:
    """새 대화의 초기 상태를 만든다."""
    return {
        "question": "",
        "question_type": None,
        "last_courses": [],
        "selected_course": None,
        "notification_pending": False,
        "answer": "",
        "visited_nodes": [],
        "called_tools": [],
    }


def build_graph():
    """설계 7번에 정의한 노드와 조건부 엣지로 StateGraph를 구성한다.

    TODO: 질문 분류 → 검색 또는 이전 대화 확인을 연결한다.
    검색 결과에 따라 비교·추천, 모집·신청 안내, 근거 확인을 거친다.
    알림 요청은 대상 판단 후 선택 요청 또는 등록으로 분기한다.
    근거가 없으면 문서 밖 질문 안내로 보내고, 나머지는 답변 생성으로 보낸다.
    모든 경로는 화면 표시에서 끝나도록 구성한다.
    대화마다 목록·선택·등록 대기 상태를 유지하고 새 검색과 취소 시 초기화한다.
    프롬프트는 prompts/의 마크다운 파일에서 읽는다.
    """
    raise NotImplementedError("대화 그래프는 아직 구현되지 않았습니다.")
