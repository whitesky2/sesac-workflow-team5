"""날짜 계산, 관심 강좌 저장 및 별도 실행 알림 처리 초안."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from course_app.courses import Course

KST = ZoneInfo("Asia/Seoul")


def today_kst() -> date:
    """한국 표준시 기준 오늘 날짜를 반환한다."""
    return datetime.now(KST).date()


def days_until(target: date, base: date | None = None) -> int:
    """대상일까지의 일수를 반환한다. 지난 날짜는 음수다."""
    return (target - (base or today_kst())).days


def register_notification(course: Course) -> None:
    """필수 정보가 확인된 관심 강좌를 DB에 저장한다.

    TODO: 강좌명, 기관명, 모집 시작 일시, 신청 페이지 확인과 중복 등록 정책을 구현한다.
    """
    raise NotImplementedError("관심 강좌 알림 등록 기능은 아직 구현되지 않았습니다.")


def send_due_notifications() -> None:
    """외부 스케줄러에서 호출할 미발송 알림 조회·디스코드 발송 작업이다.

    TODO: KST 기준으로 발송 대상을 조회하고 결과를 기록한다.
    동시 실행과 발송 실패를 고려한 중복 방지 방법은 저장 구조와 함께 정한다.
    """
    raise NotImplementedError("디스코드 알림 발송 기능은 아직 구현되지 않았습니다.")
