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

from state import ChatState, EnrollmentGuide, RecommendedCourse
from tools import (
    DEFAULT_SOURCE, days_until_date, get_today_kst, parse_course_file,
    register_course_notification as register_course_notification_tool,
    search_course_documents,
)


ROOT = Path(__file__).resolve().parent
logger = logging.getLogger(__name__)


def load_service_settings() -> None:
    """로컬과 Streamlit 배포 환경에서 동일한 이름으로 설정을 읽는다."""
    # 로컬에 파일이 있을 때만 환경 변수를 불러온다.
    env_file = ROOT / ".env"
    if env_file.is_file():
        load_dotenv(env_file)
    for name in ("UPSTAGE_API_KEY", "UPSTAGE_MODEL", "SUPABASE_DB_URL", "TIMELY_APIKEY", "TIMELY_API_KEY", "TYPESAFE_API_KEY", "TYPESAFE_MODEL"):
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
    load_service_settings()
    api_key = os.getenv("TIMELY_APIKEY") or os.getenv("TIMELY_API_KEY") or os.getenv("TYPESAFE_API_KEY")
    if not api_key:
        raise ValueError("TIMELY_APIKEY 환경 변수 또는 Streamlit Secrets 설정이 필요합니다.")

    return TypeSafeClassifier(model="jev", api_key=api_key, base_url="https://api.timelyrouter.ai")  # 6일차와 같은 Jev


def normalize_course_category(course_type: str | None) -> str | None:
    """질문 표현을 원본 데이터의 고정 분류값으로 정규화한다."""
    raw_type = (course_type or "").strip()
    if not raw_type:
        return None

    categories = sorted({row["분류"] for row in parse_course_file()})
    if raw_type in categories:
        return raw_type

    instructions = (ROOT / "prompts" / "normalize_course_category.md").read_text(encoding="utf-8")
    criteria = {
        category: f"질문의 강좌 종류 표현이 원본 분류 '{category}'에 해당하는 넓은 분야를 가리킨다."
        for category in categories
    }
    no_filter = "분류 필터 없이 원문 검색"
    criteria[no_filter] = "특정 강좌명이나 세부 종목을 묻거나, 원본 분류 중 하나로 확실히 연결할 수 없다."

    try:
        load_service_settings()
        if os.getenv("TIMELY_APIKEY") or os.getenv("TIMELY_API_KEY") or os.getenv("TYPESAFE_API_KEY"):
            response = create_jev_model().invoke({
                "state": {"course_type": raw_type, "available_categories": categories},
                "questions": {
                    "category": Choice(instructions=instructions, criteria=criteria),
                },
            })
            choice = response.answers["category"].choice
        else:
            response = create_model().invoke([
                ("system", instructions),
                ("human", json.dumps({
                    "course_type": raw_type,
                    "available_categories": categories,
                    "allowed_choices": [*categories, no_filter],
                }, ensure_ascii=False)),
            ])
            choice = response.content.strip().strip("\"'")
    except Exception:
        # 분류 모델을 사용할 수 없을 때 원문 벡터 검색은 계속할 수 있다.
        logger.warning("강좌 분류 정규화에 실패해 분류 메타데이터 필터를 생략합니다.")
        return None

    return choice if choice in categories else None


def classify_question(state: ChatState) -> dict:
    """질문을 읽고 분류 결과인 intent만 반환한다."""
    question = state["question"].strip()
    if not question:
        raise ValueError("질문을 입력해 주세요.")
    pending = state.get("notification_pending") is True
    if pending and re.search(r"취소|그만|아니요|아니오", question):
        return {"intent": "알림 취소"}
    if pending and not re.search(r"찾아|검색|추천|비교|다른 강좌|새로", question):
        return {"intent": "알림 선택"}
    clear_pending = pending
    cleared = {"notification_pending": False, "notification_candidate_ids": []} if clear_pending else {}
    if re.search(r"알림|알람", question) and not re.search(r"날씨|기온|음식점|자격증", question):
        return {"intent": "알림 등록", **cleared}
    previous = state.get("last_course_ids", [])
    if previous:
        ordinal = re.fullmatch(r"\s*(?:(\d+)\s*번(?:째)?|(첫|두|세|네|다섯|여섯)\s*번째)(?:로|요|를.*|\s*알려.*)?\s*", question)
        if ordinal:
            index = int(ordinal[1]) if ordinal[1] else {"첫": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6}[ordinal[2]]
            return {"intent": "강좌 문의", "followup_course_id": previous[index - 1] if 1 <= index <= len(previous) else None,
                    "selection_required": not 1 <= index <= len(previous), **cleared}
        if re.search(r"이 강좌|그 강좌|이거|해당 강좌", question):
            selected = state.get("selected_course_id")
            target = selected if selected in previous else (previous[0] if len(previous) == 1 else None)
            return {"intent": "강좌 문의", "followup_course_id": target, "selection_required": target is None,
                    **cleared}
    instructions = (ROOT / "prompts" / "classify_question.md").read_text(encoding="utf-8")
    load_service_settings()
    if os.getenv("TIMELY_APIKEY") or os.getenv("TIMELY_API_KEY") or os.getenv("TYPESAFE_API_KEY"):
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
    return {"intent": intent, **cleared}


