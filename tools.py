"""강좌 텍스트 파일을 파싱해 강좌별 LangChain Document로 만든다."""

import json
import os
import re
import uuid
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from langchain_core.documents import Document
from langchain_postgres import PGEngine, PGVectorStore
from langchain.tools import tool
from langchain_upstage import UpstageEmbeddings
from sqlalchemy.exc import ProgrammingError

from chat_store import register_notification, take_due_notifications

DATA_DIRECTORY = Path(__file__).resolve().parent / "data" / "docs"
DEFAULT_SOURCE = DATA_DIRECTORY / "Gwangjin_program.txt"
RECORD_SEPARATOR = re.compile(r"(?m)^\s*-{5,}\s*$")
TABLE_NAME = "gwangjin_course_documents"
EMBEDDING_MODEL = "solar-embedding-2"
EMBEDDING_VECTOR_SIZE = 1024
KST = ZoneInfo("Asia/Seoul")
DEFAULT_START_TIME = time(9, 0)
DOCUMENT_ID_NAMESPACE = uuid.UUID("e8c4b629-8774-4ff1-bcd9-1ec77ad70c11")
REQUIRED_FIELDS = (
    "번호",
    "지역",
    "분류",
    "강좌명",
    "수강료",
    "접수기간",
    "교육기간",
    "운영시간",
    "정원",
    "강의실",
)


def parse_course_records(text: str) -> list[dict[str, str]]:
    """구분선으로 나뉜 텍스트를 강좌별 딕셔너리 목록으로 파싱한다."""
    records: list[dict[str, str]] = []
    blocks = RECORD_SEPARATOR.split(text)

    for paragraph_number, block in enumerate(blocks, start=1):
        block = block.strip()
        if not block:
            continue

        # 각 레코드는 JSON 속성 줄로 이루어져 있어 객체 괄호만 보태 파싱한다.
        json_block = "{\n" + block.rstrip().rstrip(",") + "\n}"
        try:
            record = json.loads(json_block)
        except json.JSONDecodeError as error:
            raise ValueError(
                f"{paragraph_number}번째 강좌 레코드 형식이 올바르지 않습니다: {error}"
            ) from error

        if not isinstance(record, dict):
            raise ValueError(f"{paragraph_number}번째 강좌 레코드가 객체가 아닙니다.")

        missing_fields = [field for field in REQUIRED_FIELDS if field not in record]
        if missing_fields:
            raise ValueError(
                f"{paragraph_number}번째 강좌 레코드에 필드가 없습니다: "
                + ", ".join(missing_fields)
            )
        if any(not isinstance(value, str) for value in record.values()):
            raise ValueError(
                f"{paragraph_number}번째 강좌 레코드의 모든 값은 문자열이어야 합니다."
            )

        records.append(record)

    if not records:
        raise ValueError("파일에서 강좌 레코드를 찾지 못했습니다.")
    return records


def parse_course_file(file_path: str | Path = DEFAULT_SOURCE) -> list[dict[str, str]]:
    """data/docs 안의 UTF-8 텍스트 파일을 읽어 강좌별 레코드로 반환한다."""
    source_path = Path(file_path).resolve()
    if not source_path.is_relative_to(DATA_DIRECTORY):
        raise ValueError("강좌 파일은 저장소의 data/docs 폴더 안에 있어야 합니다.")
    if source_path.suffix.lower() != ".txt":
        raise ValueError("강좌 데이터 파일은 UTF-8 .txt 파일이어야 합니다.")

    text = source_path.read_text(encoding="utf-8")
    return parse_course_records(text)


def create_course_documents(
    file_path: str | Path = DEFAULT_SOURCE,
) -> list[Document]:
    """강좌 레코드 하나마다 검색용 Document 청크 하나를 생성한다."""
    source_path = Path(file_path).resolve()
    records = parse_course_file(source_path)
    documents: list[Document] = []

    for paragraph_number, record in enumerate(records, start=1):
        content = "\n".join(f"{field}: {record[field]}" for field in REQUIRED_FIELDS)
        documents.append(
            Document(
                page_content=content,
                id=str(
                    uuid.uuid5(
                        DOCUMENT_ID_NAMESPACE,
                        f"{source_path.name}:{record['번호']}",
                    )
                ),
                metadata={
                    "source": source_path.name,
                    "paragraph": paragraph_number,
                    "course_number": record["번호"],
                    "district": record["지역"],
                    "category": record["분류"],
                    "course_name": record["강좌명"],
                },
            )
        )

    return documents



