import json
import logging
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import streamlit as st
from dotenv import load_dotenv
from langchain_upstage import ChatUpstage
from langchain_core.decisions import Choice
from langchain_typesafe import TypeSafeClassifier
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from state import ChatState, RecommendedCourse, EnrollmentGuide
from tools import register_course_notification, REQUIRED_FIELDS, parse_course_file, search_courses as vector_search

ROOT = Path(__file__).resolve().parent
logger = logging.getLogger(__name__)
SEOUL_DISTRICTS = (
    "영등포구", "동대문구", "서대문구", "종로구", "중구", "용산구", "성동구",
    "광진구", "중랑구", "성북구", "강북구", "도봉구", "노원구", "은평구",
    "마포구", "양천구", "강서구", "구로구", "금천구", "동작구", "관악구",
    "서초구", "강남구", "송파구", "강동구",
)


def load_service_settings() -> None:
    """로컬과 Streamlit 배포 환경에서 동일한 이름으로 설정을 읽는다."""
    # 로컬에 파일이 있을 때만 환경 변수를 불러온다.
    env_file = ROOT / ".env"
    if env_file.is_file():
        load_dotenv(env_file)
    for name in ("UPSTAGE_API_KEY", "UPSTAGE_MODEL", "SUPABASE_DB_URL", "TYPESAFE_API_KEY", "TYPESAFE_MODEL"):
        if os.getenv(name):
            continue
        try:
            value = st.secrets[name]
        except (KeyError, FileNotFoundError):
            continue
        if value:
            os.environ[name] = str(value)


def create_model() -> ChatUpstage:
    """각 노드에서 같은 환경 설정으로 모델을 만든다."""
    load_service_settings()
    api_key = os.getenv("UPSTAGE_API_KEY")
    if not api_key:
        raise ValueError("UPSTAGE_API_KEY 환경 변수 또는 Streamlit Secrets 설정이 필요합니다.")
    return ChatUpstage(
        model=os.getenv("UPSTAGE_MODEL", "solar-pro-4"),
        api_key=api_key,
        temperature=0,
    )


def create_jev_model() -> TypeSafeClassifier:
    """JEV 분류기를 같은 환경 변수 설정에서 만든다."""
    env_file = ROOT / ".env"
    if env_file.is_file():
        load_dotenv(env_file)
    api_key = os.getenv("TIMELY_API_KEY")
    if not api_key:
        try:
            api_key = st.secrets["TIMELY_API_KEY"]
        except (KeyError, FileNotFoundError):
            raise ValueError("TIMELY_API_KEY 환경 변수 또는 Streamlit Secrets 설정이 필요합니다.") from None

    return TypeSafeClassifier(
        model="jev",
        api_key=api_key,
        base_url="https://api.timelyrouter.ai"
    )


def classify_question(state: ChatState) -> dict[str, str]:
    """같은 분류 기준을 사용해 조건부 엣지에서 사용할 intent를 반환한다."""
    question = state["question"].strip()
    if not question:
        raise ValueError("질문을 입력해 주세요.")
    instructions = (ROOT / "prompts" / "classify_question.md").read_text(encoding="utf-8")
    load_service_settings()
    if os.getenv("TYPESAFE_API_KEY"):
        response = create_jev_model().invoke({
            "state": {"question": question},
            "questions": {
                "intent": Choice(
                    instructions=instructions,
                    criteria={
                        "알림 등록": "특정 강좌의 모집 시작 또는 일정에 대한 알림을 등록해 달라는 요청",
                        "강좌 문의": "강좌 검색, 비교, 추천, 모집 기간, 장소, 시간, 수강료 또는 신청 방법에 대한 문의",
                        "문서밖 질문 검색": "강좌 목록 자료로 답할 수 없는 내용이나 강좌 정보와 무관한 질문",
                    },
                ),
            },
        })
        intent = response.answers["intent"].choice
    else:
        response = create_model().invoke([("system", instructions), ("human", question)])
        intent = response.content.strip()

    allowed = ("알림 등록", "강좌 문의", "문서밖 질문 검색")
    if intent not in allowed:
        raise ValueError("질문 분류 결과가 정해진 세 가지 중 하나가 아닙니다. 다시 시도해 주세요.")
    return {"intent": intent}