def inspect_recent_conversations(state: ChatState) -> dict:
    """최근 대화에 나온 강좌를 원본 자료와 대조해 알림 후보를 정한다."""
    records = parse_course_file()
    indexed = {int(row["번호"]): {**row, "source": f"[문단 {index}]"}
               for index, row in enumerate(records, start=1)}
    candidates: list[int] = []
    for conversation in state.get("recent_conversations", [])[:3]:
        text = " ".join(message["text"] for message in conversation.get("messages", [])
                        if isinstance(message, dict) and isinstance(message.get("text"), str))
        conversation_ids = []
        for number in conversation.get("course_ids", []):
            if number in indexed and number not in conversation_ids:
                conversation_ids.append(number)
        # 카드가 표시되지 않은 답변도 원본 강좌명 전체 일치로만 후보에 포함한다.
        for number, course in indexed.items():
            name = course["강좌명"].strip()
            if name and name in text and number not in conversation_ids:
                conversation_ids.append(number)
        for number in conversation_ids:
            if number not in candidates:
                candidates.append(number)
    courses = [indexed[number] for number in candidates]
    common = {"notification_candidate_ids": candidates, "notification_pending": True,
              "courses": courses, "called_tools": ["강좌 파일 읽기"]}
    normalized_question = re.sub(r"\s+", "", state["question"])
    named_matches = [course for course in courses
                     if re.sub(r"\s+", "", course["강좌명"]) in normalized_question]
    if len(named_matches) == 1:
        course = named_matches[0]
        return {**common, "notification_pending": False, "selected_course": course,
                "selected_course_id": int(course["번호"])}
    if not courses:
        return {**common, "answer": "어떤 프로그램을 알림 등록해 드릴까요?"}
    if len(courses) == 1:
        return {**common, "notification_pending": False, "selected_course": courses[0],
                "selected_course_id": candidates[0]}
    choices = "\n".join(f"{index}. {course['강좌명']}" for index, course in enumerate(courses, start=1))
    return {**common, "answer": f"최근 대화에서 여러 프로그램을 찾았어요. 알림을 등록할 프로그램 번호를 알려주세요.\n{choices}"}


def resolve_notification_selection(state: ChatState) -> dict:
    """대기 중인 알림 후보에서 번호나 정확한 강좌명으로 하나를 선택한다."""
    records = parse_course_file()
    indexed = {int(row["번호"]): {**row, "source": f"[문단 {index}]"}
               for index, row in enumerate(records, start=1)}
    ids = [number for number in state.get("notification_candidate_ids", []) if number in indexed]
    question = state["question"].strip()
    match = re.fullmatch(
        r"\s*(?:(\d+)\s*번(?:째)?|(첫|두|세|네|다섯|여섯)\s*번째)"
        r"(?:\s*강좌)?\s*(?:으로|로|요|해줘|등록해줘)?"
        r"\s*(?:알림|알람)?\s*(?:등록해줘|등록)?\s*", question
    )
    chosen = None
    if match and ids:
        ordinal = int(match[1]) if match[1] else {
            "첫": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6,
        }[match[2]]
        if 1 <= ordinal <= len(ids):
            chosen = ids[ordinal - 1]
    if chosen is None:
        normalized_question = re.sub(r"\s+", "", question)
        named = [number for number in ids
                 if re.sub(r"\s+", "", indexed[number]["강좌명"]) in normalized_question]
        if len(named) == 1:
            chosen = named[0]
    if chosen is None and not ids:
        normalized_question = re.sub(r"\s+", "", question)
        named = [number for number, course in indexed.items()
                 if re.sub(r"\s+", "", course["강좌명"]) in normalized_question]
        if len(named) == 1:
            chosen = named[0]
    if chosen is not None:
        return {"selected_course": indexed[chosen], "selected_course_id": chosen,
                "notification_candidate_ids": [chosen], "notification_pending": False,
                "courses": [indexed[chosen]], "called_tools": ["강좌 파일 읽기"]}
    choices = "\n".join(f"{index}. {indexed[number]['강좌명']}" for index, number in enumerate(ids, start=1))
    answer = (f"알림을 등록할 강좌 이름이나 번호를 알려주세요.\n{choices}" if ids else
              "강좌명을 자료에서 찾지 못했어요. 강좌명이나 기관명을 알려주시거나 먼저 강좌를 검색해 주세요.")
    return {"answer": answer, "notification_pending": bool(ids),
            "notification_candidate_ids": ids, "courses": [indexed[number] for number in ids],
            "called_tools": ["강좌 파일 읽기"]}


