"""신청 시작 알림의 날짜 계산과 DB 동작을 제공한다."""

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from chat_store import (
    ChatStoreError, cancel_notification, load_notification_registrations,
    register_notification, take_due_notifications,
)

KST = ZoneInfo("Asia/Seoul")
DEFAULT_START_TIME = time(9, 0)


def today_kst() -> date:
    """한국 표준시 기준 오늘 날짜를 반환한다."""
    return datetime.now(KST).date()


def days_until(target: date, base: date | None = None) -> int:
    """대상일까지의 일수를 반환한다. 지난 날짜는 음수다."""
    return (target - (base or today_kst())).days


def course_notification_start(course: dict[str, str]) -> datetime:
    """강좌의 접수 시작일 오전 9시를 알림 시각으로 반환한다."""
    try:
        starts_on = date.fromisoformat(course["enrol"].split("~", 1)[0])
    except (KeyError, ValueError) as error:
        raise ChatStoreError("강좌의 신청 시작일을 확인하지 못했어요.") from error
    return datetime.combine(starts_on, DEFAULT_START_TIME, KST)


def register_course_notification(db_url: str, course: dict[str, str]) -> bool:
    """CSV의 접수 시작일 오전 9시 기준으로 관심 강좌 알림을 등록한다."""
    return register_notification(
        db_url,
        int(course["id"]),
        course["name"],
        course_notification_start(course),
    )


def cancel_course_notification(db_url: str, course: dict[str, str]) -> bool:
    """강좌의 신청 시작 알림 등록을 취소한다."""
    return cancel_notification(db_url, int(course["id"]), course_notification_start(course))


def registered_course_notifications(db_url: str, courses: list[dict[str, str]]) -> list[int]:
    """현재 강좌의 신청 시작 시각과 일치하는 등록 번호를 반환한다."""
    if not courses:
        return []
    expected = {(int(course["id"]), course_notification_start(course)) for course in courses}
    rows = load_notification_registrations(db_url, [int(course["id"]) for course in courses])
    return [number for number, starts_at in rows if (number, starts_at) in expected]


def due_course_notifications(db_url: str) -> list[dict]:
    """시작 시각이 된 미표시 알림을 한 번만 가져와 표시 완료로 기록한다."""
    return take_due_notifications(db_url, datetime.now(KST))
