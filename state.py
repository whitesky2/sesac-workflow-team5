from typing import Literal

from typing_extensions import NotRequired, TypedDict


class CourseConditions(TypedDict):
    course_type: str | None  # 강좌 종류, 예: 요가
    days: str | None  # 요일 조건, 예: 평일 또는 월요일과 수요일
    time: str | None  # 시간 조건, 예: 저녁 또는 오후 7시 이후
    budget: str | None  # 예산 조건, 예: 월 6만 원 미만


class RecommendedCourse(TypedDict):
    course: dict[str, str]  # 검색 결과에서 선택한 원본 강좌
    reason: str  # 해당 조건으로 추천한 이유
    source: str  # 원본의 쪽·문단 표시


class ChatState(TypedDict):
    gender: str  # 성별
    age_group: str  # 연령대
    city: str  # 시·도
    district: str  # 자치구
    question: str  # 사용자가 입력한 질문
    intent: NotRequired[Literal["알림 등록", "강좌 문의", "문서밖 질문 검색"]]  # JEV 질문 분류 결과
    courses: NotRequired[list[dict[str, str]]]  # 검색된 강좌 목록
    selected_course: NotRequired[dict[str, str]]  # 알림 등록 대상으로 선택한 강좌
    search_status: NotRequired[str]  # 검색 도구 연결 및 실행 상태
    has_evidence: NotRequired[bool]  # 검색 결과로 조건에 맞는 강좌를 확인했는지 여부
    evidence_reason: NotRequired[str]  # 근거 판단 이유
    conditions: NotRequired[CourseConditions]  # 질문에서 추출한 네 가지 조건
    recommendations: NotRequired[list[RecommendedCourse]]  # 조건에 맞는 추천 강좌
    recommendation_message: NotRequired[str]  # 추천 결과 또는 조건 확인 안내
    answer: NotRequired[str]  # 사용자에게 표시할 안내문
