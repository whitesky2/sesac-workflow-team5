import json
import os
import re
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv
from langchain_upstage import ChatUpstage
from langchain_core.decisions import Choice
from langchain_typesafe import TypeSafeClassifier
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from state import ChatState, RecommendedCourse
from tools import register_course_notification


ROOT = Path(__file__).resolve().parent


def create_model() -> ChatUpstage:
    """각 노드에서 같은 환경 설정으로 모델을 만든다."""
    # 로컬에 파일이 있을 때만 환경 변수를 불러온다.
    env_file = ROOT / ".env"
    if env_file.is_file():
        load_dotenv(env_file)
    api_key = os.getenv("UPSTAGE_API_KEY")
    if not api_key:
        try:
            api_key = st.secrets["UPSTAGE_API_KEY"]
        except (KeyError, FileNotFoundError):
            raise ValueError("UPSTAGE_API_KEY 환경 변수 또는 Streamlit Secrets 설정이 필요합니다.") from None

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
    """JEV로 질문을 분류하고 조건부 엣지에서 사용할 intent를 반환한다."""
    question = state["question"].strip()
    if not question:
        raise ValueError("질문을 입력해 주세요.")
    instructions = (ROOT / "prompts" / "classify_question.md").read_text(encoding="utf-8")
    classifier = create_jev_model()
    response = classifier.invoke({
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


def search_courses(state: ChatState) -> dict:
    """강좌 검색 노드. 이후 검색 담당자의 RAG 함수를 여기서 호출한다."""
    # 다음 연결 단계에서 state의 질문과 지역을 RAG 검색 함수에 전달한다.
    # 현재는 빈 목록을 반환하되, 실제 검색 결과가 없다는 뜻으로 사용하지 않는다.
    # 실제 검색이 완료되면 search_status를 '검색 완료'로 반환하도록 연결한다.
    return {
        "courses": [],
        "search_status": "검색 도구 연결 대기",
    }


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
