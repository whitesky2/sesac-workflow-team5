"""신청 시작 알림의 날짜 계산과 DB 동작을 제공한다."""

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from chat_store import ChatStoreError, register_notification, take_due_notifications

KST = ZoneInfo("Asia/Seoul")
DEFAULT_START_TIME = time(9, 0)


def today_kst() -> date:
    """한국 표준시 기준 오늘 날짜를 반환한다."""
    return datetime.now(KST).date()


def days_until(target: date, base: date | None = None) -> int:
    """대상일까지의 일수를 반환한다. 지난 날짜는 음수다."""
    return (target - (base or today_kst())).days


def register_course_notification(db_url: str, course: dict[str, str]) -> bool:
    """CSV의 접수 시작일 오전 9시 기준으로 관심 강좌 알림을 등록한다."""
    try:
        starts_on = date.fromisoformat(course["enrol"].split("~", 1)[0])
    except (KeyError, ValueError) as error:
        raise ChatStoreError("강좌의 신청 시작일을 확인하지 못했어요.") from error
    starts_at = datetime.combine(starts_on, DEFAULT_START_TIME, KST)
    return register_notification(
        db_url,
        int(course["id"]),
        course["name"],
        starts_at,
    )


def due_course_notifications(db_url: str) -> list[dict]:
    """시작 시각이 된 미표시 알림을 한 번만 가져와 표시 완료로 기록한다."""
    return take_due_notifications(db_url, datetime.now(KST))