def cancel_notification_selection(state: ChatState) -> dict:
    """알림 대상 선택을 취소한다."""
    return {"answer": "알림 등록을 취소했어요.", "notification_pending": False,
            "notification_candidate_ids": [], "called_tools": []}


def course_notification(state: ChatState) -> dict:
    """선택한 원본 강좌 정보를 알림 등록 도구에 전달한다."""
    course = state.get("selected_course")
    if not course:
        return {"answer": "알림 등록할 강좌 정보를 찾지 못했어요. 강좌명을 다시 알려주세요.",
                "notification_pending": True, "called_tools": []}
    result = register_course_notification_tool.invoke({
        "course_number": int(course["번호"]),
        "course_name": course["강좌명"],
        "enrol_period": course["접수기간"],
    })
    return {"answer": str(result), "notification_pending": False,
            "notification_candidate_ids": [], "called_tools": ["관심 강좌 알림 등록"]}


def search_courses(state: ChatState) -> dict:
    """벡터 검색 결과를 원본 강좌와 연결하고 검색 실패 시 파일에서 찾는다."""
    records = parse_course_file()
    called = ["강좌 파일 읽기"]
    indexed = {row["번호"]: {**row, "source": f"[문단 {i}]"}
               for i, row in enumerate(records, 1)}
    previous = state.get("last_course_ids", [])
    if state.get("selection_required"):
        return {"courses": [indexed[str(n)] for n in previous if str(n) in indexed],
                "search_status": "선택 필요", "called_tools": called}
    target = state.get("followup_course_id")
    if target is not None:
        course = indexed.get(str(target)) if target in previous else None
        return {"courses": [course] if course else [], "search_status": "검색 완료", "called_tools": called}

    question = state["question"]
    districts = "종로구 중구 용산구 성동구 광진구 동대문구 중랑구 성북구 강북구 도봉구 노원구 은평구 서대문구 마포구 양천구 강서구 구로구 금천구 영등포구 동작구 관악구 서초구 강남구 송파구 강동구".split()
    requested = next((district for district in districts if district in question), state.get("district", "광진구"))
    if requested != "광진구":
        return {"courses": [], "search_status": "검색 완료", "called_tools": called}

    kind = (state.get("conditions", {}).get("course_type") or "").replace(" ", "")
    course_category = state.get("course_category")
    areas = {row["지역"] for row in records}
    exact_area = next((area for area in sorted(areas, key=len, reverse=True) if area in question), "")
    area_name = "" if exact_area else next(
        (re.sub(r"\d+", "", area) for area in areas if re.sub(r"\d+", "", area) in question), ""
    )
    today = None
    if re.search(r"지금|현재|오늘", question) and re.search(r"접수|모집", question):
        today = get_today_kst.invoke({})
        called.append("오늘 날짜 계산")

    name_match_exists = bool(
        kind and any(kind in row["강좌명"].replace(" ", "") for row in records)
    )

    def matches(row: dict, semantic_vector_result: bool = False) -> bool:
        name = row["강좌명"].replace(" ", "")
        if not kind:
            kind_matches = True
        elif name_match_exists:
            kind_matches = kind in name
        elif course_category is not None:
            kind_matches = row["분류"] == course_category
        else:
            # 정규화가 보류된 새 표현은 벡터 결과에 한해 의미 검색을 유지한다.
            kind_matches = semantic_vector_result
        area_matches = (not exact_area or row["지역"] == exact_area) and (
            not area_name or re.sub(r"\d+", "", row["지역"]) == area_name
        )
        period = row["접수기간"].split("~")
        date_matches = not today or period[0] <= today <= period[-1]
        return kind_matches and area_matches and date_matches

    numbers = []
    if os.getenv("SUPABASE_DB_URL"):
        called.append("강좌 유사도 검색")
        try:
            documents = search_course_documents(
                question,
                district=requested,
                category=course_category,
                limit=20,
            )
            for document in documents:
                meta = document.metadata
                number = str(meta.get("course_number", ""))
                if meta.get("source") == DEFAULT_SOURCE.name and number in indexed and matches(indexed[number], semantic_vector_result=True) and number not in numbers:
                    numbers.append(number)
        except Exception:
            # 서비스 오류에 접속 정보가 포함될 수 있어 그대로 노출하지 않는다.
            pass
    # 정확히 일치하는 강좌 종류는 파일에서도 찾아 검색 누락을 줄인다.
    if kind or not numbers:
        for number, row in indexed.items():
            if matches(row) and number not in numbers:
                numbers.append(number)
    return {"courses": [indexed[n] for n in numbers[:20]],
            "search_status": "검색 완료", "called_tools": called}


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
    if state.get("followup_course_id"):
        return {"has_evidence": True, "evidence_reason": "직전 목록에서 선택한 강좌의 원본을 확인했어요."}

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
    if state.get("followup_course_id") or state.get("selection_required"):
        return {
            "conditions": {"course_type": None, "days": None, "time": None, "budget": None},
            "course_category": None,
        }

    instructions = (ROOT / "prompts" / "extract_conditions.md").read_text(encoding="utf-8")
    response = create_model().invoke([
        ("system", instructions),
        ("human", question),
    ])
    conditions = ConditionsResult.model_validate_json(response.content)
    # 이번 질문의 네 항목을 모두 반환해 이전 조건이 남지 않도록 한다.
    return {
        "conditions": conditions.model_dump(),
        "course_category": normalize_course_category(conditions.course_type),
    }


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
            "자료에서 질문에 답할 근거를 찾지 못했어요. "
            "검색 조건을 바꿔 보거나 해당 기관의 공식 강좌 안내 페이지에서 확인해 주세요."
        )
    }