def course_notification(state: ChatState) -> dict[str, str]:
    """선택된 강좌를 알림 등록 도구에 전달하고 결과를 답변으로 저장한다."""
    course = state.get("selected_course")
    if course is None:
        courses = state.get("courses", [])
        if len(courses) == 1:
            course = courses[0]
        elif len(courses) > 1:
            return {"answer": "알림을 등록할 강좌를 이름이나 번호로 선택해 주세요."}
        else:
            return {"answer": "알림을 등록할 강좌를 찾지 못했어요. 강좌명이나 기관명을 알려 주세요."}

    # 추천 결과처럼 실제 강좌가 course 키 안에 있는 상태도 받을 수 있다.
    if isinstance(course.get("course"), dict):
        course = course["course"]

    course_number = course.get("course_number", course.get("id", course.get("번호")))
    course_name = course.get("course_name", course.get("name", course.get("강좌명")))
    enrol_period = course.get("enrol_period", course.get("enrol", course.get("접수기간")))
    if not course_number or not course_name or not enrol_period:
        return {"answer": "선택한 강좌의 번호, 강좌명 또는 접수 기간을 확인하지 못해 알림 등록을 보류했어요."}

    try:
        result = register_course_notification.invoke({
            "course_number": int(course_number),
            "course_name": course_name,
            "enrol_period": enrol_period,
        })
    except (TypeError, ValueError):
        return {"answer": "선택한 강좌의 번호나 접수 기간을 확인하지 못해 알림 등록을 보류했어요."}
    return {"answer": result}

def _parse_search_result(text: str) -> list[dict[str, str]]:
    if text.strip() == "조건에 맞는 강좌를 문서에서 찾지 못했습니다.":
        return []

    courses = []
    for block in text.strip().split("\n\n---\n\n"):
        course = {}
        for line in block.splitlines():
            field, separator, value = line.partition(": ")
            if not separator:
                continue
            course["source" if field == "출처" else field] = value
        if not set(REQUIRED_FIELDS).issubset(course) or not re.fullmatch(
            r"\[문단 [1-9]\d*\]", course.get("source", "")
        ):
            raise ValueError("강좌 검색 도구의 응답 형식이 올바르지 않습니다.")
        courses.append(course)
    return courses

def search_courses(state: ChatState) -> dict:
    """팀의 벡터 검색 도구를 호출하고 검색 결과를 State에 담는다."""
    question = state["question"].strip()
    named_district = next((name for name in SEOUL_DISTRICTS if name in question), None)
    district = named_district or state["district"]
    if district in SEOUL_DISTRICTS and district != "광진구":
        return {
            "courses": [], "called_tools": [], "search_status": "지역 자료 없음",
            "answer": f"{district} 강좌 자료는 아직 수록되지 않았어요. 해당 구청의 공식 강좌 안내에서 확인해 주세요.",
        }

    load_service_settings()
    if not os.getenv("SUPABASE_DB_URL"):
        return {
            "courses": [], "called_tools": [], "search_status": "검색 실패",
            "answer": "강좌 검색에 필요한 데이터베이스 연결 설정을 확인해 주세요.",
        }

    called_tools = []
    try:
        areas = {row["지역"] for row in parse_course_file()}
        named_area = next((name for name in sorted(areas) if name in question), None)
        if named_district and not named_area:
            district = named_district
        elif named_area:
            district = named_area
        # 벡터 저장소의 district는 자치구가 아닌 동 이름이다.
        area_filter = district if district in areas else None
        called_tools.append("강좌 검색 도구")
        result = vector_search.invoke({"query": question, "district": area_filter, "limit": 3})
        courses = _parse_search_result(result)
    except Exception as error:
        logger.warning("강좌 검색 실패: %s", type(error).__name__)
        return {
            "courses": [], "called_tools": called_tools, "search_status": "검색 실패",
            "answer": "강좌 검색 자료를 조회하지 못했어요. 잠시 후 다시 시도해 주세요.",
        }

    return {"courses": courses, "district": district, "called_tools": called_tools, "search_status": "검색 완료"}


class EvidenceResult(BaseModel):
    has_evidence: StrictBool
    reason: str = Field(min_length=1)