def _connection_url() -> str:
    """저장소의 .env 또는 배포 환경에서 Supabase 연결 주소를 가져온다."""
    dotenv_path = Path(__file__).resolve().parent / ".env"
    if dotenv_path.is_file():
        load_dotenv(dotenv_path=dotenv_path, override=False)

    connection_url = os.getenv("SUPABASE_DB_URL")
    if not connection_url:
        raise ValueError("SUPABASE_DB_URL 환경 변수가 설정되지 않았습니다.")

    # PGEngine은 SQLAlchemy 드라이버가 URL에 지정되어야 한다.
    if connection_url.startswith("postgres://"):
        return connection_url.replace("postgres://", "postgresql+asyncpg://", 1)
    if connection_url.startswith("postgresql://"):
        return connection_url.replace("postgresql://", "postgresql+asyncpg://", 1)
    if connection_url.startswith("postgresql+"):
        return connection_url
    raise ValueError("SUPABASE_DB_URL이 PostgreSQL 연결 주소 형식이 아닙니다.")


def _open_vector_store() -> PGVectorStore:
    """저장된 강좌 테이블에 연결된 벡터 저장소를 만든다."""
    engine = PGEngine.from_connection_string(url=_connection_url())
    return PGVectorStore.create_sync(
        engine=engine,
        table_name=TABLE_NAME,
        embedding_service=UpstageEmbeddings(model=EMBEDDING_MODEL),
    )


def embed_and_store_courses(file_path: str | Path = DEFAULT_SOURCE) -> int:
    """강좌별 임베딩을 만들고 Supabase pgvector에 고정 ID로 적재한다.

    같은 파일과 강좌 번호는 항상 같은 ID를 사용하므로 재실행하면 중복 대신
    기존 문서가 갱신된다. 다른 원본에 없는 예전 강좌를 삭제하지는 않는다.
    """
    documents = create_course_documents(file_path)
    engine = PGEngine.from_connection_string(url=_connection_url())

    try:
        engine.init_vectorstore_table(
            table_name=TABLE_NAME,
            vector_size=EMBEDDING_VECTOR_SIZE,
        )
    except ProgrammingError as error:
        if "already exists" not in str(error).lower():
            raise

    vector_store = PGVectorStore.create_sync(
        engine=engine,
        table_name=TABLE_NAME,
        embedding_service=UpstageEmbeddings(model=EMBEDDING_MODEL),
    )
    vector_store.add_documents(documents=documents)
    return len(documents)


def _format_course_document(document: Document) -> str:
    """검색 결과를 출처와 함께 표시할 글로 만든다."""
    paragraph = document.metadata.get("paragraph", "?")
    return f"{document.page_content}\n출처: [문단 {paragraph}]"


def search_course_documents(
    query: str,
    district: str | None = None,
    category: str | None = None,
    limit: int = 5,
) -> list[Document]:
    """화면과 검색 도구가 함께 쓸 강좌 문서를 출처와 함께 반환한다."""
    query = query.strip()
    if not query or not 1 <= limit <= 20:
        raise ValueError("검색어와 1~20 사이의 검색 개수를 확인해 주세요.")
    filters = []
    if district:
        filters.append({"district": {"$eq": district.strip()}})
    if category:
        filters.append({"category": {"$eq": category.strip()}})
    metadata_filter = {"$and": filters} if len(filters) > 1 else (filters[0] if filters else None)
    return _open_vector_store().similarity_search(query, k=limit, filter=metadata_filter)


@tool
def search_courses(
    query: str,
    district: str | None = None,
    category: str | None = None,
    limit: int = 5,
) -> str:
    """강좌 자료에서 질문과 가까운 강좌를 찾아 출처와 함께 반환한다.

    지역과 분류를 지정하면 저장된 메타데이터와 정확히 일치하는 결과만 검색한다.
    """
    query = query.strip()
    if not query:
        return "검색어를 입력해 주세요."
    if not 1 <= limit <= 20:
        return "검색 개수는 1개부터 20개 사이로 지정해 주세요."

    documents = search_course_documents(query, district, category, limit)
    if not documents:
        return "조건에 맞는 강좌를 문서에서 찾지 못했습니다."
    return "\n\n---\n\n".join(_format_course_document(doc) for doc in documents)