def show_course_results(state: ChatState) -> dict[str, str]:
    """검색한 강좌를 화면에 표시할 안내문을 만든다."""
    return {"answer": f"자료에서 관련 강좌 {len(state.get('courses', []))}개를 찾았어요."}


def request_course_selection(state: ChatState) -> dict[str, str]:
    """후속 질문의 대상이 모호하면 이전 목록에서 선택하도록 안내한다."""
    return {"answer": state.get("answer") or "어느 강좌인지 아래 목록에서 확인하고 번호를 알려주세요."}


def recruitment_guide(state: ChatState) -> dict:
    """원본에 있는 접수 기간과 오늘 기준 날짜 안내를 표시한다."""
    lines = []
    for course in state.get("courses", [])[:5]:
        start, end = course["접수기간"].split("~")
        target = end if re.search(r"마감|언제까지", state["question"]) else start
        remaining = days_until_date.invoke({"target_date": target})
        lines.append(f"{course['강좌명']} {course['source']} · 접수 {start} ~ {end} · {remaining}")
    courses = state.get("courses", [])[:5]
    guides = guide_enrollment({"recommendations": [
        {"course": course, "source": course["source"], "reason": ""} for course in courses
    ]})["enrollment_guides"]
    return {"answer": "\n".join(lines), "courses": courses, "enrollment_guides": guides,
            "called_tools": [*state.get("called_tools", []), "날짜 계산", "공식 모집 공고 파일 읽기"]}


def notification_in_chat(state: ChatState) -> dict[str, str]:
    """알림은 강좌 카드의 버튼으로 등록하도록 안내한다."""
    return {"answer": "원하는 강좌 카드의 ‘알림 추가’ 버튼을 눌러 주세요. 카드가 없다면 먼저 강좌를 검색해 주세요."}


def outside_scope(state: ChatState) -> dict[str, str]:
    """강좌 범위를 벗어난 질문에 팀의 안내문을 반환한다."""
    message = (ROOT / "prompts" / "outside_scope.md").read_text(encoding="utf-8").strip()
    return {"answer": message}