def check_evidence(state: ChatState) -> dict:
    """검색 결과에서 질문에 답할 수 있는 강좌가 있는지 확인한다."""
    courses = state.get("courses", [])
    if not courses:
        return {
            "has_evidence": False,
            "evidence_reason": "검색된 강좌가 없어 질문에 답할 근거를 찾지 못했습니다.",
        }

    instructions = (ROOT / "prompts" / "check_evidence.md").read_text(encoding="utf-8")
    response = create_model().invoke([
        ("system", instructions),
        ("human", json.dumps({
            "question": state["question"],
            "district": state["district"],
            "conditions": state.get("conditions", {}),
            "courses": courses,
        }, ensure_ascii=False)),
    ])
    decision = EvidenceResult.model_validate_json(response.content)
    return {
        "has_evidence": decision.has_evidence,
        "evidence_reason": decision.reason,
    }


class ConditionsResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    course_type: str | None
    days: str | None
    time: str | None
    budget: str | None


def extract_conditions(state: ChatState) -> dict:
    """질문에서 강좌 종류, 요일, 시간, 예산을 추출한다."""
    question = state["question"].strip()
    if not question:
        raise ValueError("질문을 입력해 주세요.")

    instructions = (ROOT / "prompts" / "extract_conditions.md").read_text(encoding="utf-8")
    response = create_model().invoke([
        ("system", instructions),
        ("human", question),
    ])
    conditions = ConditionsResult.model_validate_json(response.content)
    # 이번 질문의 네 항목을 모두 반환해 이전 조건이 남지 않도록 한다.
    return {"conditions": conditions.model_dump()}


class CourseChoice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    course_index: int = Field(ge=1)
    reason: str = Field(min_length=1)


class RecommendationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    choices: list[CourseChoice] = Field(max_length=3)
    message: str = Field(min_length=1)


def compare_and_recommend(state: ChatState) -> dict:
    """명시된 조건만으로 검색된 후보를 비교하고 최대 세 개 추천한다."""
    if state.get("has_evidence") is not True:
        return {"recommendations": [], "recommendation_message": "답할 근거가 확인되지 않아 추천을 보류합니다."}

    # all이 아니라 항목별로 걸러내므로 조건 하나만 있어도 추천할 수 있다.
    conditions = {
        key: value for key, value in state.get("conditions", {}).items()
        if value is not None and value.strip()
    }
    if not conditions:
        return {
            "recommendations": [],
            "recommendation_message": "강좌 종류, 요일, 시간, 예산 중 원하는 조건을 하나만 알려 주세요.",
        }

    candidates = []
    for course in state.get("courses", []):
        # CSV 번호는 기존 화면과 동일하게 문단 번호로 표시한다.
        source = course.get("source", "")
        if not re.fullmatch(r"\[(쪽|문단) [1-9]\d*\]", source):
            number = course.get("번호", "")
            source = f"[문단 {number}]" if re.fullmatch(r"[1-9]\d*", number) else ""
        if source:
            candidates.append({"course_index": len(candidates) + 1, "course": course, "source": source})
    if not candidates:
        return {
            "recommendations": [],
            "recommendation_message": "출처가 확인되는 강좌 자료를 찾지 못했습니다. 해당 기관의 공식 강좌 안내 페이지에서 확인해 주세요.",
        }

    instructions = (ROOT / "prompts" / "compare_and_recommend.md").read_text(encoding="utf-8")
    response = create_model().invoke([
        ("system", instructions),
        ("human", json.dumps({
            "question": state["question"],
            "district": state["district"],
            "conditions": conditions,
            "candidates": candidates,
        }, ensure_ascii=False)),
    ])
    decision = RecommendationResult.model_validate_json(response.content)
    selected: list[RecommendedCourse] = []
    seen = set()
    for choice in decision.choices:
        if choice.course_index > len(candidates) or choice.course_index in seen:
            raise ValueError("추천 결과에 검색되지 않은 강좌 또는 중복 강좌가 포함되어 있습니다.")
        seen.add(choice.course_index)
        candidate = candidates[choice.course_index - 1]
        selected.append({"course": candidate["course"], "reason": choice.reason, "source": candidate["source"]})
    return {"recommendations": selected, "recommendation_message": decision.message}


