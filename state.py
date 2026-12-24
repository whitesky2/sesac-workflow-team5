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


class EnrollmentGuide(TypedDict):
    course_name: str
    source: str
    details: dict[str, str]  # 자료에서 확인한 모집·신청 및 수업 정보
    application_url: str | None
    missing_fields: list[str]  # 공식 안내에서 확인이 필요한 모집·신청 항목
    notice_url: NotRequired[str]  # 같은 교육 회차의 공식 모집 공고
    notice_source: NotRequired[str]  # 보완 정보의 출처
    programs_url: NotRequired[str]  # 개별 공고가 확인되지 않았을 때의 공식 목록


class ChatState(TypedDict):
    gender: str  # 성별
    age_group: str  # 연령대
    city: str  # 시·도
    district: str  # 자치구
    question: str  # 사용자가 입력한 질문
    intent: NotRequired[Literal["알림 등록", "알림 선택", "알림 취소", "강좌 문의", "문서밖 질문 검색"]]  # 질문 분류 결과
    courses: NotRequired[list[dict[str, str]]]  # 검색된 강좌 목록
    selected_course: NotRequired[dict[str, str]]  # 알림 등록 대상으로 선택한 강좌
    search_status: NotRequired[str]  # 검색 도구 연결 및 실행 상태
    has_evidence: NotRequired[bool]  # 검색 결과로 조건에 맞는 강좌를 확인했는지 여부
    evidence_reason: NotRequired[str]  # 근거 판단 이유
    conditions: NotRequired[CourseConditions]  # 질문에서 추출한 네 가지 조건
    recommendations: NotRequired[list[RecommendedCourse]]  # 조건에 맞는 추천 강좌
    recommendation_message: NotRequired[str]  # 추천 결과 또는 조건 확인 안내
    enrollment_guides: NotRequired[list[EnrollmentGuide]]  # 추천 순서대로 정리한 상세 안내
    answer: NotRequired[str]  # 사용자에게 표시할 안내문
    last_course_ids: NotRequired[list[int]]  # 직전 답변에 표시한 강좌 번호
    selected_course_id: NotRequired[int | None]  # 화면에서 선택한 강좌 번호
    followup_course_id: NotRequired[int | None]  # 후속 질문이 가리키는 강좌 번호
    selection_required: NotRequired[bool]  # 여러 강좌 중 선택이 필요한지 여부
    called_tools: NotRequired[list[str]]  # 실제 호출한 팀 도구
    course_category: NotRequired[str | None]  # 원본 분류로 정규화한 질문의 강좌 분야
    recent_conversations: NotRequired[list[dict]]  # 현재 브라우저가 전달한 최근 대화 최대 세 건
    notification_pending: NotRequired[bool]  # 알림 대상 선택 대기 여부
    notification_candidate_ids: NotRequired[list[int]]  # 알림 대상으로 고를 수 있는 강좌 번호