@tool
def get_course_details(
    course_number: str | None = None,
    course_name: str | None = None,
    district: str | None = None,
) -> str:
    """강좌 번호 또는 강좌명으로 강좌의 전체 정보와 출처를 조회한다."""
    number = course_number.strip() if course_number else ""
    name = course_name.strip() if course_name else ""
    if not number and not name:
        return "강좌 번호나 강좌명을 알려 주세요."

    filters = []
    if number:
        filters.append({"course_number": {"$eq": number}})
    if name:
        filters.append({"course_name": {"$eq": name}})
    if district:
        filters.append({"district": {"$eq": district.strip()}})
    metadata_filter = {"$and": filters} if len(filters) > 1 else filters[0]
    query = f"강좌 번호 {number}" if number else f"강좌명 {name}"

    vector_store = _open_vector_store()
    documents = vector_store.similarity_search(
        query,
        k=20,
        filter=metadata_filter,
    )
    if not documents:
        return "해당 강좌 정보를 문서에서 찾지 못했습니다. 강좌 번호, 강좌명 또는 지역을 확인해 주세요."
    return "\n\n---\n\n".join(_format_course_document(doc) for doc in documents)


@tool
def get_today_kst() -> str:
    """한국 표준시 기준 오늘 날짜를 YYYY-MM-DD 형식으로 반환한다."""
    return datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()


@tool
def days_until_date(target_date: str, base_date: str | None = None) -> str:
    """YYYY-MM-DD 날짜를 받아 기준일부터 남거나 지난 일수를 계산한다.

    기준일을 생략하면 KST 오늘을 사용한다.
    """
    try:
        target = date.fromisoformat(target_date)
    except ValueError:
        return "날짜를 YYYY-MM-DD 형식의 유효한 날짜로 입력해 주세요."

    if target.isoformat() != target_date:
        return "날짜를 YYYY-MM-DD 형식으로 입력해 주세요."

    if base_date is None:
        base = datetime.now(KST).date()
    else:
        try:
            base = date.fromisoformat(base_date)
        except ValueError:
            return "기준일을 YYYY-MM-DD 형식의 유효한 날짜로 입력해 주세요."
        if base.isoformat() != base_date:
            return "기준일을 YYYY-MM-DD 형식으로 입력해 주세요."

    difference = (target - base).days
    if difference > 0:
        return f"대상 날짜까지 {difference}일 남았습니다."
    if difference < 0:
        return f"대상 날짜에서 {abs(difference)}일 지났습니다."
    return "대상 날짜는 오늘입니다."


def today_kst() -> date:
    """기존 KST 오늘 날짜 도구의 결과를 날짜 객체로 반환한다."""
    return date.fromisoformat(get_today_kst.invoke({}))


def days_until(target: date, base: date | None = None) -> int:
    """기존 날짜 계산 도구를 이용해 대상일까지의 일수를 반환한다."""
    result = days_until_date.invoke({
        "target_date": target.isoformat(),
        "base_date": (base or today_kst()).isoformat(),
    })
    if result == "대상 날짜는 오늘입니다.":
        return 0
    match = re.search(r"(\d+)일", result)
    if not match:
        raise ValueError(result)
    difference = int(match.group(1))
    return -difference if "지났습니다" in result else difference


@tool
def register_course_notification(
    course_number: int,
    course_name: str,
    enrol_period: str,
) -> str:
    """접수 시작일 오전 9시 기준으로 관심 강좌 알림을 DB에 등록한다."""
    try:
        starts_on = date.fromisoformat(enrol_period.split("~", 1)[0].strip())
    except ValueError as error:
        raise ValueError("강좌의 신청 시작일을 확인하지 못했어요.") from error

    days_remaining = days_until(starts_on)
    starts_at = datetime.combine(starts_on, DEFAULT_START_TIME, KST)
    added = register_notification(
        _connection_url(),
        course_number,
        course_name,
        starts_at,
    )
    if not added:
        return f"{course_name} 신청 시작 알림이 이미 등록되어 있어요."
    if days_remaining > 0:
        return f"{course_name} 신청 시작 알림을 등록했어요. 접수 시작일까지 {days_remaining}일 남았습니다."
    if days_remaining < 0:
        return f"{course_name} 신청 시작 알림을 등록했어요. 접수 시작일에서 {-days_remaining}일 지났습니다."
    return f"{course_name} 신청 시작 알림을 등록했어요. 접수 시작일은 오늘입니다."


@tool
def due_course_notifications() -> list[dict]:
    """시작 시각이 지난 미표시 알림을 조회하고 표시 완료로 기록한다."""
    return take_due_notifications(_connection_url(), datetime.now(KST))