ENROLLMENT_FIELDS = {
    "운영 기관": ("기관명",),
    "지역": ("지역",),
    "모집 기간": ("모집기간", "접수기간"),
    "모집 시작 일시": ("모집시작일시",),
    "모집 요건": ("모집요건", "신청자격", "모집대상", "수강대상"),
    "정원": ("정원",),
    "신청 방법": ("신청방법",),
    "교육 기간": ("교육기간",),
    "운영 시간": ("운영시간",),
    "수강료": ("수강료",),
    "강의실": ("강의실",),
}
GWANGJIN_PROGRAMS_URL = "https://www.gwangjin.go.kr/atdrc/pgm/jachi/list.do?menuNo=1200005"
ENROLLMENT_NOTICES = ROOT / "data" / "gwangjin_enrollment_notices.json"


def _course_value(course: dict[str, str], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = (course.get(key) or "").strip()
        if value and value not in {"-", "미정", "미기재", "정보 없음"}:
            return value
    return ""


def _application_url(course: dict[str, str]) -> str | None:
    url = _course_value(course, ("신청페이지", "신청페이지주소", "신청URL"))
    if any(char.isspace() for char in url):
        return None
    try:
        address = urlsplit(url)
    except ValueError:
        return None
    if address.scheme in {"https", "http"} and address.hostname and address.username is None:
        return url
    return None


def guide_enrollment(state: ChatState) -> dict[str, list[EnrollmentGuide]]:
    """추천한 강좌의 원본 자료에서 모집·신청 정보를 정리한다."""
    guides: list[EnrollmentGuide] = []
    notices = json.loads(ENROLLMENT_NOTICES.read_text(encoding="utf-8"))
    notices_by_course = {
        (notice["region"], notice["course_name"], notice["education_period"], notice["schedule"]): (number, notice)
        for number, notice in enumerate(notices, start=1)
    }
    for recommendation in state.get("recommendations", []):
        course = recommendation["course"]
        details = {}
        for label, keys in ENROLLMENT_FIELDS.items():
            value = _course_value(course, keys)
            if value:
                details[label] = value

        url = _application_url(course)
        course_key = (
            course.get("지역"), course.get("강좌명"), course.get("교육기간"), course.get("운영시간"),
        )
        matched = notices_by_course.get(course_key)
        if matched:
            number, notice = matched
            details["모집 기간"] = notice["application_period"]
            details["모집 요건"] = notice["eligibility"]
            details["신청 방법"] = notice["method"]
            if notice.get("official_fee") and notice["official_fee"] != course.get("수강료"):
                official_fee = int(notice["official_fee"])
                details["공고 수강료"] = f"{official_fee:,}원. 검색 자료의 수강료와 달라 신청 전에 확인해 주세요."
        missing_fields = [
            label for label in ("모집 기간", "모집 요건", "신청 방법")
            if label not in details
        ]
        if url is None and not matched:
            missing_fields.append("신청 페이지")

        guide: EnrollmentGuide = {
            "course_name": _course_value(course, ("강좌명",)) or "강좌",
            "source": recommendation["source"],
            "details": details,
            "application_url": url,
            "missing_fields": missing_fields,
        }
        if matched:
            guide["notice_url"] = notice["url"]
            guide["notice_source"] = f"광진구 공식 모집 공고 [문단 {number}]"
        elif missing_fields:
            guide["programs_url"] = GWANGJIN_PROGRAMS_URL
        guides.append(guide)
    return {"enrollment_guides": guides}


def no_matching_evidence(state: ChatState) -> dict[str, str]:
    """강좌 관련 질문에 답할 근거가 부족할 때 안내문을 반환한다."""
    return {
        "answer": (
            "조건에 충족하는 프로그램이 없습니다. "
            "검색 조건을 바꿔 보거나 해당 기관의 공식 강좌 안내 페이지에서 확인해 주세요."
        )
    }


def outside_scope(state: ChatState) -> dict[str, str]:
    """강좌 범위를 벗어난 질문에 팀의 안내문을 반환한다."""
    message = (ROOT / "prompts" / "outside_scope.md").read_text(encoding="utf-8").strip()
    return {"answer": message}
