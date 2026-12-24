"""강좌 데이터 수집, 적재, 검색 및 비교를 위한 인터페이스 초안."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class Course:
    """검색 결과와 알림 등록이 함께 사용하는 강좌 정보."""

    name: str
    institution: str
    source: str  # CSV 행은 원본에서 확인 가능한 문단 번호를 포함한다.
    district: str | None = None
    activity: str | None = None
    location: str | None = None
    schedule: str | None = None
    fee: str | None = None
    level: str | None = None
    recruitment_start: datetime | None = None
    recruitment_end: datetime | None = None
    application_url: str | None = None


def ingest_csv(path: Path) -> int:
    """data/docs/의 CSV를 강좌별로 분할·임베딩·적재하고 적재 건수를 반환한다.

    TODO: 원본 행 번호와 출처를 보존하고 UpstageEmbeddings, PGVectorStore를 사용한다.
    데이터 형식과 중복 적재 정책은 실제 자료를 확인한 뒤 정한다.
    """
    raise NotImplementedError("CSV 적재 기능은 아직 구현되지 않았습니다.")


def search_courses(question: str) -> list[Course]:
    """벡터 DB에서 질문과 관련된 강좌를 검색하고 출처와 함께 반환한다."""
    # TODO: 검색 결과의 관련성과 원본 출처를 확인할 수 있도록 구현한다.
    raise NotImplementedError("강좌 검색 기능은 아직 구현되지 않았습니다.")


def fetch_course_details(course: Course) -> Course:
    """공공데이터 API로 선택 강좌의 누락 정보를 보완한다.

    TODO: 실제 API와 요청·응답 형식이 정해진 후 구현한다.
    """
    raise NotImplementedError("강좌 API 조회 기능은 아직 구현되지 않았습니다.")
